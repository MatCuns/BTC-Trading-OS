from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from btc_os.domain import NewsEvent, Quote
from btc_os.storage import Store

D = Decimal
NEWS_RETENTION = timedelta(hours=24)
BASELINE_TOLERANCE = timedelta(minutes=5)
MARKET_WINDOWS = (("1h", timedelta(hours=1), D("200")), ("24h", NEWS_RETENTION, D("500")))
NEWS_WINDOW = timedelta(minutes=30)
NEWS_MOVE_BPS = D("200")
NEWS_FRESHNESS_SECONDS = D("7200")


def assess_entry(
    store: Store,
    quote: Quote,
    as_of: datetime,
    direction: int,
    news: list[NewsEvent],
) -> tuple[Decimal, dict[str, Any]]:
    def move_since(cutoff: datetime) -> Decimal | None:
        if cutoff > quote.timestamp:
            return None
        baseline = store.quote_at(
            quote.inst_id, quote.source, cutoff, cutoff - BASELINE_TOLERANCE, as_of
        )
        return (quote.last / baseline.last - 1) * 10_000 if baseline else None

    market_scores = []
    market_returns = {}
    for label, window, limit in MARKET_WINDOWS:
        move = move_since(quote.timestamp - window)
        market_returns[label] = move
        if move is not None:
            market_scores.append(min(D(1), max(D(0), direction * move / limit)))

    matching = [
        item
        for item in news
        if item.inst_id == quote.inst_id
        and item.direction == ("bullish" if direction > 0 else "bearish")
        and as_of - NEWS_RETENTION < item.published_at <= as_of
        and item.first_seen_at <= as_of
    ]
    event = max(matching, key=lambda item: (item.published_at, item.event_id), default=None)
    score = None
    freshness = D(1)
    event_audit = None
    if event:
        age = (as_of - event.published_at).total_seconds()
        move = move_since(event.published_at)
        # Compare with a pre-publication anchor too so a late headline doesn't
        # reset the price baseline after the market has already moved.
        pre_window_move = move_since(event.published_at - NEWS_WINDOW)
        known_moves = [direction * value for value in (move, pre_window_move) if value is not None]
        if known_moves:
            score = min(D(1), max(D(0), max(known_moves) / NEWS_MOVE_BPS))
        freshness = max(D(0), 1 - D(str(age)) / NEWS_FRESHNESS_SECONDS)
        event_audit = {
            "event_id": event.event_id,
            "source": event.source,
            "published_at": event.published_at.isoformat(),
            "first_seen_at": event.first_seen_at.isoformat(),
            "age_seconds": round(age, 1),
            "ingestion_delay_seconds": (event.first_seen_at - event.published_at).total_seconds(),
            "post_publication_bps": str(move) if move is not None else None,
            "since_30m_pre_publication_bps": str(pre_window_move)
            if pre_window_move is not None
            else None,
            "priced_in_score": float(score) if score is not None else None,
            "priced_in_probability": None,
        }

    market_score = max(market_scores, default=D(0))
    multiplier = min(1 - market_score, freshness * (1 - (score or D(0))))
    if any(move is None for move in market_returns.values()) or (event and score is None):
        multiplier = D(0)
    return multiplier, {
        "as_of": as_of.isoformat(),
        "direction": "long" if direction > 0 else "short",
        "market_move_bps": {
            name: str(move) if move is not None else None for name, move in market_returns.items()
        },
        "market_extension_score": float(market_score) if market_scores else None,
        "news": event_audit,
        "entry_multiplier": float(multiplier),
    }
