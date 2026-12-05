from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Column, DateTime, Index, MetaData, String, Table, create_engine, select, text
from sqlalchemy.dialects.postgresql import JSONB, insert

from btc_os.domain import Quote
from btc_os.intel.models import Document, Event, SourceHealth
from btc_os.storage import events as market_events

metadata = MetaData(schema="intel")
tables = {
    name: Table(
        name,
        metadata,
        Column("id", String(160), primary_key=True),
        Column("timestamp", DateTime(timezone=True), nullable=False),
        Column("payload", JSONB, nullable=False),
    )
    for name in ("raw_documents", "structured_events", "score_events", "source_health")
}
for table in tables.values():
    Index(f"ix_{table.name}_timestamp", table.c.timestamp)
raw = tables["raw_documents"]
Index("ix_raw_documents_event_key", raw.c.payload["event_key"].astext, raw.c.timestamp)


class IntelStore:
    def __init__(self, url: str):
        self.engine = create_engine(
            url,
            pool_pre_ping=True,
            pool_size=2,
            max_overflow=0,
            pool_timeout=2,
            connect_args={"connect_timeout": 3, "options": "-c statement_timeout=2500"},
        )

    def save(
        self,
        name: str,
        key: str,
        stamp: datetime,
        payload: dict[str, Any],
        *,
        replace: bool = False,
    ) -> bool:
        table = tables[name]
        stmt = insert(table).values(id=key, timestamp=stamp, payload=payload)
        if replace:
            stmt = stmt.on_conflict_do_update(
                index_elements=[table.c.id], set_={"timestamp": stamp, "payload": payload}
            )
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=[table.c.id])
        with self.engine.begin() as conn:
            return conn.scalar(stmt.returning(table.c.id)) is not None

    def add_documents(self, documents: list[Document]) -> None:
        if not documents:
            return
        table = tables["raw_documents"]
        event_keys = sorted({item.event_key for item in documents})
        key_column = table.c.payload["event_key"].astext
        with self.engine.begin() as conn:
            conn.execute(text("SELECT pg_advisory_xact_lock(82461329)"))
            payloads = conn.scalars(
                select(table.c.payload)
                .where(key_column.in_(event_keys))
                .distinct(key_column)
                .order_by(key_column, table.c.timestamp.desc(), table.c.id)
            )
            previous = {item["event_key"]: Document.model_validate(item) for item in payloads}
            for document in documents:
                earlier = previous.get(document.event_key)
                if earlier and earlier.id != document.id:
                    original = earlier.published_at
                    if original and document.published_at:
                        original = min(original, document.published_at)
                    document = document.model_copy(
                        update={
                            "published_at": original,
                            "revision": earlier.revision + 1,
                            "novelty": "revision_or_repost",
                        }
                    )
                insert_record = (
                    insert(table)
                    .values(
                        id=document.id,
                        timestamp=document.first_seen_at,
                        payload=document.model_dump(mode="json"),
                    )
                    .on_conflict_do_nothing()
                    .returning(table.c.id)
                )
                if conn.scalar(insert_record):
                    previous[document.event_key] = document

    def pending(self, after: datetime, limit: int) -> list[Document]:
        raw, structured = tables["raw_documents"], tables["structured_events"]
        stmt = (
            select(raw.c.payload)
            .select_from(raw.outerjoin(structured, structured.c.id == raw.c.id))
            .where(raw.c.timestamp >= after, structured.c.id.is_(None))
            .order_by(raw.c.timestamp, raw.c.id)
            .limit(limit)
        )
        with self.engine.connect() as conn:
            return [Document.model_validate(item) for item in conn.scalars(stmt)]

    def recent(self, name: str, limit: int) -> list[dict[str, Any]]:
        table = tables[name]
        stmt = select(table.c.payload).order_by(table.c.timestamp.desc(), table.c.id).limit(limit)
        with self.engine.connect() as conn:
            return list(conn.scalars(stmt))

    def event(self, event: Event) -> None:
        self.save("structured_events", event.id, event.processed_at, event.model_dump(mode="json"))

    def health(self, health: SourceHealth) -> None:
        self.save(
            "source_health",
            health.source,
            health.updated_at,
            health.model_dump(mode="json"),
            replace=True,
        )

    def reference(self, quote: Quote, cutoff: datetime, asof: datetime) -> Quote | None:
        if cutoff > quote.timestamp:
            return None
        e = market_events
        stmt = (
            select(e.c.payload)
            .where(
                e.c.timestamp.between(cutoff - timedelta(minutes=5), cutoff),
                e.c.ingest_time <= asof,
                e.c.source == quote.source,
                e.c.payload["inst_id"].astext == quote.inst_id,
            )
            .order_by(e.c.timestamp.desc(), e.c.ingest_time, e.c.dedupe_hash)
            .limit(1)
        )
        with self.engine.connect() as conn:
            payload = conn.scalar(stmt)
        return Quote.model_validate(payload) if payload else None

    def minute_closes(
        self, quote: Quote, end: datetime, asof: datetime, *, minutes: int = 60
    ) -> list[tuple[datetime, float]]:
        from sqlalchemy import func

        e = market_events
        bucket = func.date_trunc("minute", e.c.timestamp)
        stmt = (
            select(bucket, e.c.payload)
            .where(
                e.c.timestamp >= end - timedelta(minutes=minutes),
                e.c.timestamp < end,
                e.c.ingest_time <= asof,
                e.c.source == quote.source,
                e.c.payload["inst_id"].astext == quote.inst_id,
            )
            .distinct(bucket)
            .order_by(bucket, e.c.timestamp.desc(), e.c.ingest_time, e.c.dedupe_hash)
        )
        with self.engine.connect() as conn:
            return [
                (row[0], float(Quote.model_validate(row[1]).last)) for row in conn.execute(stmt)
            ]

    def reserve_social_call(self, stamp: datetime, limit: int) -> bool:
        key = f"x-call-budget:{stamp:%Y-%m}"
        table = tables["source_health"]
        with self.engine.begin() as conn:
            conn.execute(text("SELECT pg_advisory_xact_lock(82461328)"))
            previous = conn.scalar(select(table.c.payload).where(table.c.id == key))
            count = previous["requests"] if previous else 0
            if count >= limit:
                return False
            stmt = insert(table).values(id=key, timestamp=stamp, payload={"requests": count + 1})
            conn.execute(
                stmt.on_conflict_do_update(
                    index_elements=[table.c.id],
                    set_={"timestamp": stamp, "payload": stmt.excluded.payload},
                )
            )
            return True

    def close(self) -> None:
        self.engine.dispose()
