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


def composite(signals: list[Signal], stamp: datetime) -> tuple[float | None, float]:
    available = [
        (WEIGHTS[s.expert] * s.quality, s.score)
        for s in signals
        if s.asof_utc <= stamp < s.expiry_utc and s.score is not None and s.quality
    ]
    coverage = sum(weight for weight, _ in available)
    score = sum(weight * value for weight, value in available if value is not None)
    return (round(score / coverage, 5) if coverage else None), round(coverage, 5)


def finite(value: Any) -> float:
    x = float(value)
    if not math.isfinite(x):
        raise ValueError("Non-finite market observation")
    return x
