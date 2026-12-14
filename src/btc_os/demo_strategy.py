"""One instrument, one decision per persisted score. Only OKX DEMO can fill it."""

import hashlib
from datetime import datetime
from decimal import Decimal as D
from typing import Any
from uuid import uuid4

from btc_os import __version__
from btc_os.demo_orders import DemoIntent, DemoOrderRejected, DemoOrders, decimal, one
from btc_os.domain import Instrument, Quote, now
from btc_os.feed import parse_ticker
from btc_os.multifactor import multifactor_target

# EEA catalogs expose different expiries and contract units. Never copy a contract count.
SIGNAL_SYMBOL = "BTC-USD_UM_XPERP-310404"
SYMBOL = "BTC-USD_UM_XPERP-310328"
STOP = D("0.01")


def require(ok: bool, reason: str) -> None:
    if not ok:
        raise DemoOrderRejected(reason)


def validate_feed(state: dict[str, Any], stamp: datetime, age: float) -> Quote:
    system = state["system"]
    account = state["account"]
    require(
        system["version"] == __version__
        and system["environment_id"] == "INTERNAL_PAPER"
        and system["live_enabled"] is False
        and system["database"] is True
        and system["reconciled"] is True
        and system["feed"]["connected"] is True
        and set(system["risk_flags"]) == {"KILL_SWITCH"},
        "local_feed_or_database",
    )
    require(
        account["kill_switch"] is True
        and account["strategy_enabled"] is False
        and decimal(account["quantity"]) == 0
        and state["reference"]["strategy"] == "multifactor"
        and not any(o["status"] in {"OPEN", "PARTIAL", "UNKNOWN"} for o in state["orders"]),
        "paper_must_be_locked_flat",
    )
    q = Quote.model_validate(state["quote"])
    require(
        q.inst_id == SIGNAL_SYMBOL
        and q.source == "OKX_EEA_PUBLIC"
        and 0 <= (stamp - q.timestamp).total_seconds() <= age,
        "wrong_or_stale_quote",
    )
    return q


def decide(snap: dict[str, Any], position: D, stamp: datetime) -> tuple[D, dict[str, Any]]:
    raw = decimal(snap["shadow"]["raw_target"])
    require(
        raw in (D(0), D(".25"), D("-.25")) and snap["shadow"]["asof_utc"] == snap["asof_utc"],
        "invalid_reference",
    )
    require(snap["inputs"]["ollama"] == "enabled", "ollama_disabled")
    target, audit = multifactor_target(raw, position, snap, SIGNAL_SYMBOL, stamp)
    require("contributions" in audit, "snapshot_invalid_or_stale")
    # Keep the factor universe and recalculate coverage and normalization without news.
    muted = snap | {
        "experts": [
            s | {"evidence_count": 0} if s["expert"] == "news" else s for s in snap["experts"]
        ]
    }
    without, _ = multifactor_target(raw, position, muted, SIGNAL_SYMBOL, stamp)
    samples = int(snap["reference_samples"])
    require(samples == 60 or (raw == 0 and 0 <= samples < 60), "reference_sample_mismatch")
    audit.update(
        raw=str(raw),
        samples=samples,
        signal=snap.get("reference_audit", {}).get("signal", "warming_up"),
        without_news=str(without),
        news_changes_target=target != without,
        factors={
            s["expert"]: {
                k: s.get(k)
                for k in ("score", "quality", "availability", "evidence_count", "expiry_utc")
            }
            for s in snap["experts"]
        },
    )
    return target, audit


async def venue_limits(broker: DemoOrders, inst: Instrument) -> dict[str, str]:
    require(
        inst.inst_id == SYMBOL
        and inst.environment_id == "OKX_DEMO"
        and inst.settle_ccy == "USD"
        and inst.metadata.get("instFamily") == "BTC-USD_UM_XPERP"
        and inst.contract_btc == 1
        and inst.lot == D(".0001")
        and inst.min_size == D(".0001"),
        "review_demo_contract_units",
    )
    leverage = one(
        await broker.adapter.request(
            "GET", "/api/v5/account/leverage-info", {"instId": SYMBOL, "mgnMode": "isolated"}
        )
    )
    require(
        leverage.get("instId") == SYMBOL
        and leverage.get("mgnMode") == "isolated"
        and decimal(leverage["lever"]) == 1,
        "set_demo_isolated_leverage_to_1x",
    )
    family = inst.metadata.get("instFamily")
    require(bool(family), "missing_instrument_family")
    fee = one(
        await broker.adapter.request(
            "GET", "/api/v5/account/trade-fee", {"instType": "FUTURES", "instFamily": family}
        )
    )
    rates = [abs(decimal(g["taker"])) for g in fee.get("feeGroup", []) if g.get("taker")]
    if not rates:
        rates = [abs(decimal(fee[k])) for k in ("taker", "takerU", "takerUSDC") if fee.get(k)]
    require(bool(rates) and max(rates) < D(".01"), "demo_fee_unavailable")
    broker.settings.taker_fee = max(max(rates), broker.settings.taker_fee)
    return {
        "leverage": "1",
        "taker_budget": str(broker.settings.taker_fee),
        "venue_taker_max": str(max(rates)),
    }


