"""Small-sample diagnostics for observed PAPER data and chronological calibration."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from statistics import mean, stdev
from typing import Any

from btc_os.domain import Ledger, Quote
from btc_os.intel.context import sessions

MIN_MINUTES = 30


@dataclass(frozen=True)
class Outcome:
    timestamp: datetime
    outcome_known_at: datetime
    score: float
    priced_in: bool


def calibration_report(rows: Sequence[Outcome]) -> dict[str, Any]:
    """Fit bucket frequencies on an earlier sample, then score an untouched time holdout."""
    candidates = sorted(rows, key=lambda row: row.timestamp)
    if not all(0 <= row.score <= 1 and row.timestamp < row.outcome_known_at for row in candidates):
        raise ValueError("Invalid score or outcome timestamp")
    ordered: list[Outcome] = []
    for row in candidates:
        if not ordered or row.timestamp >= ordered[-1].outcome_known_at:
            ordered.append(row)
    n = len(ordered)
    report: dict[str, Any] = {"n": n, "status": "insufficient_observations"}
    if n < 100:
        return report
    split = ordered[int(n * 0.7)].timestamp
    train = [row for row in ordered if row.outcome_known_at < split]
    test = [row for row in ordered if row.timestamp >= split]
    if len(train) < 70 or len(test) < 30:
        return report | {"train": len(train), "test": len(test)}

    def bin_index(score: float) -> int:
        return min(4, int(score * 5))

    groups = [[row for row in train if bin_index(row.score) == group] for group in range(5)]
    baseline = mean(row.priced_in for row in train)
    probabilities = [
        (sum(row.priced_in for row in group) + 1) / (len(group) + 2) for group in groups
    ]
    if any(len(groups[bin_index(row.score)]) < 10 for row in test):
        return report | {"train": len(train), "test": len(test), "reason": "sparse_score_bins"}
    reliability = []
    errors: list[float] = []
    for i, probability in enumerate(probabilities):
        subset = [row for row in test if bin_index(row.score) == i]
        if subset:
            reliability.append(
                {
                    "score_bin": i,
                    "predicted": probability,
                    "observed": mean(row.priced_in for row in subset),
                    "n": len(subset),
                }
            )
            errors.extend((probability - row.priced_in) ** 2 for row in subset)
    brier = mean(errors)
    baseline_brier = mean((baseline - row.priced_in) ** 2 for row in test)
    return {
        "n": n,
        "train": len(train),
        "test": len(test),
        "split_utc": split.isoformat(),
        "status": "evaluation_only",
        "brier": brier,
        "baseline_brier": baseline_brier,
        "reliability": reliability,
    }


def residual_move_bps(entry: Quote, exit_: Quote, direction: int, friction_bps: float) -> float:
    if direction == 1:
        return float((exit_.bid / entry.ask - 1) * 10_000) - friction_bps
    if direction == -1:
        return float((entry.bid - exit_.ask) / entry.bid * 10_000) - friction_bps
    raise ValueError("Expected signed direction")


@dataclass
class TradeEpisode:
    start: datetime
    side: str
    entry_price: Decimal
    realized: Decimal = Decimal(0)
    fees: Decimal = Decimal(0)


def completed_episodes(ledger: Ledger) -> list[dict[str, Any]] | None:
    orders = {item.client_id: item for item in ledger.orders}
    fills = sorted(ledger.fills, key=lambda fill: fill.timestamp)
    if any(fill.client_id not in orders for fill in fills):
        return None
    deltas = [
        fill.quantity if orders[fill.client_id].side == "buy" else -fill.quantity for fill in fills
    ]
    if sum(deltas, Decimal(0)) != ledger.account.quantity:
        return None  # The bounded ledger window starts in the middle of a position.
    quantity = Decimal(0)
    episode: TradeEpisode | None = None
    completed: list[dict[str, Any]] = []
    for fill, delta in zip(fills, deltas, strict=True):
        if not quantity:
            episode = TradeEpisode(fill.timestamp, "long" if delta > 0 else "short", fill.price)
        if episode is None or quantity * (quantity + delta) < 0:
            return None  # A reversal must produce distinct closing and opening fills.
        quantity += delta
        episode.realized += fill.realized_pnl
        episode.fees += fill.fee
        if not quantity:
            pnl = episode.realized - episode.fees
            completed.append(
                {
                    "start": episode.start.isoformat(),
                    "closed": fill.timestamp.isoformat(),
                    "side": episode.side,
                    "entry_price": float(episode.entry_price),
                    "net_before_funding": float(pnl),
                    "fee": float(episode.fees),
                    "duration_seconds": (fill.timestamp - episode.start).total_seconds(),
                }
            )
    return completed


def attribution(
    ledger: Ledger,
    marks: Sequence[tuple[datetime, float]] = (),
    contexts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    episodes = completed_episodes(ledger)
    if episodes is None:
        return {"coverage": "insufficient_fill_history"}
    winners = [row["net_before_funding"] for row in episodes if row["net_before_funding"] > 0]
    losers = [-row["net_before_funding"] for row in episodes if row["net_before_funding"] < 0]
    hours: dict[str, dict[str, float | int]] = {}
    days: dict[str, dict[str, float | int]] = {}
    groups: dict[str, dict[str, float | int]] = {}
    excursions: list[tuple[float, float]] = []
    regimes: dict[str, dict[str, float | int]] = {}
    factors: dict[str, dict[str, float | int]] = {}
    matched = 0
    for row in episodes:
        dt = datetime.fromisoformat(row["closed"])
        start = datetime.fromisoformat(row["start"])
        sampled = [(at, price) for at, price in marks if start <= at <= dt]
        if (
            len(sampled) >= 2
            and (sampled[0][0] - start).total_seconds() <= 60
            and (dt - sampled[-1][0]).total_seconds() <= 60
            and all(
                (b[0] - a[0]).total_seconds() <= 120
                for a, b in zip(sampled, sampled[1:], strict=False)
            )
        ):
            direction = 1 if row["side"] == "long" else -1
            excursions_bps = [
                direction * (price / row["entry_price"] - 1) * 10_000 for _, price in sampled
            ]
            excursions.append((min(0.0, *excursions_bps), max(0.0, *excursions_bps)))
        cohort = " / ".join(sessions(dt)) or "Outside sessions"
        for table, key in (
            (hours, dt.strftime("%H:00")),
            (days, dt.strftime("%a")),
            (groups, cohort),
        ):
            cell = table.setdefault(key, {"n": 0, "net": 0.0})
            cell["n"] += 1
            cell["net"] += row["net_before_funding"]
        context = (contexts or {}).get(start.astimezone(UTC).isoformat())
        if context:
            matched += 1
            regime = context.get("regime", {})
            label = " / ".join(
                regime.get(key, "unavailable") for key in ("trend", "volatility", "liquidity")
            )
            bucket = regimes.setdefault(label, {"n": 0, "net": 0.0})
            bucket["n"] += 1
            bucket["net"] += row["net_before_funding"]
            side = 1 if row["side"] == "long" else -1
            for factor in context.get("signals", {}).get("factors", []):
                contribution = factor.get("contribution")
                if contribution:
                    alignment = "aligned" if contribution * side > 0 else "opposed"
                    key = f"{factor['expert']} · {alignment}"
                    bucket = factors.setdefault(key, {"n": 0, "net": 0.0})
                    bucket["n"] += 1
                    bucket["net"] += row["net_before_funding"]
    return {
        "coverage": "bounded_session_ledger",
        "n_closed": len(episodes),
        "win_rate": len(winners) / len(episodes) if episodes else None,
        "profit_factor": sum(winners) / sum(losers) if losers else None,
        "payoff_ratio": mean(winners) / mean(losers) if winners and losers else None,
        "mean_holding_seconds": mean(row["duration_seconds"] for row in episodes)
        if episodes
        else None,
        "excursion_sample_episodes": len(excursions),
        "mean_mae_bps": mean(pair[0] for pair in excursions) if excursions else None,
        "mean_mfe_bps": mean(pair[1] for pair in excursions) if excursions else None,
        "pnl_by_utc_hour": hours,
        "pnl_by_utc_weekday": days,
        "pnl_by_clock_session": groups,
        "pnl_by_entry_regime": regimes,
        "factor_alignment_cohorts": factors,
        "entry_context_episodes": matched,
    }


def observed_metrics(
    history: Sequence[dict[str, Any]],
    ledger: Ledger,
    round_trip_cost: float,
    contexts: dict[str, Any] | None = None,
    paths: list[tuple[datetime, float]] | None = None,
) -> dict[str, Any]:
    minute: dict[str, tuple[float, float]] = {}
    marks: dict[str, tuple[datetime, float]] = {}
    for item in history:
        if item.get("equity") is not None:
            minute[item["timestamp"][:16]] = (float(item["equity"]), float(item["price"]))
            marks[item["timestamp"][:16]] = (
                datetime.fromisoformat(item["timestamp"]),
                float(item["price"]),
            )
    points = list(minute.values())
    result: dict[str, Any] = {
        "return_sample_minutes": len(points),
        "completed_trade_attribution": attribution(
            ledger, list(marks.values()) if paths is None else paths, contexts
        ),
        "mean_observed_spread_bps": mean(spreads)
        if (
            spreads := [
                float(row["spread_bps"]) for row in history if row.get("spread_bps") is not None
            ]
        )
        else None,
        "fee_total": float(ledger.account.fees),
        "funding_total": float(ledger.account.funding),
        "realized_gross": float(ledger.account.realized_pnl),
        "realized_after_costs": float(
            ledger.account.realized_pnl - ledger.account.fees + ledger.account.funding
        ),
        "benchmark_return": None,
        "sample_return": None,
        "observed_max_drawdown": None,
        "sharpe_per_minute": None,
        "sortino_per_minute": None,
        "historical_var95_per_minute": None,
        "historical_es95_per_minute": None,
        "observed_return_to_drawdown": None,
        "return_variance_per_minute": None,
        "notional_turnover": None,
        "normalized_curve": [],
    }
    if len(points) < 2:
        return result
    equity, price = zip(*points, strict=True)
    by_time = tuple(datetime.fromisoformat(key) for key in minute)
    values = [
        b / a - 1
        for i, (a, b) in enumerate(zip(equity, equity[1:], strict=False))
        if a > 0 and (by_time[i + 1] - by_time[i]).total_seconds() == 60
    ]
    peak, worst = equity[0], 0.0
    curve = []
    for (stamp, _), value, mark in zip(marks.values(), equity, price, strict=True):
        peak = max(peak, value)
        if peak > 0:
            worst = max(worst, 1 - value / peak)
        if equity[0] > 0 and price[0] > 0:
            curve.append(
                {
                    "timestamp": stamp.isoformat(),
                    "paper": value / equity[0],
                    "benchmark": mark / price[0] * (1 - round_trip_cost),
                    "drawdown": 1 - value / peak if peak > 0 else None,
                }
            )
    result |= {
        "benchmark_return": price[-1] / price[0] * (1 - round_trip_cost) - 1
        if price[0] > 0
        else None,
        "sample_return": equity[-1] / equity[0] - 1 if equity[0] > 0 else None,
        "observed_max_drawdown": worst,
        "consecutive_minute_returns": len(values),
        "normalized_curve": curve,
    }
    if worst and equity[0] > 0:
        result["observed_return_to_drawdown"] = (equity[-1] / equity[0] - 1) / worst
    if len(values) >= MIN_MINUTES:
        deviation = stdev(values)
        downside = math.sqrt(mean(min(0, v) ** 2 for v in values))
        result["sharpe_per_minute"] = mean(values) / deviation if deviation else None
        result["sortino_per_minute"] = mean(values) / downside if downside else None
        result["return_variance_per_minute"] = deviation**2
    if ledger.instrument and equity[0] > 0:
        start, end = next(iter(marks.values()))[0], next(reversed(marks.values()))[0]
        result["notional_turnover"] = (
            sum(
                float(fill.quantity * fill.price * ledger.instrument.contract_btc)
                for fill in ledger.fills
                if start <= fill.timestamp <= end and fill.inst_id == ledger.instrument.inst_id
            )
            / equity[0]
        )
    if len(values) >= 100:
        tail = sorted(values)[: math.ceil(len(values) * 0.05)]
        result["historical_var95_per_minute"] = max(0, -tail[-1])
        result["historical_es95_per_minute"] = max(0, -mean(tail))
    return result
