import asyncio
import logging
import math
import re
from collections import deque
from collections.abc import Callable
from decimal import Decimal
from typing import Any
from uuid import uuid4

from btc_os.brokers import InternalPaperBroker
from btc_os.config import Settings
from btc_os.domain import Account, Instrument, Ledger, Order, Quote, TargetRequest, now
from btc_os.multifactor import multifactor_target
from btc_os.risk import RiskEngine, RiskRejected
from btc_os.storage import Store

D = Decimal


class ReferenceStrategy:
    """Transparent 60-sample minute trend/volatility reference, NOT an evaluated trading alpha."""

    def __init__(self) -> None:
        self.audit: dict[str, Any] = {}
        self.session = uuid4().hex
        self.prices: deque[float] = deque(maxlen=60)

    def target(self, price: Decimal) -> Decimal:
        self.prices.append(float(price))
        self.audit = {
            "samples": len(self.prices),
            "signal": "warming_up",
            "price": str(price),
            "raw_target": "0",
        }
        if len(self.prices) < 60:
            return D("0")
        p = list(self.prices)
        returns = [math.log(b / a) for a, b in zip(p, p[1:], strict=False)]
        vol = math.sqrt(sum(x * x for x in returns) / len(returns))
        trend = sum(p[-10:]) / 10 / (sum(p) / len(p)) - 1
        threshold = max(0.0015, 3 * vol)
        signal = (
            "zero_volatility"
            if vol == 0
            else "volatility_above_limit"
            if vol > 0.005
            else "trend_below_threshold"
            if abs(trend) < threshold
            else "positive_trend"
            if trend > 0
            else "negative_trend"
        )
        target = {"positive_trend": D("0.25"), "negative_trend": D("-0.25")}.get(signal, D("0"))
        self.audit.update(
            trend_bp=trend * 10000,
            volatility_bp=vol * 10000,
            threshold_bp=threshold * 10000,
            volatility_limit_bp=50,
            signal=signal,
            raw_target=str(target),
        )
        return target


