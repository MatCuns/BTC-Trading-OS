"""Experimental PAPER policy. Never consumes raw text or waits on an external API."""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from btc_os.intel.context import EXPERTS, directional_scores
from btc_os.intel.models import Signal

MARKET = {"microstructure", "derivatives", "crypto_breadth"}
MIN_COVERAGE = 0.10
MIN_EDGE = 0.02  # dimensionless score, not a return or an expected profit
ZERO = Decimal(0)


def multifactor_target(
    raw: Decimal,
    position: Decimal,
    snapshot: dict[str, Any],
    instrument: str,
    stamp: datetime,
) -> tuple[Decimal, dict[str, Any]]:
    """Revalidate the last persisted score at decision time. Close before changing sides."""
    audit: dict[str, Any] = {"policy": "mf1", "min_coverage": MIN_COVERAGE, "min_net": MIN_EDGE}

    def result(reason: str, target: Decimal = ZERO) -> tuple[Decimal, dict[str, Any]]:
        return target, audit | {"factor_reason": reason, "candidate": str(target)}

    if snapshot.get("status") != "ready":
        return result("intelligence_unavailable")
    try:
        asof = datetime.fromisoformat(snapshot["asof_utc"])
        audit["score_at"] = asof.isoformat()
        if snapshot["shadow"]["instrument"] != instrument:
            return result("instrument_mismatch")
        if not timedelta(0) <= stamp - asof <= timedelta(seconds=90):
            return result("score_out_of_time")
        signals = [Signal.model_validate(row) for row in snapshot["experts"]]
        if len(signals) != len(EXPERTS) or {s.expert for s in signals} != set(EXPERTS):
            return result("invalid_factors")
        fresh = [s for s in signals if s.evidence_count > 0 and s.asof_utc <= asof < s.expiry_utc]
        scores = directional_scores(fresh, stamp)
    except (ValueError, KeyError, TypeError, OverflowError):
        return result("invalid_snapshot")
    contributions = {
        row["expert"]: row["contribution"]
        for row in scores["factors"]
        if row["contribution"] is not None
    }
    net = scores["coverage_adjusted_net"]
    coverage = scores["coverage"]
    side = 1 if raw > 0 else -1
    aligned = [name for name, value in contributions.items() if raw and value * side > 0]
    audit.update(coverage=coverage, adjusted_net=net, contributions=contributions, aligned=aligned)
    if not raw:
        return result("reference_flat")
    if position * raw < 0:
        return result("close_before_reversal")
    if net is None or coverage < MIN_COVERAGE or not MARKET.intersection(contributions):
        return result("insufficient_coverage")
    if net * side <= -MIN_EDGE:
        return result("factors_opposed")
    if len(aligned) >= 2 and MARKET.intersection(aligned) and net * side >= MIN_EDGE:
        return result("confirmed", raw)
    # Hysteresis: preserve a same-side position through weak signals. The
    # execution layer permits only reductions while agreement is weak.
    if position * raw > 0:
        return result("hold_without_increase", raw)
    return result("insufficient_agreement")


def paired_targets(samples: list[dict[str, Any]]) -> dict[str, Any]:
    """Indicative target returns in bp of equity. No claims about actual fills."""
    result: dict[str, Any] = {
        "samples": len(samples),
        "different": 0,
        "intervals": 0,
        "segments": 0,
    }
    reasons: dict[str, int] = {}
    for sample in samples:
        reason = sample["factor_reason"]
        reasons[reason] = reasons.get(reason, 0) + 1
        result["different"] += int(Decimal(sample["raw_target"]) != Decimal(sample["candidate"]))
    result["reasons"] = reasons
    # Compare identical adjacent observations. Charge entry/exit at both
    # boundaries of each uninterrupted segment, including the last mark.
    for key in ("raw_target", "candidate"):
        gross = costs = previous = 0.0
        intervals = segments = 0
        end_cost: float | None = None
        for a, b in zip(samples, samples[1:], strict=False):
            seconds = (
                datetime.fromisoformat(b["at"]) - datetime.fromisoformat(a["at"])
            ).total_seconds()
            if not (
                58 <= seconds <= 90
                and a["instrument"] == b["instrument"]
                and a["session"] == b["session"]
            ):
                costs += abs(previous) * (end_cost or 0.0)
                previous = 0.0
                end_cost = None
                continue
            if end_cost is None:
                segments += 1
            weight = float(a[key])
            gross += weight * (float(b["price"]) / float(a["price"]) - 1) * 10000
            costs += abs(weight - previous) * a["one_way_bp"]
            end_cost = b["one_way_bp"]
            previous = weight
            intervals += 1
        costs += abs(previous) * (end_cost or 0.0)
        result.update(intervals=intervals, segments=segments)
        result[key] = {
            "gross_bp": round(gross, 4),
            "cost_bp": round(costs, 4),
            "net_bp": round(gross - costs, 4) if intervals else None,
        }
    return result