async def funds(broker: DemoOrders, inst: Instrument) -> tuple[D, bool]:
    balance = one(
        await broker.adapter.request("GET", "/api/v5/account/balance", {"ccy": inst.settle_ccy})
    )
    row = one({"data": [r for r in balance["details"] if r["ccy"] == inst.settle_ccy]})
    equity = decimal(row["eq"])
    require(equity > 0, "settlement_balance_unavailable")
    peak, day, week = broker.ledger.risk_marks(equity)
    s = broker.settings
    return equity, equity <= max(
        peak * (1 - s.max_drawdown),
        day * (1 - s.daily_loss),
        week * (1 - min(D(".10"), 2 * s.daily_loss)),
    )


async def intent_for(
    broker: DemoOrders,
    inst: Instrument,
    position: D,
    target: D,
    equity: D,
    score_at: str,
    reference: Quote | None,
) -> DemoIntent:
    opening = position == 0
    buy = target > 0 if opening else position < 0
    quote = parse_ticker(
        one(await broker.public("/api/v5/market/ticker", {"instId": SYMBOL})), inst
    )
    require(
        -2 <= (now() - quote.timestamp).total_seconds() <= broker.settings.stale_seconds,
        "stale_demo_ticker",
    )
    slip = broker.settings.slippage_bps / 10000
    px = (
        inst.round_price(quote.ask * (1 + slip))
        if buy
        else inst.round_price(quote.bid * (1 - slip))
    )
    if not buy and px < quote.bid * (1 - slip):
        px += inst.tick
    require(px > 0, "invalid_price")
    if opening:
        require(
            reference is not None and abs(quote.last / reference.last - 1) <= D(".005"),
            "demo_public_divergence",
        )
        size = inst.round_size(
            equity
            * min(abs(target), D(".25"), broker.settings.max_leverage)
            / (inst.contract_btc * max(quote.ask, px))
        )
        require(
            size >= inst.min_size and size * inst.contract_btc * px >= inst.min_notional,
            "demo_size_below_minimum",
        )
        stop = inst.round_price(px * (1 - STOP if buy else 1 + STOP))
        key = "mf" + hashlib.sha256((SYMBOL + score_at).encode()).hexdigest()[:24]
        return DemoIntent(
            action="open",
            client_id=key,
            side="buy" if buy else "sell",
            quantity=size,
            limit_price=px,
            stop=stop,
        )
    return DemoIntent(
        action="reduce",
        client_id="rx" + uuid4().hex[:24],
        side="buy" if buy else "sell",
        quantity=abs(position),
        limit_price=px,
    )


async def remove_orphan(broker: DemoOrders) -> bool:
    """Only after a flat, settled reconciliation. Never remove foreign protection."""
    stops = await broker.active_stops(SYMBOL)
    if not stops:
        return False
    row = one({"data": stops})
    parent = str(row.get("algoClOrdId", "")).removesuffix("SL")
    order = broker.ledger.record(parent)
    require(
        bool(
            order
            and order["state"] == "filled"
            and order["intent"]["action"] == "open"
            and row["algoClOrdId"] == parent + "SL"
            and row["instId"] == SYMBOL
            and str(row["reduceOnly"]).lower() == "true"
            and str(row["algoId"]).isdecimal()
        ),
        "unmanaged_stop",
    )
    require(await broker.position(SYMBOL) == 0, "position_changed")
    broker.ledger.assert_lock()
    result = one(
        await broker.adapter.request(
            "POST", "/api/v5/trade/cancel-algos", {"instId": SYMBOL, "algoId": row["algoId"]}
        )
    )
    require(
        result.get("sCode") == "0" and result.get("algoId") == row["algoId"],
        "stop_cleanup_unconfirmed",
    )
    return True
