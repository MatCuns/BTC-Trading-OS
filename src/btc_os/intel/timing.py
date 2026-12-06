import math
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from typing import Any

from btc_os.domain import Quote
from btc_os.intel.models import Event

WINDOWS = (("1h", timedelta(hours=1), 200), ("24h", timedelta(hours=24), 500))
Reference = Callable[[Quote, datetime, datetime], Quote | None]


def assess(
    target: float,
    asof: datetime,
    quote: Quote | None,
    available_events: Sequence[Event],
    reference: Reference,
    pre_event_returns: Callable[[Quote, datetime, datetime], Sequence[float]] | None = None,
) -> dict[str, Any]:
    shadow: dict[str, Any] = {
        "raw_target": target,
        "suggested_target": 0.0,
        "instrument": quote.inst_id if quote else None,
        "asof_utc": asof.isoformat(),
        "priced_in_probability": None,
        "mode": "shadow",
        "event": None,
    }
    if not target:
        return shadow | {"reason": "reference_strategy_flat"}
    if (
        not quote
        or quote.timestamp > asof
        or not 0 <= (asof - quote.timestamp).total_seconds() <= 10
    ):
        return shadow | {"reason": "fresh_quote_unavailable"}

    direction = 1 if target > 0 else -1

    def move(stamp: datetime) -> float | None:
        baseline = reference(quote, stamp, asof)
        return float((quote.last / baseline.last - 1) * 10000) if baseline else None

    market = {label: move(quote.timestamp - window) for label, window, _ in WINDOWS}
    extensions = [
        max(0.0, direction * value / limit)
        for label, _, limit in WINDOWS
        if (value := market[label]) is not None
    ]
    allowance = 1 - min(1.0, max(extensions, default=0.0))
    reason = "market_movement" if allowance < 1 else "market_not_extended"

    eligible = [
        event
        for event in available_events
        if event.status == "valid"
        and event.document.verified_source
        and event.processed_at <= asof < event.expires_at
        and event.document.first_seen_at <= event.processed_at
        and event.document.published_at is not None
        and event.document.published_at <= min(quote.timestamp, event.document.first_seen_at)
        and event.extraction is not None
        and event.extraction.asset_scope != "unrelated"
        and event.extraction.relevance >= 0.5
        and event.extraction.extraction_reliability >= 0.5
        and event.extraction.directional_implication == ("bullish" if direction > 0 else "bearish")
    ]
    event = max(
        eligible, key=lambda e: (e.document.published_at or e.processed_at, e.id), default=None
    )
    if event and (published := event.document.published_at):
        at_release = reference(quote, published, asof)
        before_release = reference(quote, published - timedelta(minutes=30), asof)
        post = float((quote.last / at_release.last - 1) * 10000) if at_release else None
        total = float((quote.last / before_release.last - 1) * 10000) if before_release else None
        pre = (
            float((at_release.last / before_release.last - 1) * 10000)
            if at_release and before_release
            else None
        )
        age = (asof - published).total_seconds()
        # Volatility is measured using quotes strictly before this event.
        minute_returns = pre_event_returns(quote, published, asof) if pre_event_returns else ()
        rms = (
            math.sqrt(sum(value**2 for value in minute_returns) / len(minute_returns))
            if len(minute_returns) >= 20
            else None
        )
        normalization = max(50.0, rms * math.sqrt(30) * 2) if rms is not None else None
        aligned = [direction * value for value in (post, total) if value is not None]
        score = (
            min(1.0, max(0.0, max(aligned) / normalization)) if aligned and normalization else None
        )
        phase = "history_incomplete"
        if pre is not None and post is not None:
            if direction * pre > 0 and direction * post < 0:
                phase = "reversal_after_release"
            elif direction * pre > max(0, direction * post):
                phase = "predominantly_before_release"
            elif direction * post > 0:
                phase = "extension_after_release"
            else:
                phase = "no_aligned_move"
        shadow["event"] = {
            "id": event.id,
            "event_key": event.document.event_key,
            "direction": direction,
            "published_at": published.isoformat(),
            "news_age_seconds": age,
            "ingestion_delay_seconds": (event.document.first_seen_at - published).total_seconds(),
            "processing_delay_seconds": (
                event.processed_at - event.document.first_seen_at
            ).total_seconds(),
            "pre_publication_bps": pre,
            "post_publication_bps": post,
            "since_30m_before_bps": total,
            "pre_event_volatility_bps": rms,
            "priced_in_score": score,
            "reaction_phase": phase,
            "quality": "available" if score is not None else "insufficient_history",
        }
        news_allowance = (1 - score) * max(0.0, 1 - age / 7200) if score is not None else 0.0
        if news_allowance < allowance:
            allowance, reason = news_allowance, "news_age_or_price_reaction"
    if any(value is None for value in market.values()):
        allowance, reason = 0.0, "market_history_incomplete"
    return shadow | {
        "market_move_bps": market,
        "suggested_target": round(target * allowance, 6),
        "reason": reason,
    }
