import math
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from statistics import StatisticsError, correlation, mean, stdev
from typing import Any
from zoneinfo import ZoneInfo

from btc_os.domain import Quote
from btc_os.intel.models import Expert, Signal

SESSIONS = (
    ("Asia", ZoneInfo("Asia/Tokyo"), 9, 17),
    ("EU", ZoneInfo("Europe/London"), 8, 17),
    ("US", ZoneInfo("America/New_York"), 8, 17),
)
EXPERTS: tuple[Expert, ...] = (
    "macro",
    "cross_asset",
    "microstructure",
    "derivatives",
    "news",
    "crypto_breadth",
)
WEIGHTS: dict[Expert, float] = {
    "macro": 0.2,
    "cross_asset": 0.2,
    "microstructure": 0.15,
    "derivatives": 0.1,
    "news": 0.2,
    "crypto_breadth": 0.15,
}
FRED_SERIES = {
    "SP500": "S&P 500",
    "NASDAQ100": "NASDAQ 100",
    "DGS10": "US 10-year yield",
    "DTWEXBGS": "US broad dollar index",
    "DEXJPUS": "USDJPY",
    "DEXCHUS": "USDCNY onshore",
    "DEXUSEU": "EURUSD",
    "GOLDAMGBD228NLBM": "London gold",
}


def sessions(stamp: datetime) -> list[str]:
    return [
        name
        for name, tz, opens, closes in SESSIONS
        if (local := stamp.astimezone(tz)).weekday() < 5 and opens <= local.hour < closes
    ]


def order_flow(quote: Quote, buy: float, sell: float, trades: int, stamp: datetime) -> Signal:
    size = quote.bid_size + quote.ask_size
    mid = (quote.bid + quote.ask) / 2
    obi = float((quote.bid_size - quote.ask_size) / size) if size else None
    microprice = (
        float((quote.ask * quote.bid_size + quote.bid * quote.ask_size) / size) if size else None
    )
    flow = (buy - sell) / (buy + sell) if buy + sell else None
    values: dict[str, float | int | str | None] = {
        "source": quote.source,
        "top_book_imbalance": obi,
        "microprice": microprice,
        "aggressor_imbalance": flow,
        "spread_bps": float((quote.ask - quote.bid) / mid * 10_000),
        "trades": trades,
        "trade_contracts": buy + sell if trades else None,
    }
    active = (
        quote.source == "OKX_EEA_PUBLIC" and 0 <= (stamp - quote.timestamp).total_seconds() <= 10
    )
    return Signal(
        expert="microstructure",
        asof_utc=stamp,
        expiry_utc=stamp + timedelta(seconds=75),
        horizon="1m",
        availability="real_time" if active else "unavailable",
        quality=0.5 if active and flow is not None else 0,
        score=flow if active else None,
        evidence_count=trades if active else 0,
        values=values,
    )


def directional_scores(signals: list[Signal], stamp: datetime) -> dict[str, Any]:
    eligible = [
        signal
        for signal in signals
        if signal.asof_utc <= stamp < signal.expiry_utc
        and signal.availability in {"real_time", "delayed"}
        and signal.score is not None
        and signal.quality > 0
    ]
    coverage = sum(WEIGHTS[signal.expert] * signal.quality for signal in eligible)
    long, short = 0.0, 0.0
    factors = []
    for signal in signals:
        weight = WEIGHTS[signal.expert]
        fresh = signal.asof_utc <= stamp < signal.expiry_utc
        effective = weight * signal.quality / coverage if signal in eligible and coverage else 0
        contribution = signal.score * effective if signal.score is not None and effective else None
        if contribution is not None:
            long += max(0, contribution)
            short += max(0, -contribution)
        factors.append(
            {
                "expert": signal.expert,
                "source": signal.values.get("source"),
                "availability": signal.availability if fresh else "stale",
                "asof_utc": signal.asof_utc.isoformat() if signal.evidence_count else None,
                "expiry_utc": signal.expiry_utc.isoformat(),
                "raw_score": signal.score,
                "base_weight": weight,
                "effective_weight": round(effective, 5),
                "contribution": round(contribution, 5) if contribution is not None else None,
                "evidence_count": signal.evidence_count,
                "model_version": signal.model_version,
                "expected_direction": signal.values.get("expected_direction"),
                "observed_move_bps": signal.values.get("observed_move_bps"),
                "reason": signal.values.get("reason"),
            }
        )
    return {
        "long": round(long, 5) if coverage else None,
        "short": round(short, 5) if coverage else None,
        "coverage": round(coverage, 5),
        "net": round(long - short, 5) if coverage else None,
        "coverage_adjusted_net": round((long - short) * coverage, 5) if coverage else None,
        "factors": factors,
    }


