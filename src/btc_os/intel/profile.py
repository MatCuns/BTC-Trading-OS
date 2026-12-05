"""Small point-in-time samples from matching historical clock slots."""

import math
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

from btc_os.domain import Quote
from btc_os.intel.context import sessions

ZONE = ZoneInfo("Europe/Berlin")
LOOKBACK_WEEKS = 12
MIN_WEEKS = 3
MIN_WINDOWS_PER_WEEK = 20
MINUTE = timedelta(minutes=1)
HOUR = timedelta(hours=1)


@dataclass(frozen=True)
class Minute:
    timestamp: datetime
    price: float
    spread_bps: float
    bid_contracts: float
    ask_contracts: float


@dataclass(frozen=True)
class Conditions:
    spread_bps: float
    volatility_bps: float
    bid_contracts: float
    ask_contracts: float


Sample = Callable[[Quote, Sequence[datetime], int, datetime], list[Minute]]


def historical_slots(stamp: datetime) -> list[datetime]:
    local = stamp.astimezone(ZONE).replace(minute=0, second=0, microsecond=0)
    active = sessions(stamp)
    out = []
    for week in range(1, LOOKBACK_WEEKS + 1):
        previous = local - timedelta(weeks=week)
        utc = previous.astimezone(UTC)
        if (
            utc.astimezone(ZONE).replace(tzinfo=None) == previous.replace(tzinfo=None)
            and sessions(utc) == active
        ):
            out.append(utc)
    return out


def conditions(minutes: Sequence[Minute]) -> Conditions | None:
    if (
        len(minutes) != 6
        or any(
            b.timestamp - a.timestamp != MINUTE for a, b in zip(minutes, minutes[1:], strict=False)
        )
        or any(item.price <= 0 for item in minutes)
    ):
        return None
    returns = [math.log(b.price / a.price) for a, b in zip(minutes, minutes[1:], strict=False)]
    observations = minutes[1:]
    return Conditions(
        spread_bps=median(item.spread_bps for item in observations),
        volatility_bps=math.sqrt(sum(value**2 for value in returns)) * 10_000,
        bid_contracts=median(item.bid_contracts for item in observations),
        ask_contracts=median(item.ask_contracts for item in observations),
    )


def baseline(
    starts: Sequence[datetime], samples: Sequence[Minute]
) -> tuple[Conditions | None, int, int]:
    indexed = {minute.timestamp: minute for minute in samples}
    usable = []
    total = 0
    for start in starts:
        windows = []
        for minute in range(5, 60):
            ends = [start + MINUTE * i for i in range(minute - 4, minute + 2)]
            block = [indexed[end] for end in ends if end in indexed]
            if window := conditions(block):
                windows.append(window)
        if len(windows) >= MIN_WINDOWS_PER_WEEK:
            total += len(windows)
            usable.append(
                Conditions(
                    *(
                        median(getattr(window, key) for window in windows)
                        for key in Conditions.__dataclass_fields__
                    )
                )
            )
    typical = (
        Conditions(
            *(
                median(getattr(value, key) for value in usable)
                for key in Conditions.__dataclass_fields__
            )
        )
        if len(usable) >= MIN_WEEKS
        else None
    )
    return typical, len(usable), total


class MarketProfile:
    def __init__(self, sample: Sample):
        self.sample = sample
        self.key: tuple[str, str, datetime] | None = None
        self.cached: tuple[Conditions | None, int, int] = (None, 0, 0)

    def evaluate(self, asof: datetime, quote: Quote | None, proposed: float) -> dict[str, Any]:
        local = asof.astimezone(ZONE)
        stamp = asof.astimezone(UTC).replace(second=0, microsecond=0)
        slot = stamp.replace(minute=0)
        result: dict[str, Any] = {
            "weekday": local.isoweekday(),
            "hour": local.hour,
            "timezone": ZONE.key,
            "utc_offset": local.strftime("%z"),
            "sessions": sessions(asof),
            "slot_start_utc": slot.isoformat(),
            "before_target": proposed,
            "after_target": proposed,
            "changed": False,
            "reasons": [],
        }
        if not quote or quote.source != "OKX_EEA_PUBLIC":
            return result | {"status": "market_feed_unavailable"}
        if not 0 <= (asof - quote.timestamp).total_seconds() <= 10:
            return result | {"status": "stale_quote"}
        key = (quote.inst_id, quote.source, slot)
        if self.key != key:
            starts = historical_slots(asof)
            self.cached = baseline(starts, self.sample(quote, starts, 60, asof))
            self.key = key
        typical, weeks, windows = self.cached
        recent = conditions(self.sample(quote, [stamp - 6 * MINUTE], 6, asof))
        result |= {
            "matched_weeks": weeks,
            "sample_windows": windows,
            "current": asdict(recent) if recent else None,
            "typical": asdict(typical) if typical else None,
        }
        if typical is None or recent is None:
            return result | {
                "status": "insufficient_history" if not typical else "insufficient_recent_quotes"
            }
        ratios = {
            key: current / usual if (usual := getattr(typical, key)) > 0 else None
            for key, current in asdict(recent).items()
        }
        reasons: list[str] = []
        if ratios["spread_bps"] is not None and ratios["spread_bps"] >= 2.0:
            reasons.append("wide_spread")
        if ratios["volatility_bps"] is not None and ratios["volatility_bps"] >= 2.5:
            reasons.append("unusual_volatility")
        for side in ("bid_contracts", "ask_contracts"):
            ratio = ratios[side]
            if ratio is not None and ratio < 0.4:
                reasons.append("thin_" + side.split("_")[0])
        return result | {
            "status": "ready",
            "ratios": ratios,
            "reasons": reasons,
            "after_target": 0.0 if reasons else proposed,
            "changed": bool(reasons and proposed),
        }
