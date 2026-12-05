import math
from datetime import datetime, timedelta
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
        and signal.availability in {"real_time", "delayed", "market_closed"}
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
            }
        )
    return {
        "long": round(long, 5) if coverage else None,
        "short": round(short, 5) if coverage else None,
        "coverage": round(coverage, 5),
        "net": round(long - short, 5) if coverage else None,
        "factors": factors,
    }


def composite(signals: list[Signal], stamp: datetime) -> tuple[float | None, float]:
    result = directional_scores(signals, stamp)
    return result["net"], result["coverage"]


def finite(value: Any) -> float:
    x = float(value)
    if not math.isfinite(x):
        raise ValueError("Non-finite market observation")
    return x
