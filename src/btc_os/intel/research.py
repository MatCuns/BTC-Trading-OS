"""Small-sample diagnostics for observed PAPER data and chronological calibration."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from statistics import mean, stdev
from typing import Any

from btc_os.domain import Ledger

MIN_MINUTES = 30


@dataclass(frozen=True)
class Outcome:
    timestamp: datetime
    outcome_known_at: datetime
    score: float
    priced_in: bool


def calibration_report(rows: Sequence[Outcome]) -> dict[str, Any]:
    """Fit bucket frequencies on an earlier sample, then score an untouched time holdout."""
    ordered = sorted(rows, key=lambda row: row.timestamp)
    if not all(0 <= row.score <= 1 and row.timestamp < row.outcome_known_at for row in ordered):
        raise ValueError("Invalid score or outcome timestamp")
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


def observed_metrics(
    history: Sequence[dict[str, Any]], ledger: Ledger, round_trip_cost: float
) -> dict[str, Any]:
    minute: dict[str, tuple[float, float]] = {}
    for item in history:
        if item.get("equity") is not None:
            minute[item["timestamp"][:16]] = (float(item["equity"]), float(item["price"]))
    points = list(minute.values())
    result: dict[str, Any] = {
        "return_sample_minutes": len(points),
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
    for value in equity:
        peak = max(peak, value)
        if peak > 0:
            worst = max(worst, 1 - value / peak)
    result |= {
        "benchmark_return": price[-1] / price[0] * (1 - round_trip_cost) - 1
        if price[0] > 0
        else None,
        "sample_return": equity[-1] / equity[0] - 1 if equity[0] > 0 else None,
        "observed_max_drawdown": worst,
        "consecutive_minute_returns": len(values),
    }
    if len(values) >= MIN_MINUTES:
        deviation = stdev(values)
        downside = math.sqrt(mean(min(0, v) ** 2 for v in values))
        result["sharpe_per_minute"] = mean(values) / deviation if deviation else None
        result["sortino_per_minute"] = mean(values) / downside if downside else None
    if len(values) >= 100:
        tail = sorted(values)[: math.ceil(len(values) * 0.05)]
        result["historical_var95_per_minute"] = max(0, -tail[-1])
        result["historical_es95_per_minute"] = max(0, -mean(tail))
    return result
