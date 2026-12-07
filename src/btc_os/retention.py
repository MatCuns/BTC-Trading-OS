"""Manual, bounded retention for expired market quotes."""

from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine


def prune_market_quotes(
    engine: Engine, *, apply: bool = False, batches: int = 1, batch_size: int = 10_000
) -> dict[str, Any]:
    if not 1 <= batches <= 12 or not 1 <= batch_size <= 10_000:
        raise ValueError("Retention limits exceeded")
    with engine.begin() as conn:
        conn.execute(text("SET LOCAL TIME ZONE 'UTC'"))
        conn.execute(text("SET LOCAL statement_timeout = '15s'"))
        limit = conn.scalar(text("SELECT CURRENT_TIMESTAMP - interval '1 year'"))
        if not isinstance(limit, datetime):
            raise RuntimeError("Invalid market retention cutoff")
        oldest = conn.scalar(text("SELECT min(timestamp) FROM market.event"))
    deleted = 0
    completed = 0
    for _ in range(batches if apply else 0):
        with engine.begin() as conn:
            conn.execute(text("SET LOCAL lock_timeout = '1s'"))
            conn.execute(text("SET LOCAL statement_timeout = '15s'"))
            locked = conn.scalar(text("SELECT pg_try_advisory_xact_lock(82461330)"))
            if not locked:
                break
            count = conn.scalar(
                text("""
                    WITH expired AS (
                        SELECT dedupe_hash FROM market.event WHERE timestamp < :cutoff
                        ORDER BY timestamp, dedupe_hash LIMIT :batch_size FOR UPDATE SKIP LOCKED
                    ), removed AS (
                        DELETE FROM market.event AS quote USING expired
                        WHERE quote.dedupe_hash = expired.dedupe_hash RETURNING 1
                    ) SELECT count(*) FROM removed
                """),
                {"cutoff": limit, "batch_size": batch_size},
            )
        completed += 1
        deleted += int(count or 0)
        if not count:
            break
    return {
        "table": "market.event",
        "cutoff_utc": limit.isoformat(),
        "oldest_before_utc": oldest.isoformat() if oldest else None,
        "eligible_before": bool(oldest and oldest < limit),
        "dry_run": not apply,
        "deleted_rows": deleted,
        "batches_committed": completed,
        "rows_per_batch_limit": batch_size,
    }
