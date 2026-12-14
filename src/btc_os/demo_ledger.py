"""A durable command journal for a separately provisioned PostgreSQL DEMO database."""

from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    MetaData,
    String,
    Table,
    create_engine,
    func,
    select,
    text,
)
from sqlalchemy.engine import Connection, make_url

from btc_os.domain import now

metadata = MetaData(schema="okx_demo")
identity = Table(
    "identity",
    metadata,
    Column("name", String, primary_key=True),
    Column("value", String, nullable=False),
)
commands = Table(
    "commands",
    metadata,
    Column("client_id", String(32), primary_key=True),
    Column("intent", JSON, nullable=False),
    Column("state", String(24), nullable=False),
    Column("observation", JSON, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)
audit = Table(
    "audit",
    metadata,
    Column("client_id", String(32), primary_key=True),
    Column("sequence", DateTime(timezone=True), primary_key=True),
    Column("state", String(24), nullable=False),
    Column("observation", JSON, nullable=False),
)


class DemoLedger:
    def __init__(self, demo_url: str, paper_url: str):
        candidate, paper = make_url(demo_url), make_url(paper_url)
        if (
            candidate.drivername != "postgresql+psycopg"
            or candidate.host not in {"127.0.0.1", "localhost"}
            or candidate.query
            or not candidate.database
            or not candidate.database.startswith("btc_demo_")
            or candidate.database == paper.database
            or not candidate.username
            or candidate.username == paper.username
        ):
            raise ValueError("DEMO requires a distinct local btc_demo_ database and role")
        self.guard: Connection | None = None
        self.database = candidate.database
        self.engine = create_engine(
            candidate,
            connect_args={"connect_timeout": 3, "options": "-c statement_timeout=5000"},
            pool_size=2,
            max_overflow=0,
        )

    @contextmanager
    def locked(self, *, bootstrap: bool = False) -> Iterator[None]:
        with self.engine.connect() as conn:
            database, forbidden = conn.execute(
                text("""
                SELECT current_database(), EXISTS (
                  SELECT FROM pg_namespace WHERE nspname IN ('market','system','paper','live','intel')
                )
            """)
            ).one()
            if database != self.database or forbidden:
                raise ValueError("Existing PAPER or trading schema detected in the DEMO database")
            if not conn.scalar(text("SELECT pg_try_advisory_lock(82461331)")):
                raise RuntimeError("Another DEMO command is running")
            conn.commit()
            try:
                if bootstrap:
                    with conn.begin():
                        conn.execute(text("CREATE SCHEMA IF NOT EXISTS okx_demo"))
                        metadata.create_all(conn)
                self.guard = conn
                yield
            finally:
                self.guard = None
                conn.execute(text("SELECT pg_advisory_unlock(82461331)"))
                conn.commit()

    def assert_lock(self) -> None:
        conn = self.guard
        if conn is None or not conn.scalar(
            text(
                "SELECT EXISTS (SELECT FROM pg_locks WHERE pid=pg_backend_pid() AND locktype='advisory' AND classid=0 AND objid=82461331 AND objsubid=1 AND granted)"
            )
        ):
            raise RuntimeError("DEMO lock lost")
        conn.commit()

    def bind(self, fingerprint: str, instrument: str) -> None:
        with self.engine.begin() as conn:
            existing = dict(
                conn.execute(
                    select(identity.c.name, identity.c.value).where(
                        identity.c.name.in_(("account", "instrument"))
                    )
                )
                .tuples()
                .all()
            )
            expected = {"account": fingerprint, "instrument": instrument}
            if not existing:
                conn.execute(
                    identity.insert(),
                    [{"name": key, "value": value} for key, value in expected.items()],
                )
            elif existing != expected:
                raise RuntimeError("DEMO ledger belongs to another account or instrument")

    def record(self, client_id: str) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = (
                conn.execute(select(commands).where(commands.c.client_id == client_id))
                .mappings()
                .one_or_none()
            )
            return dict(row) if row else None

    def for_sync(self) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(commands)
                .where(
                    commands.c.state.in_(
                        ("unknown", "live", "partially_filled", "cancel_requested")
                    )
                )
                .order_by(commands.c.updated_at, commands.c.client_id)
            ).mappings()
            return [dict(row) for row in rows]

    def orders(self) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(commands).order_by(commands.c.updated_at, commands.c.client_id)
            ).mappings()
            return [dict(row) for row in rows]

    def risk_marks(self, equity: Decimal) -> tuple[Decimal, Decimal, Decimal]:
        stamp = now()
        week = stamp.isocalendar()
        with self.engine.begin() as conn:
            old = dict(conn.execute(select(identity.c.name, identity.c.value)).tuples().all())
            marks = {
                "peak": max(equity, Decimal(old.get("peak", str(equity)))),
                "day:" + stamp.date().isoformat(): equity,
                f"week:{week.year}-{week.week}": equity,
            }
            saved = {}
            for name, value in marks.items():
                if name in old and name != "peak":
                    saved[name] = Decimal(old[name])
                else:
                    if name in old:
                        conn.execute(
                            identity.update()
                            .where(identity.c.name == name)
                            .values(value=str(value))
                        )
                    else:
                        conn.execute(identity.insert().values(name=name, value=str(value)))
                    saved[name] = value
            peak, day, weekly = saved.values()
            return peak, day, weekly

    def reserve(self, client_id: str, intent: dict[str, Any]) -> None:
        stamp = now()
        with self.engine.begin() as conn:
            conn.execute(
                commands.insert().values(
                    client_id=client_id,
                    intent=intent,
                    state="unknown",
                    observation={},
                    updated_at=stamp,
                )
            )
            conn.execute(
                audit.insert().values(
                    client_id=client_id, sequence=stamp, state="reserved", observation={}
                )
            )

    def observe(self, client_id: str, state: str, values: dict[str, Any]) -> None:
        data = self.record(client_id)
        if not data:
            raise RuntimeError("Unrecorded DEMO command")
        if data["state"] == state and data["observation"] == values:
            return
        with self.engine.begin() as conn:
            stamp = conn.scalar(
                select(
                    func.greatest(
                        func.clock_timestamp(),
                        commands.c.updated_at + text("interval '1 microsecond'"),
                    ).label("time")
                ).where(commands.c.client_id == client_id)
            )
            conn.execute(
                commands.update()
                .where(commands.c.client_id == client_id)
                .values(state=state, observation=values, updated_at=stamp)
            )
            conn.execute(
                audit.insert().values(
                    client_id=client_id, sequence=stamp, state=state, observation=values
                )
            )

    def close(self) -> None:
        self.engine.dispose()