class TradingEngine:
    def __init__(self, settings: Settings, store: Store):
        self.settings, self.store = settings, store
        self.broker = InternalPaperBroker(settings)
        self.risk = RiskEngine(settings)
        self.lock = asyncio.Lock()
        a = Account(
            cash=settings.initial_cash,
            peak_equity=settings.initial_cash,
            day_equity=settings.initial_cash,
            strategy_enabled=False,
        )
        self.ledger = Ledger(account=a)
        self.quote: Quote | None = None
        self.persistence_ok = False
        self.reconciled = False
        self.reason = "Starting: reconciliation required"
        self.strategy = ReferenceStrategy()
        self.history: deque[dict[str, Any]] = deque(maxlen=3600)
        self.last_snapshot = now()
        self.last_strategy = now()
        self.last_fault: dict[str, str | None] | None = None
        self.last_reference: dict[str, Any] = {}
        self.factor_snapshot: Callable[[], dict[str, Any]] = lambda: {}
        self.reference_entry_cap: Callable[[Quote, Decimal], Decimal] | None = None

    def guarded_reference_target(self, quote: Quote, requested: Decimal) -> Decimal | None:
        if not self.settings.intel_paper_filter_enabled or not requested:
            return requested
        account, instrument = self.ledger.account, self.ledger.instrument
        if not instrument:
            return None
        if requested * account.quantity < 0:
            # Commit a reduction first. A later reference cycle assesses the entry afresh.
            return D(0)
        equity = account.equity(quote.last, instrument.contract_btc)
        if equity <= 0:
            return None
        exposure = abs(account.quantity * instrument.contract_btc * quote.last / equity)
        if abs(requested) <= exposure:
            return requested
        cap = self.reference_entry_cap(quote, requested) if self.reference_entry_cap else D(0)
        allowed = min(abs(requested), abs(cap)) if cap * requested > 0 else D(0)
        if allowed < abs(requested):
            self.decision(
                "REFERENCE_ENTRY_FILTER",
                f"PAPER shadow cap {requested} -> {allowed.copy_sign(requested)}",
            )
        return allowed.copy_sign(requested) if allowed > exposure else None

    def fault(self, stage: str, exc: Exception) -> None:
        code = getattr(getattr(exc, "orig", exc), "sqlstate", None)
        self.last_fault = {
            "stage": stage,
            "type": type(exc).__name__,
            "at": now().isoformat(),
            "sqlstate": code
            if isinstance(code, str) and re.fullmatch("[A-Z0-9]{5}", code)
            else None,
        }
        logging.getLogger("btc_os").error("engine_fault", extra={"fault": self.last_fault})

    def start(self) -> None:
        self.last_fault = None
        self.strategy = ReferenceStrategy()
        self.last_reference = {}
        try:
            loaded = self.store.load()
            if loaded:
                self.ledger = loaded
            # PAPER has no external pending fills. Cancel unfilled remainder and
            # never resume a reverse-open leg after restart without a new decision.
            for order in self.ledger.orders:
                if order.status in {"OPEN", "PARTIAL", "UNKNOWN"}:
                    order.status = "CANCELLED"
            self.ledger.reverse = None
            self.ledger.account.kill_switch = True
            self.ledger.account.strategy_enabled = False
            self.persistence_ok = True
            self.reconciled = True
            self.commit(self.ledger.model_copy(deep=True))
            self.reason = "Reconciled; unlock PAPER explicitly"
        except Exception as exc:
            if not self.last_fault:
                self.fault("load", exc)
            self.persistence_ok = self.reconciled = False
            self.reason = "Database unavailable: NO NEW ORDERS; restart after doctor"

    def commit(self, before: Ledger) -> None:
        # PostgreSQL retains complete history and request idempotency. Runtime stays bounded.
        active = [o for o in self.ledger.orders if o.status in {"OPEN", "PARTIAL", "UNKNOWN"}]
        complete = [o for o in self.ledger.orders if o.status not in {"OPEN", "PARTIAL", "UNKNOWN"}]
        self.ledger.orders = complete[-500:] + active
        self.ledger.fills = self.ledger.fills[-1000:]
        self.ledger.requests = dict(list(self.ledger.requests.items())[-1000:])
        self.ledger.funding_ids = self.ledger.funding_ids[-1000:]
        self.ledger.funding_events = self.ledger.funding_events[-1000:]
        expected = before.version
        self.ledger.version = expected + 1
        try:
            self.store.save(self.ledger, expected)
            self.persistence_ok = True
        except Exception as exc:
            self.fault("commit", exc)
            self.ledger = before
            # Commit may have succeeded before the connection failed. No retry
            # until startup loads the authoritative DB state.
            self.persistence_ok = self.reconciled = False
            self.reason = "Persistence unknown: NO NEW ORDERS; restart to reconcile"
            raise RiskRejected(self.reason) from None

    def set_instrument(self, instrument: Instrument) -> None:
        old = self.ledger.instrument
        if old and old.settle_ccy != instrument.settle_ccy:
            raise RiskRejected("Settlement currency changed: use a separate PAPER database")
        if (
            old
            and old.inst_id != instrument.inst_id
            and (self.ledger.account.quantity or self.pending() or self.ledger.reverse)
        ):
            raise RiskRejected(
                "Instrument changed with open exposure: manual reconciliation required"
            )
        if old and self.ledger.account.quantity and old.model_dump() != instrument.model_dump():
            raise RiskRejected("Contract metadata changed while position open")
        if old and old.inst_id != instrument.inst_id:
            self.quote = None
            self.history.clear()
            self.strategy = ReferenceStrategy()
            self.last_reference = {}
        self.ledger.instrument = instrument

    def pending(self) -> list[Order]:
        return [o for o in self.ledger.orders if o.status in {"OPEN", "PARTIAL", "UNKNOWN"}]

    def decision(self, action: str, reason: str, client_id: str = "") -> str:
        decision_id = uuid4().hex
        self.ledger.decisions.append(
            {
                "decision_id": decision_id,
                "environment_id": "INTERNAL_PAPER",
                "timestamp": now().isoformat(),
                "action": action,
                "reason": reason,
                "client_id": client_id,
            }
        )
        self.ledger.decisions = self.ledger.decisions[-500:]
        self.reason = reason
        return decision_id

    def _target(
        self,
        request: TargetRequest,
        reverse_open: bool = False,
        audit: dict[str, Any] | None = None,
    ) -> list[Order]:
        if request.environment_id != "INTERNAL_PAPER":
            raise RiskRejected("Environment is disabled")
        body = request.model_dump(mode="json")
        if request.client_id in self.ledger.requests:
            if self.ledger.requests[request.client_id] != body:
                raise RiskRejected("Client ID reused with different request")
            return [
                o for o in self.ledger.orders if o.client_id.startswith(request.client_id + "-")
            ]
        try:
            prior = self.store.lookup_request(request.client_id) if not reverse_open else None
        except Exception as exc:
            self.fault("request_lookup", exc)
            self.persistence_ok = self.reconciled = False
            raise RiskRejected("Persistence unknown: NO NEW ORDERS; restart to reconcile") from None
        if prior:
            saved_request, saved_orders = prior
            if saved_request != body:
                raise RiskRejected("Client ID reused with different persisted request")
            return [Order.model_validate(o) for o in saved_orders]
        if self.pending() or self.ledger.reverse:
            raise RiskRejected("Pending order: reconcile before a new target")
        instrument, q, a = self.ledger.instrument, self.quote, self.ledger.account
        if not instrument or not q:
            raise RiskRejected("No validated instrument/feed")
        equity = a.equity(q.last, instrument.contract_btc)
        desired = instrument.round_size(
            abs(request.target) * equity / (q.last * instrument.contract_btc)
        )
        if request.target < 0:
            desired = -desired
        reducing = desired * a.quantity >= 0 and abs(desired) <= abs(a.quantity)
        self.risk.check(
            a,
            instrument,
            q,
            request.target,
            request.stop_fraction,
            request.expected_edge_bps,
            self.persistence_ok,
            self.reconciled,
            reducing,
        )
        if desired and (
            abs(desired) < instrument.min_size
            or abs(desired) * instrument.contract_btc * q.last < instrument.min_notional
        ):
            raise RiskRejected("Below instrument min size/notional")
        self.ledger.requests[request.client_id] = body
        old = a.quantity
        reverse = old * desired < 0
        delta = -old if reverse else desired - old
        if audit is not None:
            audit.update(desired_contracts=str(desired), delta_contracts=str(delta))
        if not delta:
            self.decision(
                "HOLD",
                "Target already reached"
                if audit is None
                else f"{audit.get('factor_reason', audit['signal']).replace('_', ' ')} · target {request.target}× reached",
                request.client_id,
            )
            self.ledger.decisions[-1]["origin"] = (
                self.settings.paper_strategy if audit is not None else "manual"
            )
            return []
        if reverse:
            self.ledger.reverse = {"request": body, "created_at": now().isoformat(), "audit": audit}
        action = (
            "REVERSE_CLOSE"
            if reverse
            else (
                "FLAT"
                if not desired
                else "REDUCE"
                if reducing
                else "OPEN_LONG"
                if delta > 0
                else "OPEN_SHORT"
            )
        )
        decision_id = self.decision(
            action, f"Target {request.target}x; PAPER simulation", request.client_id
        )
        self.ledger.decisions[-1]["origin"] = (
            self.settings.paper_strategy if audit is not None else "manual"
        )
        if reverse_open and audit is not None:
            self.ledger.decisions[-1]["reference"] = audit
        stop = instrument.round_price(
            q.last * (1 - request.stop_fraction if desired > 0 else 1 + request.stop_fraction)
        )
        order = Order(
            client_id=request.client_id + "-close" if reverse else request.client_id + "-target",
            decision_id=decision_id,
            inst_id=instrument.inst_id,
            side="buy" if delta > 0 else "sell",
            quantity=abs(delta),
            reduce_only=reducing or reverse,
            stop_price=stop if desired and not reverse else None,
            limit_price=request.limit_price,
            reason=action,
        )
        self.ledger.orders.append(order)
        self.fill(order)
        return [order]

    async def target(self, request: TargetRequest) -> list[Order]:
        async with self.lock:
            before = self.ledger.model_copy(deep=True)
            try:
                result = self._target(request)
                self.commit(before)
                return result
            except Exception:
                if self.persistence_ok:
                    self.ledger = before
                raise

    def fill(self, order: Order) -> None:
        if self.quote and self.ledger.instrument:
            a, i, q = self.ledger.account, self.ledger.instrument, self.quote
            if not order.reduce_only:
                remaining = order.quantity - order.filled
                projected = a.quantity + (remaining if order.side == "buy" else -remaining)
                equity = a.equity(q.last, i.contract_btc)
                if equity <= 0:
                    order.status = "CANCELLED"
                    return
                target = projected * i.contract_btc * q.last / equity
                distance = abs(q.last - order.stop_price) / q.last if order.stop_price else D("1")
                try:
                    self.risk.check(
                        a, i, q, target, distance, D("30"), self.persistence_ok, self.reconciled
                    )
                except RiskRejected as exc:
                    order.status = "CANCELLED"
                    self.decision("BLOCKED", str(exc), order.client_id)
                    return
            fill = self.broker.execute(
                order, self.quote, self.ledger.instrument, self.ledger.account
            )
            if fill:
                self.ledger.fills.append(fill)

    async def controls(self, kill: bool | None = None, strategy: bool | None = None) -> None:
        async with self.lock:
            if not self.persistence_ok or not self.reconciled:
                raise RiskRejected("Persistence unknown: restart to reconcile")
            before = self.ledger.model_copy(deep=True)
            if kill is not None:
                self.ledger.account.kill_switch = kill
                if kill:
                    self.ledger.reverse = None
                    for order in self.pending():
                        if not order.reduce_only:
                            order.status = "CANCELLED"
            if strategy is False:
                # A deferred opposite entry can outlive the cycle that created it.
                # Preserve manual orders and every protective/closing leg.
                if self.ledger.reverse and self.ledger.reverse.get("audit") is not None:
                    self.ledger.reverse = None
                    self.decision("CANCEL", "Strategy disabled before reverse entry")
                automated = {
                    d["decision_id"]
                    for d in self.ledger.decisions
                    if d.get("origin") in {"reference", "multifactor"}
                }
                for order in self.pending():
                    if not order.reduce_only and order.decision_id in automated:
                        order.status = "CANCELLED"
                        self.decision("CANCEL", "Strategy disabled during entry", order.client_id)
            if strategy is not None:
                self.ledger.account.strategy_enabled = strategy
            self.decision(
                "CONTROL",
                f"Kill={self.ledger.account.kill_switch}; strategy={self.ledger.account.strategy_enabled}",
            )
            self.commit(before)
            if kill or strategy is False:
                self.strategy = ReferenceStrategy()
                self.last_reference = {}

    async def tick(self, quote: Quote) -> None:
        async with self.lock:
            if self.quote and quote.timestamp <= self.quote.timestamp:
                return
            i, a = self.ledger.instrument, self.ledger.account
            if not i or quote.inst_id != i.inst_id:
                return
            # Replayed packets on reconnect must never become executable or poison
            # the monotonic cursor. Recheck freshness immediately before execution.
            age = (now() - quote.timestamp).total_seconds()
            if age < -2 or age > self.settings.stale_seconds:
                return
            self.quote = quote
            if not self.persistence_ok or not self.reconciled:
                return
            before = self.ledger.model_copy(deep=True)
            try:
                stage = "market_event"
                self.store.event(quote)
                stage = "tick"
                if (now() - quote.timestamp).total_seconds() > self.settings.stale_seconds:
                    return
                self.ledger.last_quote = quote
                equity = a.equity(quote.last, i.contract_btc)
                self.history.append(
                    {
                        "timestamp": quote.timestamp.isoformat(),
                        "price": str(quote.last),
                        "spread_bps": float(
                            20_000 * (quote.ask - quote.bid) / (quote.ask + quote.bid)
                        ),
                        "equity": str(equity) if self.reconciled else None,
                    }
                )
                a.peak_equity = max(a.peak_equity, equity)
                if a.day != now().date().isoformat():
                    a.day, a.day_equity = now().date().isoformat(), equity
                self.risk.check(a, i, quote, D("0"), D("0.01"), D("30"), True, True, True)
                stop = a.stop_price
                hit_stop = stop is not None and (
                    quote.bid <= stop if a.quantity > 0 else quote.ask >= stop
                )
                loss = equity <= a.day_equity * (
                    1 - self.settings.daily_loss
                ) or equity <= a.peak_equity * (1 - self.settings.max_drawdown)
                if hit_stop or loss:
                    a.kill_switch = True
                    self.ledger.reverse = None
                    for o in self.pending():
                        o.status = "CANCELLED"
                    if a.quantity:
                        cid = uuid4().hex
                        did = self.decision(
                            "STOP" if hit_stop else "LOSS_LIMIT",
                            "Protective paper close; fills may gap",
                            cid,
                        )
                        self.ledger.orders.append(
                            Order(
                                client_id=cid,
                                decision_id=did,
                                inst_id=i.inst_id,
                                side="sell" if a.quantity > 0 else "buy",
                                quantity=abs(a.quantity),
                                reduce_only=True,
                                reason="STOP" if hit_stop else "LOSS_LIMIT",
                            )
                        )
                for o in self.pending():
                    if not o.reduce_only and self.settings.paper_strategy == "multifactor":
                        prior = next(
                            (
                                d
                                for d in reversed(self.ledger.decisions)
                                if d["decision_id"] == o.decision_id
                            ),
                            None,
                        )
                        if prior and prior.get("origin") == "multifactor":
                            _, check = multifactor_target(
                                D(prior["reference"]["raw_target"]),
                                a.quantity,
                                self.factor_snapshot(),
                                quote.inst_id,
                                now(),
                            )
                            if check["factor_reason"] != "confirmed":
                                o.status = "CANCELLED"
                                self.decision(
                                    "CANCEL", "Factor confirmation lost during entry", o.client_id
                                )
                                continue
                    if (
                        now() - o.created_at
                    ).total_seconds() > self.settings.order_timeout_seconds and o.reason not in {
                        "STOP",
                        "LOSS_LIMIT",
                    }:
                        o.status = "CANCELLED"
                        self.ledger.reverse = None
                        self.decision(
                            "TIMEOUT",
                            "Unfilled remainder cancelled; no automatic retry",
                            o.client_id,
                        )
                    else:
                        self.fill(o)
                # Close acknowledgement is durably committed on a previous tick.
                # Open opposite side only when persisted position is flat.
                if (
                    self.ledger.reverse
                    and not self.pending()
                    and not a.quantity
                    and not before.account.quantity
                ):
                    req = TargetRequest.model_validate(self.ledger.reverse["request"])
                    reverse_audit = self.ledger.reverse.get("audit")
                    if reverse_audit is not None:
                        reverse_audit = dict(
                            reverse_audit,
                            current_contracts=str(a.quantity),
                            quote_at=quote.timestamp.isoformat(),
                        )
                    self.ledger.reverse = None
                    self.ledger.requests.pop(req.client_id, None)
                    try:
                        self._target(req, reverse_open=True, audit=reverse_audit)
                    except RiskRejected as exc:
                        if not self.persistence_ok:
                            raise
                        self.decision("BLOCKED", str(exc), req.client_id)
                if (
                    (now() - self.last_strategy).total_seconds() >= 60
                    and not self.pending()
                    and not self.ledger.reverse
                    and a.strategy_enabled
                    and not a.kill_switch
                ):
                    if (now() - self.last_strategy).total_seconds() > 120:
                        self.strategy = ReferenceStrategy()
                    self.last_strategy = now()
                    target = self.strategy.target(quote.last)
                    audit = self.strategy.audit | {
                        "at": self.last_strategy.isoformat(),
                        "quote_at": quote.timestamp.isoformat(),
                        "current_contracts": str(a.quantity),
                        "instrument": quote.inst_id,
                    }
                    if len(self.strategy.prices) < 60:
                        self.decision("WARMUP", f"Reference samples {len(self.strategy.prices)}/60")
                    else:
                        cid = uuid4().hex
                        try:
                            if self.settings.paper_strategy == "multifactor":
                                target, detail = multifactor_target(
                                    target,
                                    a.quantity,
                                    self.factor_snapshot(),
                                    quote.inst_id,
                                    self.last_strategy,
                                )
                                audit.update(detail, session=self.strategy.session)
                                audit["one_way_bp"] = float(
                                    self.settings.taker_fee * 10000
                                    + self.settings.slippage_bps
                                    + (quote.ask - quote.bid) * 10000 / (quote.ask + quote.bid)
                                )
                            guarded = self.guarded_reference_target(quote, target)
                            if audit.get("factor_reason") == "hold_without_increase" and (
                                abs(target) * equity
                                >= abs(a.quantity) * i.contract_btc * quote.last
                            ):
                                guarded = None
                            audit["target"] = str(guarded) if guarded is not None else None
                            audit["filter_enabled"] = self.settings.intel_paper_filter_enabled
                            if guarded is not None:
                                self._target(
                                    TargetRequest(client_id=cid, target=guarded), audit=audit
                                )
                            else:
                                self.decision(
                                    "HOLD",
                                    "Weak agreement · no increase"
                                    if audit.get("policy")
                                    else "Reference entry cap · no increase",
                                    cid,
                                )
                        except RiskRejected as exc:
                            if not self.persistence_ok:
                                raise
                            self.decision("BLOCKED", str(exc), cid)
                    self.ledger.decisions[-1].update(
                        origin=self.settings.paper_strategy, reference=audit
                    )
                    self.last_reference = audit | {
                        "action": self.ledger.decisions[-1]["action"],
                        "reason": self.ledger.decisions[-1]["reason"],
                    }
                # Durable position, stop and day/high-water state on each accepted tick.
                self.commit(before)
                self.last_snapshot = now()
            except Exception as exc:
                if self.persistence_ok:
                    self.fault(stage, exc)
                    self.ledger = before
                self.persistence_ok = self.reconciled = False
                self.reason = "Feed persistence/risk failed: NO NEW ORDERS; restart to reconcile"

    async def funding(self, event_id: str, rate: Decimal, mark: Decimal) -> None:
        async with self.lock:
            if not self.persistence_ok or not self.reconciled:
                raise RiskRejected("Persistence unknown")
            if event_id in self.ledger.funding_ids or not self.ledger.instrument:
                return
            before = self.ledger.model_copy(deep=True)
            amount = (
                -self.ledger.account.quantity * self.ledger.instrument.contract_btc * mark * rate
            )
            self.ledger.account.cash += amount
            self.ledger.account.funding += amount
            self.ledger.funding_ids.append(event_id)
            self.ledger.funding_events.append(
                {
                    "id": event_id,
                    "rate": str(rate),
                    "amount": str(amount),
                    "timestamp": now().isoformat(),
                    "environment_id": "INTERNAL_PAPER",
                }
            )
            self.commit(before)

    def snapshot(self) -> dict[str, Any]:
        i, a, q = self.ledger.instrument, self.ledger.account, self.quote
        equity = a.equity(q.last, i.contract_btc) if q and i else a.cash
        age = (now() - q.timestamp).total_seconds() if q else None
        flags = []
        if age is None or age > self.settings.stale_seconds:
            flags.append("STALE_FEED")
        if not self.persistence_ok:
            flags.append("PERSISTENCE_UNKNOWN")
        if not self.reconciled:
            flags.append("RECONCILIATION_REQUIRED")
        if a.kill_switch:
            flags.append("KILL_SWITCH")
        notional = abs(a.quantity) * i.contract_btc * q.last if i and q else D("0")
        return {
            "environment_id": "INTERNAL_PAPER",
            "live_enabled": False,
            "instrument": i.model_dump(mode="json") if i else None,
            "quote": q.model_dump(mode="json") if q else None,
            "account": a.model_dump(mode="json"),
            "equity": str(equity) if self.reconciled else None,
            "unrealized_pnl": str(equity - a.cash) if self.reconciled else None,
            "notional": str(notional) if self.reconciled else None,
            "leverage": str(notional / equity if equity > 0 else 0) if self.reconciled else None,
            "drawdown": str(1 - equity / a.peak_equity) if self.reconciled else None,
            "feed_age_seconds": age,
            "risk_flags": flags,
            "reason": self.reason,
            "reference": {
                "strategy": self.settings.paper_strategy,
                "gate": "reconciliation_required"
                if not self.reconciled
                else "strategy_off"
                if not a.strategy_enabled
                else "kill_switch"
                if a.kill_switch
                else "stale_feed"
                if "STALE_FEED" in flags
                else "pending_order"
                if self.pending()
                else "reversal"
                if self.ledger.reverse
                else "sampling",
                "last": self.last_reference if self.reconciled else {},
            },
            "last_fault": self.last_fault,
            "orders": [o.model_dump(mode="json") for o in self.ledger.orders[-100:]],
            "fills": [f.model_dump(mode="json") for f in self.ledger.fills[-100:]],
            "decisions": self.ledger.decisions[-100:],
            "history": list(self.history),
            "assumptions": {
                "maker_fee": str(self.settings.maker_fee),
                "taker_fee": str(self.settings.taker_fee),
                "slippage_bps": str(self.settings.slippage_bps),
                "max_leverage": str(self.settings.max_leverage),
                "trade_loss_budget": str(self.settings.trade_loss_budget),
                "funding": "settled public funding events when available; otherwise unavailable",
            },
        }
