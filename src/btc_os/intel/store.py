from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Column, DateTime, Index, MetaData, String, Table, create_engine, select, text
from sqlalchemy.dialects.postgresql import JSONB, insert

from btc_os.domain import Quote
from btc_os.intel.models import Document, Event, NewsStory, SourceHealth, news_event_key
from btc_os.intel.profile import Minute
from btc_os.intel.sources import coverage_match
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
                        payload=document.model_dump(
                            mode="json",
                            exclude={
                                name
                                for name in ("primary_reference", "ambiguous_reference")
                                if not getattr(document, name)
                            },
                        ),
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

    def recent_news_events(self, asof: datetime, limit: int) -> list[Event]:
        raw, structured = tables["raw_documents"], tables["structured_events"]
        recent = (
            select(structured.c.id, structured.c.timestamp, structured.c.payload)
            .where(structured.c.timestamp <= asof)
            .order_by(structured.c.timestamp.desc(), structured.c.id)
            .limit(limit)
            .subquery()
        )
        # Structured records omit source links. Read them from the original RSS record.
        stmt = (
            select(
                recent.c.payload,
                raw.c.payload["primary_reference"].astext,
                raw.c.payload["ambiguous_reference"].astext,
            )
            .select_from(
                recent.outerjoin(raw, (raw.c.id == recent.c.id) & (raw.c.timestamp <= asof))
            )
            .order_by(recent.c.timestamp.desc(), recent.c.id)
        )
        events = []
        with self.engine.connect() as conn:
            for payload, primary_reference, ambiguous_reference in conn.execute(stmt):
                event = Event.model_validate(payload)
                if primary_reference is not None:
                    event.document.primary_reference = primary_reference
                if ambiguous_reference is not None:
                    event.document.ambiguous_reference = ambiguous_reference == "true"
                events.append(event)
        return events

    def news_timeline(
        self, asof: datetime, limit: int
    ) -> tuple[list[dict[str, Any]], list[NewsStory]]:
        table = tables["raw_documents"]
        event_key = table.c.payload["event_key"].astext
        with self.engine.connect() as conn:
            rows = list(
                conn.scalars(
                    select(table.c.payload)
                    .where(table.c.timestamp <= asof)
                    .order_by(table.c.timestamp.desc(), table.c.id)
                    .limit(limit)
                )
            )
            documents = [Document.model_validate(row) for row in rows]
            keys = {doc.event_key for doc in documents if doc.verified_source}
            keys.update(
                news_event_key(doc.primary_reference)
                for doc in documents
                if doc.primary_reference is not None
            )
            primary_by_key: dict[str, Document] = {}
            recent_primary = []
            if any(not doc.verified_source and not doc.primary_reference for doc in documents):
                recent_primary = [
                    Document.model_validate(row)
                    for row in conn.scalars(
                        select(table.c.payload)
                        .where(
                            table.c.timestamp.between(asof - timedelta(days=1), asof),
                            table.c.payload["verified_source"].astext == "true",
                        )
                        .order_by(table.c.timestamp.desc(), table.c.id)
                        .limit(60)
                    )
                ]
            if keys:
                for row in conn.scalars(
                    select(table.c.payload)
                    .where(
                        event_key.in_(keys),
                        table.c.payload["verified_source"].astext == "true",
                        table.c.timestamp <= asof,
                    )
                    .distinct(event_key)
                    .order_by(event_key, table.c.timestamp, table.c.id)
                ):
                    original = Document.model_validate(row)
                    primary_by_key[original.event_key] = original

        stories: dict[str, NewsStory] = {}
        for doc in documents:
            key = doc.event_key
            primary = primary_by_key.get(key) if doc.verified_source else None
            association = "primary" if doc.verified_source else "unlinked coverage"
            if doc.primary_reference:
                reference = primary_by_key.get(news_event_key(doc.primary_reference))
                if reference and (
                    reference.published_at is None
                    or doc.published_at is None
                    or reference.published_at <= doc.published_at
                ):
                    key, primary = reference.event_key, reference
                    association = "explicit primary link"
            elif not doc.verified_source:
                match = coverage_match(doc, recent_primary)
                if match is not None:
                    key, primary = match.event_key, primary_by_key.get(match.event_key, match)
                    association = "matching coverage"
            if key not in stories:
                stories[key] = NewsStory(
                    key=key, primary=primary, documents=[], coverage_sources=[]
                )
            story = stories[key]
            story.documents.append(doc)
            story.associations[doc.id] = association
            if primary and not doc.verified_source and doc.source not in story.coverage_sources:
                story.coverage_sources.append(doc.source)
        return rows, list(stories.values())

    def event(self, event: Event) -> None:
        self.save(
            "structured_events",
            event.id,
            event.processed_at,
            event.model_dump(
                mode="json", exclude={"document": {"primary_reference", "ambiguous_reference"}}
            ),
        )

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

    def profile_samples(
        self, quote: Quote, starts: Sequence[datetime], minutes: int, asof: datetime
    ) -> list[Minute]:
        if not starts:
            return []
        # The existing market timestamp index serves one bounded seek per minute.
        # Only the last known quote in each minute crosses the database boundary.
        statement = text("""
            SELECT sample_end, (q.payload ->> 'last')::double precision AS price,
                20000 * ((q.payload ->> 'ask')::double precision - (q.payload ->> 'bid')::double precision)
                    / NULLIF((q.payload ->> 'ask')::double precision + (q.payload ->> 'bid')::double precision, 0) AS spread,
                (q.payload ->> 'bid_size')::double precision AS bid_size,
                (q.payload ->> 'ask_size')::double precision AS ask_size
            FROM unnest(CAST(:starts AS timestamptz[])) AS period(start_at)
            CROSS JOIN LATERAL generate_series(
                start_at + interval '1 minute', start_at + :minutes * interval '1 minute',
                interval '1 minute'
            ) AS sample(sample_end)
            CROSS JOIN LATERAL (
                SELECT payload FROM market.event
                WHERE timestamp >= sample_end - interval '1 minute' AND timestamp < sample_end
                    AND ingest_time <= LEAST(sample_end, :asof)
                    AND source = :source AND payload ->> 'inst_id' = :instrument
                ORDER BY timestamp DESC, ingest_time, dedupe_hash LIMIT 1
            ) AS q
            WHERE sample_end <= :asof
            ORDER BY sample_end
        """)
        with self.engine.connect() as conn:
            rows = conn.execute(
                statement,
                {
                    "starts": list(starts),
                    "minutes": minutes,
                    "asof": asof,
                    "source": quote.source,
                    "instrument": quote.inst_id,
                },
            )
            return [Minute(*row) for row in rows if None not in row]

    def score_history(
        self, instrument: str, since: datetime, limit: int = 65
    ) -> list[dict[str, Any]]:
        table = tables["score_events"]
        stmt = (
            select(table.c.payload)
            .where(
                table.c.timestamp >= since,
                table.c.payload["shadow"]["instrument"].astext == instrument,
            )
            .order_by(table.c.timestamp.desc(), table.c.id)
            .limit(limit)
        )
        with self.engine.connect() as conn:
            return list(reversed(list(conn.scalars(stmt))))

    def pending_outcomes(
        self, instrument: str, asof: datetime, horizon: timedelta
    ) -> list[dict[str, Any]]:
        scores = tables["score_events"]
        outcomes = scores.alias("outcome")
        event = scores.c.payload["shadow"]["event"]
        key = event["event_key"].astext
        stmt = (
            select(scores.c.payload)
            .select_from(scores.outerjoin(outcomes, outcomes.c.id == "priced-in:" + key))
            .where(
                scores.c.timestamp.between(asof - timedelta(days=7), asof - horizon),
                scores.c.payload["shadow"]["instrument"].astext == instrument,
                scores.c.payload["decision_quote"].astext.is_not(None),
                event["priced_in_score"].astext.is_not(None),
                key.is_not(None),
                outcomes.c.id.is_(None),
            )
            .distinct(key)
            .order_by(key, scores.c.timestamp, scores.c.id)
            .limit(30)
        )
        with self.engine.connect() as conn:
            return list(conn.scalars(stmt))

    def calibration_outcomes(self, instrument: str) -> list[dict[str, Any]]:
        table = tables["score_events"]
        stmt = (
            select(table.c.payload)
            .where(
                table.c.id.like("priced-in:%"),
                table.c.payload["instrument"].astext == instrument,
            )
            .order_by(table.c.timestamp.desc(), table.c.id)
            .limit(1000)
        )
        with self.engine.connect() as conn:
            return list(conn.scalars(stmt))

    def save_news_predictions(self, stamp: datetime, predictions: list[dict[str, Any]]) -> None:
        scores = tables["score_events"]
        rows = [
            {
                "id": "news-prediction:" + row["instrument"] + ":" + row["event_id"],
                "timestamp": stamp,
                "payload": row,
            }
            for row in predictions
        ]
        with self.engine.begin() as conn:
            conn.execute(insert(scores).values(rows).on_conflict_do_nothing())

    def pending_news_predictions(
        self, instrument: str, asof: datetime, horizon: timedelta
    ) -> list[tuple[str, dict[str, Any]]]:
        from sqlalchemy import func

        scores = tables["score_events"]
        outcomes = scores.alias("news_outcome")
        key = func.substring(scores.c.id, len("news-prediction:") + 1)
        stmt = (
            select(key, scores.c.payload)
            .select_from(scores.outerjoin(outcomes, outcomes.c.id == "news-outcome:" + key))
            .where(
                scores.c.id.like("news-prediction:%"),
                scores.c.timestamp.between(asof - timedelta(days=7), asof - horizon),
                scores.c.payload["instrument"].astext == instrument,
                outcomes.c.id.is_(None),
            )
            .order_by(scores.c.timestamp.desc(), scores.c.id)
            .limit(30)
        )
        with self.engine.connect() as conn:
            return [(str(row[0]), row[1]) for row in conn.execute(stmt)]

    def news_prediction_results(self, instrument: str) -> list[float]:
        scores = tables["score_events"]
        stmt = (
            select(scores.c.payload["residual_bps"].astext)
            .where(
                scores.c.id.like("news-outcome:%"),
                scores.c.payload["instrument"].astext == instrument,
            )
            .order_by(scores.c.timestamp.desc(), scores.c.id)
            .limit(1000)
        )
        with self.engine.connect() as conn:
            return [float(value) for value in conn.scalars(stmt)]

    def database_size(self) -> int | None:
        with self.engine.connect() as conn:
            size = conn.scalar(text("SELECT pg_database_size(current_database())"))
            return int(size) if size is not None else None

    def episode_context(self, instrument: str, entries: Sequence[datetime]) -> dict[str, Any]:
        if not entries:
            return {}
        statement = text("""
            SELECT entry_at, score.payload
            FROM unnest(CAST(:entries AS timestamptz[])) AS entry(entry_at)
            CROSS JOIN LATERAL (
                SELECT payload FROM intel.score_events
                WHERE timestamp BETWEEN entry_at - interval '90 seconds' AND entry_at
                    AND payload -> 'shadow' ->> 'instrument' = :instrument
                ORDER BY timestamp DESC, id LIMIT 1
            ) AS score
        """)
        with self.engine.connect() as conn:
            return {
                when.astimezone(UTC).isoformat(): payload
                for when, payload in conn.execute(
                    statement, {"entries": list(entries)[-60:], "instrument": instrument}
                )
            }

    def historical_trade_volume(
        self, instrument: str, starts: Sequence[datetime], asof: datetime
    ) -> list[float]:
        if not starts:
            return []
        stmt = text("""
            SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY trades)
            FROM unnest(CAST(:starts AS timestamptz[])) AS period(start_at)
            CROSS JOIN LATERAL (
                SELECT DISTINCT ON (date_trunc('minute', s.timestamp))
                    (expert -> 'values' ->> 'trade_contracts')::double precision AS trades
                FROM intel.score_events s
                CROSS JOIN LATERAL jsonb_array_elements(s.payload -> 'experts') AS item(expert)
                WHERE s.timestamp >= start_at AND s.timestamp < start_at + interval '1 hour'
                    AND s.timestamp <= :asof AND s.payload -> 'shadow' ->> 'instrument' = :instrument
                    AND expert ->> 'expert' = 'microstructure'
                    AND expert ->> 'availability' = 'real_time'
                    AND (expert -> 'values' ->> 'trade_contracts') IS NOT NULL
                ORDER BY date_trunc('minute', s.timestamp), s.timestamp, s.id
            ) AS sample
            GROUP BY start_at HAVING count(*) >= 20
        """)
        with self.engine.connect() as conn:
            return [
                float(value)
                for value in conn.scalars(
                    stmt, {"starts": list(starts), "asof": asof, "instrument": instrument}
                )
                if value is not None
            ]

    def close(self) -> None:
        self.engine.dispose()