def derivatives_pressure(
    previous: tuple[datetime, str, float, float] | None,
    stamp: datetime,
    quote: Quote,
    contracts: float | None,
) -> tuple[float | None, dict[str, float | str | None]]:
    if (
        previous is None
        or contracts is None
        or contracts <= 0
        or previous[1] != quote.inst_id
        or not timedelta(0) < stamp - previous[0] <= timedelta(minutes=3)
        or not 0 <= (stamp - quote.timestamp).total_seconds() <= 10
    ):
        return None, {"reason": "requires two fresh OI and price samples"}
    oi_move = math.log(contracts / previous[2]) * 10_000
    price_move = math.log(float(quote.last) / previous[3]) * 10_000
    # Growing participation can corroborate an observed direction. OI, including
    # falling OI during an unwind, does not identify a direction by itself.
    score = math.tanh(price_move / 25) if oi_move > 0 and price_move else None
    return score, {
        "oi_change_bps": oi_move,
        "price_change_bps": price_move,
        "reason": "price with rising OI" if score is not None else "no directional OI confirmation",
    }


def cross_asset_pressure(
    series: Mapping[str, Sequence[tuple[date, float]]], btc: Mapping[date, float]
) -> tuple[float | None, float, dict[str, float | int | str | None]]:
    estimates: list[tuple[float, float]] = []
    details: dict[str, float | int | str | None] = {}
    for name, points in series.items():
        pairs = [
            (
                b - a if name == "US 10-year yield" else math.log(b / a),
                math.log(btc[end] / btc[start]),
            )
            for (start, a), (end, b) in zip(points, points[1:], strict=False)
            if start in btc and end in btc and (name == "US 10-year yield" or min(a, b) > 0)
        ]
        details[f"{name} paired returns"] = len(pairs)
        if len(pairs) < 21 or points[-1][0] not in btc or points[-2][0] not in btc:
            continue
        x, y = zip(*pairs[:-1], strict=True)
        x, y = x[-20:], y[-20:]
        try:
            rho = correlation(x, y)
            recent = correlation(x[-10:], y[-10:])
            if rho * recent <= 0:
                details[f"{name} relationship"] = "unstable"
                continue
            z = (pairs[-1][0] - mean(x)) / stdev(x)
        except StatisticsError:
            continue
        strength = min(abs(rho), abs(recent))
        estimates.append((math.tanh(z / 2) * math.copysign(1, rho), strength))
        details |= {f"{name} correlation 20": rho, f"{name} correlation 10": recent}
    weight = sum(strength for _, strength in estimates)
    if not weight:
        return None, 0, details | {"reason": "insufficient stable paired daily observations"}
    return (
        sum(value * strength for value, strength in estimates) / weight,
        weight / len(series),
        details | {"paired_series": len(estimates), "reason": "lagged rolling co-movement"},
    )


def composite(signals: list[Signal], stamp: datetime) -> tuple[float | None, float]:
    result = directional_scores(signals, stamp)
    return result["net"], result["coverage"]


def finite(value: Any) -> float:
    x = float(value)
    if not math.isfinite(x):
        raise ValueError("Non-finite market observation")
    return x
