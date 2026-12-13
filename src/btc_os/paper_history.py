"""Read-only, bounded PAPER reports. All windows use PostgreSQL commit stamps."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from btc_os.domain import Account, Fill, Instrument, Ledger, Order
from btc_os.engine import ReferenceStrategy
from btc_os.intel.research import completed_episodes
from btc_os.multifactor import paired_targets

# The time indexes allow a single seek into each minute, even after months of ticks.
_MINUTES = text("""
 SELECT s.timestamp,s.payload->'account' AS account,s.payload->>'equity' AS equity,
        s.payload->'quote' AS q
 FROM generate_series(CAST(:end AS timestamptz) - :hours * interval '1 hour',
                      CAST(:end AS timestamptz), interval '1 minute') AS b(t)
 CROSS JOIN LATERAL (
     SELECT timestamp,payload FROM paper.snapshots
     WHERE timestamp > b.t - interval '1 minute' AND timestamp <= b.t
     ORDER BY timestamp DESC LIMIT 1
 ) s ORDER BY b.t
""")


def paper_window(
    engine: Engine, instrument: Instrument, end: datetime, hours: int
) -> tuple[list[dict[str, Any]], Ledger, dict[str, Any], list[tuple[datetime, float]]]:
    history: list[dict[str, Any]] = []
    ledger = Ledger(account=Account(cash=Decimal(0), day_equity=Decimal(0), peak_equity=Decimal(0)))
    meta: dict[str, Any] = {
        "hours": hours,
        "source": "paper.snapshots",
        "status": "insufficient_history",
    }
    marks: list[tuple[datetime, float]] = []
    with engine.connect() as conn:
        conn.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        conn.execute(text("SET LOCAL statement_timeout = '4s'"))
        rows: list[Any] = []
        for row in conn.execute(
            _MINUTES, {"end": end.replace(second=0, microsecond=0), "hours": hours}
        ):
            q = row.q
            if not q or q["inst_id"] != instrument.inst_id or q["source"] != instrument.source:
                rows.clear()
                history.clear()
                continue
            at = row.timestamp.astimezone(UTC)
            if abs((at - datetime.fromisoformat(q["timestamp"])).total_seconds()) > 60:
                continue
            bid, ask = float(q["bid"]), float(q["ask"])
            history.append(
                {
                    "timestamp": at.isoformat(),
                    "equity": row.equity,
                    "price": q["last"],
                    "spread_bps": 20000 * (ask - bid) / (ask + bid),
                }
            )
            rows.append(row)
        if len(rows) < 2:
            return history, ledger, meta, marks
        start, stop = rows[0].timestamp, rows[-1].timestamp
        first, last = (
            Account.model_validate(rows[0].account),
            Account.model_validate(rows[-1].account),
        )
        account = last.model_copy()
        for field in ("fees", "funding", "realized_pnl"):
            setattr(account, field, getattr(last, field) - getattr(first, field))
        ledger = Ledger(account=account, instrument=instrument)
        meta.update(
            status="ready",
            start=start.astimezone(UTC).isoformat(),
            end=stop.astimezone(UTC).isoformat(),
            missing_minutes=hours + 1 - len(rows),
            opening_contracts=str(first.quantity),
        )
        fills = conn.execute(
            text("""
            SELECT f.payload AS fill,o.payload AS ord,d.payload->>'origin' AS origin
            FROM paper.fills f JOIN paper.orders o ON o.id=f.order_id
            LEFT JOIN paper.decisions d ON d.id=o.payload->>'decision_id'
            WHERE f.timestamp>:start AND f.timestamp<=:stop
            ORDER BY f.timestamp,f.payload->>'timestamp',f.id LIMIT 10001
        """),
            dict(start=start, stop=stop),
        ).all()
        if len(fills) > 10000:
            return history, ledger, meta | {"status": "window_too_busy"}, marks
        orders: dict[str, Order] = {}
        costs: dict[str, Decimal] = {}
        turnover = Decimal(0)
        position = first.quantity
        carry = bool(position)
        carry_fills = 0
        single_fees = Decimal(0)
        for record in fills:
            fill = Fill.model_validate(record.fill)
            order = Order.model_validate(record.ord)
            if fill.inst_id != instrument.inst_id:
                return history, ledger, meta | {"status": "mixed_instruments"}, marks
            source = record.origin or (
                "protection" if order.reason in {"STOP", "LOSS_LIMIT"} else "unknown"
            )
            costs[source] = costs.get(source, Decimal(0)) + fill.fee
            turnover += fill.price * fill.quantity * instrument.contract_btc
            if order.quantity == 1:
                single_fees += fill.fee
            orders[order.client_id] = order
            position += fill.quantity if order.side == "buy" else -fill.quantity
            if carry:
                carry_fills += 1
                carry = bool(position)
            else:
                ledger.fills.append(fill)
        if position != last.quantity or sum(costs.values(), Decimal(0)) != account.fees:
            return history, ledger, meta | {"status": "incomplete_ledger"}, marks
        ledger.orders = list(orders.values())
        meta.update(
            order_count=len(orders),
            one_contract_orders=sum(o.quantity == 1 for o in orders.values()),
            one_contract_fees=float(single_fees),
            fees_by_origin={k: float(v) for k, v in costs.items()},
            carry_fills_excluded_from_episodes=carry_fills,
            notional_turnover=float(turnover / Decimal(rows[0].equity))
            if Decimal(rows[0].equity) > 0
            else None,
        )
        episodes = completed_episodes(ledger) or []
        meta["reentries_120s"] = sum(
            a["side"] == b["side"]
            and (
                datetime.fromisoformat(b["start"]) - datetime.fromisoformat(a["closed"])
            ).total_seconds()
            <= 120
            for a, b in zip(episodes, episodes[1:], strict=False)
        )
        # Sample only within closed trades. No interpolation across missing feed data.
        if episodes:
            paths = conn.execute(
                text("""
                SELECT q.timestamp,q.price FROM unnest(CAST(:starts AS timestamptz[]),CAST(:ends AS timestamptz[])) AS ep(a,b)
                CROSS JOIN LATERAL generate_series(ep.a,ep.b,interval '10 seconds') AS bucket(t)
                CROSS JOIN LATERAL (
                  SELECT timestamp,payload->>'last' AS price FROM market.event
                  WHERE timestamp>=bucket.t AND timestamp<bucket.t+interval '10 seconds'
                    AND timestamp<=ep.b AND ingest_time<=ep.b AND source=:source AND payload->>'inst_id'=:inst
                  ORDER BY timestamp DESC LIMIT 1
                ) q ORDER BY q.timestamp
            """),
                {
                    "starts": [datetime.fromisoformat(r["start"]) for r in episodes[-100:]],
                    "ends": [datetime.fromisoformat(r["closed"]) for r in episodes[-100:]],
                    "source": instrument.source,
                    "inst": instrument.inst_id,
                },
            )
            marks = [(r.timestamp, float(r.price)) for r in paths]
        return history, ledger, meta, marks


def decision_history(
    engine: Engine, end: datetime, hours: int, changes_only: bool
) -> dict[str, Any]:
    start = end - timedelta(hours=hours)
    rows = []
    strategy = ReferenceStrategy()
    previous: datetime | None = None
    instrument = None
    with engine.connect() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        conn.execute(text("SET LOCAL statement_timeout = '4s'"))
        # Old builds stored the quote and decision with the same write timestamp.
        # Origin was not recorded. Never present inferred samples as actual decisions.
        for r in conn.execute(
            text("""
            SELECT d.timestamp,d.payload,s.payload->'quote' AS q,
                   s.payload->'account'->>'strategy_enabled' AS enabled
            FROM paper.decisions d LEFT JOIN LATERAL (
                SELECT payload FROM paper.snapshots
                WHERE timestamp=d.timestamp AND NOT (d.payload ? 'reference') LIMIT 1
            ) s ON true
            WHERE d.timestamp>=:since AND d.timestamp<=:until
            ORDER BY d.timestamp DESC,d.id DESC LIMIT 5001
        """),
            {"since": start - timedelta(minutes=65), "until": end},
        ):
            rows.append(r)
    result = []
    samples = []
    for r in reversed(rows):
        item = r.payload
        if (
            not item.get("reference")
            and r.q
            and r.enabled == "true"
            and item["action"] in {"HOLD", "OPEN_LONG", "OPEN_SHORT", "FLAT", "REDUCE"}
        ):
            if (
                instrument != r.q["inst_id"]
                or not previous
                or not 58 <= (r.timestamp - previous).total_seconds() <= 65
            ):
                strategy = ReferenceStrategy()
            previous = r.timestamp
            instrument = r.q["inst_id"]
            strategy.target(Decimal(r.q["last"]))
            if len(strategy.prices) == 60:
                item["inferred_reference"] = strategy.audit
        else:
            previous = None
        audit = item.get("reference") or {}
        if r.timestamp >= start and audit.get("policy") == "mf1":
            samples.append(audit)
        if r.timestamp >= start and (not changes_only or item["action"] != "HOLD"):
            result.append(item)
    return {
        "comparison": paired_targets(samples) if len(rows) <= 5000 else None,
        "rows": result[-500:][::-1],
        "truncated": len(rows) > 5000 or len(result) > 500,
    }
