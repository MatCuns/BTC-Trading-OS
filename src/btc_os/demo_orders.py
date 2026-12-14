"""An explicit single-instrument OKX DEMO order cycle, isolated from PAPER and LIVE."""

import asyncio
import hashlib
import json
from collections.abc import Callable
from decimal import Decimal
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from btc_os.brokers import DemoRequestRejected, OkxDemoAdapter
from btc_os.config import Settings
from btc_os.demo_ledger import DemoLedger
from btc_os.domain import Account, Instrument, Quote, now
from btc_os.feed import discover, parse_ticker
from btc_os.okx_demo import DemoCredentials
from btc_os.risk import RiskEngine

ACTIVE = {"live", "partially_filled", "cancel_requested", "unknown"}
ORDER_STATES = {"live", "partially_filled", "filled", "canceled", "mmp_canceled"}
REJECTED_BEFORE_EXECUTION = {"51000", "51001", "51008"}


class DemoOrderRejected(ValueError):
    pass


class DemoIntent(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    action: Literal["open", "reduce", "cancel"]
    client_id: str = Field(pattern=r"^[a-zA-Z0-9]{1,28}$")
    side: Literal["buy", "sell"] | None = None
    quantity: Decimal | None = Field(default=None, gt=0)
    limit_price: Decimal | None = Field(default=None, gt=0)
    stop: Decimal | None = Field(default=None, gt=0)
    target_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9]{1,28}$")
    edge_bps: Decimal = Field(default=Decimal("30"), ge=0, le=10_000)


def rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = payload.get("data")
    if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
        raise DemoOrderRejected("invalid_exchange_response")
    return data


def one(payload: dict[str, Any]) -> dict[str, Any]:
    result = rows(payload)
    if len(result) != 1:
        raise DemoOrderRejected("ambiguous_exchange_response")
    return result[0]


def decimal(value: Any) -> Decimal:
    result = Decimal(str(value))
    if not result.is_finite():
        raise DemoOrderRejected("invalid_exchange_number")
    return result


class DemoOrders:
    def __init__(
        self,
        client: httpx.AsyncClient,
        credentials: DemoCredentials,
        ledger: DemoLedger,
        settings: Settings,
    ):
        self.client = client
        self.adapter = OkxDemoAdapter(
            credentials.key, credentials.secret, credentials.passphrase, client
        )
        self.ledger = ledger
        self.settings = settings.model_copy(
            update={"max_leverage": min(settings.max_leverage, Decimal(1))}
        )
        self.instrument_id: str | None = None
        self.position_details: dict[str, str] = {}
        self.before_send: Callable[[DemoIntent], None] | None = None

    async def account(self, instrument: str) -> str:
        account = one(await self.adapter.request("GET", "/api/v5/account/config"))
        permissions = {part.strip() for part in str(account.get("perm", "")).lower().split(",")}
        if (
            "trade" not in permissions
            or not {"read", "read_only"} & permissions
            or "withdraw" in permissions
            or account.get("posMode") != "net_mode"
            or str(account.get("acctLv")) != "2"
            or not account.get("uid")
        ):
            raise DemoOrderRejected("requires_demo_futures_net_mode_and_read_trade_key")
        fingerprint = hashlib.sha256(str(account["uid"]).encode()).hexdigest()
        self.ledger.bind(fingerprint, instrument)
        self.instrument_id = instrument
        return fingerprint

    async def verify_private_stream(self, instrument: str) -> str:
        if self.instrument_id != instrument:
            raise DemoOrderRejected("demo_account_not_bound")
        subscription = {"channel": "orders", "instType": "FUTURES", "instId": instrument}
        async with asyncio.timeout(12):
            async with connect(
                "wss://wseeapap.okx.com/ws/v5/private", open_timeout=5, close_timeout=2, proxy=None
            ) as stream:
                await stream.send(
                    json.dumps(self.adapter.websocket_login(str(int(now().timestamp()))))
                )
                login = json.loads(await stream.recv())
                if login.get("event") != "login" or login.get("code") != "0":
                    raise DemoOrderRejected("demo_private_login_rejected")
                await stream.send(json.dumps({"op": "subscribe", "args": [subscription]}))
                async for message in stream:
                    event = json.loads(message)
                    if event.get("event") == "error":
                        raise DemoOrderRejected("demo_private_subscription_rejected")
                    if event.get("event") == "subscribe" and event.get("arg") == subscription:
                        return "orders_subscription_acknowledged"
        return "unavailable"

    async def private_stream_status(self, instrument: str) -> str:
        try:
            return await self.verify_private_stream(instrument)
        except (
            DemoOrderRejected,
            WebSocketException,
            OSError,
            TimeoutError,
            ValueError,
            AttributeError,
        ):
            return "unavailable"

    async def public(
        self,
        path: Literal["/api/v5/public/instruments", "/api/v5/market/ticker"],
        params: dict[str, str],
    ) -> dict[str, Any]:
        response = await self.client.get(
            self.adapter.base_url + path,
            params=params,
            headers={"x-simulated-trading": "1"},
            timeout=5,
            follow_redirects=False,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("code") != "0":
            raise DemoOrderRejected("public_market_unavailable")
        return payload

    async def instrument(self, name: str) -> Instrument:
        params = {"instType": "FUTURES", "instId": name}
        private = rows(await self.adapter.request("GET", "/api/v5/account/instruments", params))
        if not any(item.get("instId") == name and item.get("state") == "live" for item in private):
            raise DemoOrderRejected("instrument_not_available_to_demo_account")
        public = rows(await self.public("/api/v5/public/instruments", params))
        instrument = discover(public, name).model_copy(update={"environment_id": "OKX_DEMO"})
        private_row = one({"data": [i for i in private if i.get("instId") == name]})
        for key in ("ctVal", "lotSz", "minSz", "tickSz", "ctMult"):
            if private_row.get(key) and decimal(private_row[key]) != decimal(
                instrument.metadata.get(key) or 1
            ):
                raise DemoOrderRejected("instrument_units_mismatch")
        for key in ("ctValCcy", "ctType", "settleCcy", "instFamily"):
            if private_row.get(key) and private_row[key] != instrument.metadata.get(key):
                raise DemoOrderRejected("instrument_identity_mismatch")
        return instrument

    async def position(self, name: str) -> Decimal:
        result = rows(
            await self.adapter.request("GET", "/api/v5/account/positions", {"instId": name})
        )
        positions = [item for item in result if decimal(item["pos"]) != 0]
        if len(positions) > 1 or any(
            item.get("instId") != name
            or item.get("posSide") != "net"
            or item.get("mgnMode") != "isolated"
            for item in positions
        ):
            raise DemoOrderRejected("unexpected_demo_position_mode")
        self.position_details = (
            {
                k: str(decimal(positions[0][k]))
                for k in ("avgPx", "markPx", "upl", "lever", "margin", "liqPx")
                if positions[0].get(k)
            }
            if positions
            else {}
        )
        return decimal(positions[0]["pos"]) if positions else Decimal(0)

    async def pending(self, name: str) -> list[dict[str, Any]]:
        return rows(
            await self.adapter.request(
                "GET", "/api/v5/trade/orders-pending", {"instType": "FUTURES", "instId": name}
            )
        )

    async def active_stops(self, name: str) -> list[dict[str, Any]]:
        return rows(
            await self.adapter.request(
                "GET",
                "/api/v5/trade/orders-algo-pending",
                {"ordType": "conditional", "instId": name},
            )
        )

    async def update_order(self, name: str, record: dict[str, Any]) -> None:
        stored = record["intent"]
        client_id = stored.get("target_id") if stored["action"] == "cancel" else record["client_id"]
        try:
            order = one(
                await self.adapter.request(
                    "GET", "/api/v5/trade/order", {"instId": name, "clOrdId": client_id}
                )
            )
        except DemoRequestRejected as exc:
            if exc.code != "51603":
                raise
            return  # the venue could still be processing the original request
        state = order.get("state")
        if (
            order.get("instId") != name
            or order.get("clOrdId") != client_id
            or state not in ORDER_STATES
        ):
            raise DemoOrderRejected("unexpected_order_state_or_identity")
        filled = decimal(order["accFillSz"])
        if filled < 0:
            raise DemoOrderRejected("negative_cumulative_fill")
        parent = self.ledger.record(client_id)
        if not parent or filled > decimal(parent["intent"]["quantity"]):
            raise DemoOrderRejected("fill_exceeds_known_order_size")
        if order.get("side") and parent["intent"]["side"] != order["side"]:
            raise DemoOrderRejected("unexpected_fill_side")
        if state == "filled" and filled != decimal(parent["intent"]["quantity"]):
            raise DemoOrderRejected("incomplete_terminal_fill")
        if filled < decimal(parent["observation"].get("filled", "0")):
            raise DemoOrderRejected("cumulative_fill_moved_backwards")
        observation = {
            "filled": str(filled),
            "avg_price": str(order.get("avgPx") or ""),
            "venue_order_id": str(order.get("ordId") or ""),
        }
        for key in ("fee", "pnl"):
            if order.get(key) not in ("", None):
                observation[key] = str(decimal(order[key]))
        self.ledger.observe(client_id, str(state), observation)
        if stored["action"] == "cancel":
            complete = state in {"filled", "canceled", "mmp_canceled"}
            self.ledger.observe(
                record["client_id"], str(state) if complete else "cancel_requested", observation
            )

    async def protection(self, name: str, position: Decimal) -> str:
        if not position:
            return "flat"
        parents = [
            record
            for record in self.ledger.orders()
            if record["intent"]["action"] == "open" and record["state"] == "filled"
        ]
        stops = await self.active_stops(name)
        close_side = "sell" if position > 0 else "buy"
        if len(stops) != 1:
            return "exchange_stop_unverified"
        for parent in parents[-1:]:
            expected_id = parent["client_id"] + "SL"
            if any(
                row.get("algoClOrdId") == expected_id
                and row.get("instId") == name
                and row.get("state") == "live"
                and row.get("side") == close_side
                and row.get("slOrdPx") == "-1"
                and row.get("slTriggerPxType") == "last"
                and str(row.get("reduceOnly")).lower() == "true"
                and decimal(row["slTriggerPx"]) == decimal(parent["intent"]["stop"])
                and decimal(row.get("sz") or "0") >= abs(position)
                for row in stops
            ):
                return "exchange_stop_verified"
        return "exchange_stop_unverified"

    async def reconcile(self, instrument: str) -> dict[str, Any]:
        if self.instrument_id != instrument:
            raise DemoOrderRejected("demo_account_not_bound")
        for record in self.ledger.for_sync():
            await self.update_order(instrument, record)
        positions = await self.position(instrument)
        pending = await self.pending(instrument)
        known = {row["client_id"]: row for row in self.ledger.orders()}
        unmanaged = sum(row.get("clOrdId") not in known for row in pending)
        journal_position = await self.journal_position(instrument, positions, list(known.values()))
        return {
            "environment_id": "OKX_DEMO",
            "live_enabled": False,
            "instrument": instrument,
            "position": str(positions),
            "position_details": self.position_details,
            "journal_position": str(journal_position),
            "position_reconciled": journal_position == positions,
            "pending": len(pending),
            "unmanaged_pending": unmanaged,
            "uncertain": sum(record["state"] == "unknown" for record in known.values()),
            "protection": await self.protection(instrument, positions),
        }

    async def journal_position(
        self, instrument: str, venue_position: Decimal, records: list[dict[str, Any]]
    ) -> Decimal:
        total = Decimal(0)
        openings = []
        for record in records:
            intent, observed = record["intent"], record["observation"]
            if intent["action"] not in {"open", "reduce"}:
                continue
            direction = 1 if intent["side"] == "buy" else -1
            filled = decimal(observed.get("filled", "0"))
            stop_filled = decimal(observed.get("stop_filled", "0"))
            total += direction * (filled - stop_filled)
            if intent["action"] == "open" and record["state"] == "filled" and filled > stop_filled:
                openings.append((record, direction, filled, stop_filled))
        if venue_position == total:
            return total
        for record, direction, size, before in reversed(openings[-20:]):
            algo_id = record["client_id"] + "SL"
            try:
                algo = one(
                    await self.adapter.request(
                        "GET", "/api/v5/trade/order-algo", {"algoClOrdId": algo_id}
                    )
                )
            except DemoRequestRejected:
                continue
            if (
                algo.get("instId") != instrument
                or algo.get("algoClOrdId") != algo_id
                or algo.get("state") not in {"effective", "partially_effective", "partially_failed"}
            ):
                continue
            children = algo.get("ordIdList") or []
            if not isinstance(children, list) or not all(
                isinstance(item, str) and item.isdecimal() for item in children
            ):
                raise DemoOrderRejected("invalid_stop_child_ids")
            stop_filled = Decimal(0)
            for child_id in set(children):
                child = one(
                    await self.adapter.request(
                        "GET", "/api/v5/trade/order", {"instId": instrument, "ordId": child_id}
                    )
                )
                expected_side = "sell" if direction > 0 else "buy"
                if (
                    child.get("instId") != instrument
                    or child.get("ordId") != child_id
                    or child.get("side") != expected_side
                    or str(child.get("reduceOnly")).lower() != "true"
                ):
                    raise DemoOrderRejected("unexpected_stop_child")
                quantity = decimal(child["accFillSz"])
                if quantity < 0:
                    raise DemoOrderRejected("negative_stop_child_fill")
                stop_filled += quantity
            if not before <= stop_filled <= size:
                raise DemoOrderRejected("inconsistent_stop_fill")
            if stop_filled > before:
                observation = record["observation"] | {
                    "stop_filled": str(stop_filled),
                    "stop_order_ids": sorted(set(children)),
                }
                self.ledger.observe(record["client_id"], record["state"], observation)
                total -= direction * (stop_filled - before)
        return total

    async def check_open(self, intent: DemoIntent, instrument: Instrument, quote: Quote) -> None:
        if (
            intent.quantity is None
            or intent.side is None
            or intent.limit_price is None
            or intent.stop is None
        ):
            raise DemoOrderRejected("open_requires_side_size_price_and_stop")
        if (
            instrument.round_price(intent.stop) != intent.stop
            or instrument.round_price(intent.limit_price) != intent.limit_price
        ):
            raise DemoOrderRejected("price_is_not_on_tick_grid")
        buy = intent.side == "buy"
        trigger_valid = (
            intent.stop < min(quote.last, intent.limit_price)
            if buy
            else intent.stop > max(quote.last, intent.limit_price)
        )
        if not trigger_valid:
            raise DemoOrderRejected("stop_must_be_on_protective_side")
        slippage = self.settings.slippage_bps / 10_000
        if (buy and intent.limit_price > quote.ask * (1 + slippage)) or (
            not buy and intent.limit_price < quote.bid * (1 - slippage)
        ):
            raise DemoOrderRejected("price_outside_slippage_cap")
        balance = one(
            await self.adapter.request(
                "GET", "/api/v5/account/balance", {"ccy": instrument.settle_ccy}
            )
        )
        details = balance.get("details") or []
        currency = next((row for row in details if row.get("ccy") == instrument.settle_ccy), None)
        if not currency:
            raise DemoOrderRejected("settlement_equity_unavailable")
        equity = decimal(currency["eq"])
        available = decimal(currency.get("availEq") or currency.get("availBal"))
        peak, day, week = self.ledger.risk_marks(equity)
        weekly_limit = min(Decimal("0.10"), self.settings.daily_loss * 2)
        if equity <= 0 or equity <= week * (1 - weekly_limit):
            raise DemoOrderRejected("weekly_loss_or_equity_limit")
        notional = intent.quantity * instrument.contract_btc * max(quote.ask, intent.limit_price)
        if equity > 0 and notional * (1 + self.settings.taker_fee) >= available:
            raise DemoOrderRejected("insufficient_demo_margin_at_one_x")
        account = Account(
            environment_id="OKX_DEMO",
            cash=equity,
            peak_equity=peak,
            day_equity=day,
            kill_switch=False,
        )
        stop_fraction = abs(intent.limit_price - intent.stop) / intent.limit_price
        RiskEngine(self.settings).check(
            account,
            instrument,
            quote,
            notional / equity,
            stop_fraction,
            intent.edge_bps,
            True,
            True,
        )

    async def submit(self, name: str, intent: DemoIntent) -> dict[str, Any]:
        if self.instrument_id != name:
            raise DemoOrderRejected("demo_account_not_bound")
        recorded = self.ledger.record(intent.client_id)
        if recorded:
            if recorded["intent"] != intent.model_dump(mode="json"):
                raise DemoOrderRejected("client_id_already_used_with_different_intent")
            if recorded["state"] in ACTIVE:
                await self.update_order(name, recorded)
            return self.public_record(intent.client_id)
        report = await self.reconcile(name)
        if intent.action == "cancel":
            parent = self.ledger.record(intent.target_id or "")
            if (
                not parent
                or parent["intent"]["action"] == "cancel"
                or parent["state"] not in {"live", "partially_filled"}
            ):
                raise DemoOrderRejected("can_only_cancel_a_known_working_demo_order")
            path = "/api/v5/trade/cancel-order"
            payload: dict[str, Any] = {"instId": name, "clOrdId": intent.target_id}
        else:
            if report["uncertain"] or report["pending"] or self.ledger.for_sync():
                raise DemoOrderRejected("reconcile_or_cancel_pending_orders_first")
            instrument = await self.instrument(name)
            market = one(await self.public("/api/v5/market/ticker", {"instId": name}))
            quote = parse_ticker(market, instrument)
            if not -2 <= (now() - quote.timestamp).total_seconds() <= self.settings.stale_seconds:
                raise DemoOrderRejected("stale_or_future_market_quote")
            if (
                intent.quantity is None
                or intent.side is None
                or intent.quantity < instrument.min_size
                or instrument.round_size(intent.quantity) != intent.quantity
            ):
                raise DemoOrderRejected("invalid_contract_quantity_or_side")
            position = decimal(report["position"])
            path = "/api/v5/trade/order"
            payload = {
                "instId": name,
                "tdMode": "isolated",
                "side": intent.side,
                "posSide": "net",
                "sz": format(intent.quantity, "f"),
                "clOrdId": intent.client_id,
            }
            if intent.action == "open":
                if position or not report["position_reconciled"] or await self.active_stops(name):
                    raise DemoOrderRejected("open_requires_flat_demo_account_without_working_stops")
                await self.check_open(intent, instrument, quote)
                payload.update(
                    {
                        "ordType": "fok",
                        "px": format(decimal(intent.limit_price), "f"),
                        "attachAlgoOrds": [
                            {
                                "attachAlgoClOrdId": intent.client_id + "SL",
                                "slTriggerPx": format(decimal(intent.stop), "f"),
                                "slTriggerPxType": "last",
                                "slOrdPx": "-1",
                            }
                        ],
                    }
                )
            else:
                close_side = "sell" if position > 0 else "buy"
                if self.before_send and not report["position_reconciled"]:
                    raise DemoOrderRejected("position_not_owned")
                if not position or intent.side != close_side or intent.quantity > abs(position):
                    raise DemoOrderRejected("reduce_only_must_decrease_observed_position")
                if (
                    intent.limit_price is None
                    or instrument.round_price(intent.limit_price) != intent.limit_price
                ):
                    raise DemoOrderRejected("reduce_requires_limit_price_on_tick_grid")
                payload.update(
                    {"ordType": "ioc", "px": format(intent.limit_price, "f"), "reduceOnly": True}
                )
            if (now() - quote.timestamp).total_seconds() > self.settings.stale_seconds:
                raise DemoOrderRejected("market_quote_aged_during_preflight")
        if self.before_send:
            self.before_send(intent)
        self.ledger.reserve(intent.client_id, intent.model_dump(mode="json"))
        rejection = None
        try:
            deadline = int(now().timestamp() * 1000) + 5000 if intent.action != "cancel" else None
            ack = one(await self.adapter.request("POST", path, payload, expires_at_ms=deadline))
            accepted = ack.get("sCode") == "0" and ack.get("clOrdId") == payload["clOrdId"]
            if accepted:
                next_state = "cancel_requested" if intent.action == "cancel" else "unknown"
                self.ledger.observe(intent.client_id, next_state, {"acknowledged": True})
            else:
                rejection = ack
        except DemoRequestRejected as exc:
            if exc.code == "1":
                rejection = exc.order_result
        except (httpx.HTTPError, ValueError):
            # Keep the durable unknown state. A later GET, never a repeated POST, resolves it.
            pass
        if (
            intent.action != "cancel"
            and rejection
            and rejection.get("clOrdId") == intent.client_id
            and rejection.get("sCode") in REJECTED_BEFORE_EXECUTION
            and rejection.get("ordId") == ""
        ):
            self.ledger.observe(intent.client_id, "rejected", {"venue_code": rejection["sCode"]})
            return self.public_record(intent.client_id)
        if rejection and str(rejection.get("sCode", "")).isdecimal():
            self.ledger.observe(
                intent.client_id, "unknown", {"venue_code": str(rejection["sCode"])[:6]}
            )
        current = self.ledger.record(intent.client_id)
        if current:
            await self.update_order(name, current)
        return self.public_record(intent.client_id)

    def public_record(self, client_id: str) -> dict[str, Any]:
        record = self.ledger.record(client_id)
        if not record:
            raise DemoOrderRejected("missing_demo_order_record")
        return {
            "environment_id": "OKX_DEMO",
            "live_enabled": False,
            "client_id": client_id,
            "state": record["state"],
            "observation": record["observation"],
        }
