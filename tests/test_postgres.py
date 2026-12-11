import os

import pytest
from conftest import quote
from sqlalchemy import text

from btc_os.config import Settings
from btc_os.domain import TargetRequest
from btc_os.engine import TradingEngine
from btc_os.feed import fixture_instrument
from btc_os.storage import PostgresStore


@pytest.mark.skipif(
    not os.environ.get("BTC_TEST_DATABASE_URL"),
    reason="Requires an isolated PostgreSQL test database",
)
async def test_real_transaction_ledger_restart_and_separation():
    url = os.environ["BTC_TEST_DATABASE_URL"]
    store = PostgresStore(url)
    e = TradingEngine(Settings(database_url=url, _env_file=None), store)
    e.start()
    assert e.reconciled
    e.set_instrument(fixture_instrument())
    await e.tick(quote())
    await e.controls(kill=False)
    await e.target(TargetRequest(client_id="integrationA", target="0.25"))
    with store.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM paper.fills")).scalar() == 1
        assert conn.execute(text("SELECT count(*) FROM live.fills")).scalar() == 0
        assert conn.execute(text("SELECT count(*) FROM market.event")).scalar() == 1
        assert (
            conn.execute(text("SELECT environment_id FROM paper.fills LIMIT 1")).scalar()
            == "INTERNAL_PAPER"
        )
    recovered = TradingEngine(e.settings, store)
    recovered.start()
    assert recovered.ledger.account.quantity == e.ledger.account.quantity
    assert recovered.ledger.account.kill_switch
    store.close()


@pytest.mark.skipif(
    not os.environ.get("BTC_TEST_DATABASE_URL"), reason="Requires isolated PostgreSQL"
)
def test_resumable_bootstrap_and_minimum_runtime_privileges(tmp_path, capsys):
    from subprocess import CompletedProcess
    from unittest.mock import patch

    import psycopg
    from dotenv import dotenv_values
    from sqlalchemy.engine import make_url

    from btc_os.cli import database_setup

    url = make_url(os.environ["BTC_TEST_DATABASE_URL"])
    params = dict(
        config_path=tmp_path / ".env",
        host=url.host,
        port=url.port or 5432,
        admin=url.username,
        database="btc_bootstrap_ci",
        password=url.password or "",
        data_root=str(tmp_path / "dati-à"),
        backup_root=str(tmp_path / "backup"),
        feed_mode="fixture",
    )
    with patch("btc_os.cli.subprocess.run", return_value=CompletedProcess([], 1)):
        with pytest.raises(RuntimeError, match="Migration failed"):
            database_setup(**params)
    assert (tmp_path / ".runtime" / "db-bootstrap.pending.json").exists()
    database_setup(**params)
    assert not (tmp_path / ".runtime" / "db-bootstrap.pending.json").exists()
    values = dotenv_values(tmp_path / ".env")
    assert values["BTC_DATA_ROOT"] == str(tmp_path / "dati-à")
    app_url = values["BTC_DATABASE_URL"]
    with psycopg.connect(
        app_url.replace("postgresql+psycopg", "postgresql"), autocommit=True
    ) as conn:
        assert conn.execute("select current_user").fetchone()[0] == "btc_app"
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SELECT * FROM live.fills")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM paper.fills")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("CREATE TABLE paper.forbidden (id int)")

    # The generated runtime credentials must also support the real backup path.
    import json
    from io import StringIO

    from btc_os.cli import backup, restore_drill

    with patch.dict(
        os.environ, {"BTC_DATABASE_URL": app_url, "BTC_BACKUP_ROOT": str(tmp_path / "backup")}
    ):
        app_store = PostgresStore(app_url)
        runtime = TradingEngine(Settings(database_url=app_url, _env_file=None), app_store)
        runtime.start()
        assert runtime.reconciled
        backup("pg_dump")
        backup("pg_restore", restore=True)
        admin_input = json.dumps({"admin": url.username, "password": url.password or ""}) + "\n"
        with patch(
            "sys.stdin",
            StringIO(admin_input),
        ):
            restore_drill("pg_restore")
        archive = next((tmp_path / "backup").glob("paper-*.dump"))
        backup("pg_restore", restore=True, archive=archive)
        capsys.readouterr()
        with patch("sys.stdin", StringIO(admin_input)):
            restore_drill("pg_restore", archive, prepare_r2=True)
        restored = json.loads(capsys.readouterr().out)
        assert restored["r2_runtime_prepared"] is True
        assert restored["operational_database_changed"] is False
        current = make_url(app_url)
        assert restored["test_database"] != current.database
        recovery_url = current.set(database=restored["test_database"]).render_as_string(
            hide_password=False
        )
        recovery_store = PostgresStore(recovery_url)
        try:
            recovered = TradingEngine(
                Settings(database_url=recovery_url, _env_file=None), recovery_store
            )
            recovered.start()
            assert recovered.reconciled and recovered.ledger.account.kill_switch
            with recovery_store.engine.connect() as conn:
                assert (
                    conn.execute(text("SELECT version_num FROM public.alembic_version")).scalar()
                    == "0002"
                )
                assert conn.execute(
                    text("SELECT has_table_privilege('intel.source_health', 'UPDATE')")
                ).scalar()
                assert not conn.execute(
                    text("SELECT has_table_privilege('paper.fills', 'DELETE')")
                ).scalar()
        finally:
            recovery_store.close()
        app_store.close()


@pytest.mark.skipif(
    not os.environ.get("BTC_TEST_DATABASE_URL"), reason="Isolated PostgreSQL required"
)
def test_market_profile_sql_is_point_in_time():
    from datetime import UTC, datetime, timedelta

    from conftest import quote

    from btc_os.intel.store import IntelStore

    url = os.environ["BTC_TEST_DATABASE_URL"]
    writer, reader = PostgresStore(url), IntelStore(url)
    start = datetime(2026, 11, 6, 17, 0, tzinfo=UTC)
    end = start + timedelta(minutes=1)
    instrument = "PROFILE-SQL-CI"
    context = quote("65000", stamp=start).model_copy(update={"inst_id": instrument})
    try:
        for price, seconds, delay, name in (
            ("66000", 30, 0, instrument),
            ("67000", 40, 30, instrument),
            ("68000", 60, 0, instrument),
            ("69000", 59, 0, "OTHER-SQL-CI"),
        ):
            observed = start + timedelta(seconds=seconds)
            tick = quote(price, stamp=observed).model_copy(
                update={"inst_id": name, "ingest_time": observed + timedelta(seconds=delay)}
            )
            writer.event(tick)
        result = reader.profile_samples(context, [start], 1, end + timedelta(hours=1))
        assert len(result) == 1
        assert result[0].timestamp == end
        assert result[0].price == 66000
        assert result[0].ask_contracts == 1000
    finally:
        writer.close()
        reader.close()


@pytest.mark.skipif(
    not os.environ.get("BTC_TEST_DATABASE_URL"), reason="Isolated PostgreSQL required"
)
def test_linked_news_replay_uses_the_original_and_point_in_time_prices():
    from datetime import UTC, datetime, timedelta

    from btc_os.intel.models import Document, Event, Extraction, news_event_key
    from btc_os.intel.store import IntelStore
    from btc_os.intel.timing import assess

    url = os.environ["BTC_TEST_DATABASE_URL"]
    writer, reader = PostgresStore(url), IntelStore(url)
    published = datetime(2026, 1, 5, 10, 0, tzinfo=UTC)
    asof = published + timedelta(minutes=110)
    original_url = "https://openai.com/index/replay-synthetic"

    def press(source, slug, first_seen, publication):
        host = "www.coindesk.com" if source == "coindesk" else "decrypt.co"
        article_url = f"https://{host}/{slug}"
        return Document(
            id=f"linked-replay-{slug}",
            event_key=news_event_key(article_url),
            source=source,
            url=article_url,
            title=slug,
            excerpt="A Bitcoin service suspended deposits",
            published_at=published + timedelta(minutes=publication),
            first_seen_at=published + timedelta(minutes=first_seen),
            verified_source=False,
            primary_reference=original_url,
        )

    original = Document(
        id="linked-replay-original",
        event_key=news_event_key(original_url),
        source="openai",
        url=original_url,
        title="Synthetic original",
        excerpt="A Bitcoin service suspended deposits",
        published_at=published,
        first_seen_at=published + timedelta(minutes=95),
        verified_source=True,
    )
    early_coverage = press("coindesk", "first-report", 92, 85)
    coverage = [
        press("decrypt", "second-outlet", 101, 100),
        press("coindesk", "invalid-chronology", 102, -1),
        press("coindesk", "later-coverage", 105, 104),
        press("coindesk", "future-coverage", 111, 110),
    ]
    instrument = "EVENT-REPLAY-SQL-CI"

    def tick(price, at, delay=timedelta()):
        return quote(price, stamp=at).model_copy(
            update={"inst_id": instrument, "ingest_time": at + delay}
        )

    try:
        reader.add_documents([early_coverage, original, *coverage])
        _, before_stories = reader.news_timeline(published + timedelta(minutes=94), 3)
        first = next(
            story for story in before_stories if story.documents[0].id == early_coverage.id
        )
        assert first.primary is None

        recent, stories = reader.news_timeline(asof, 3)
        assert original.id not in {row["id"] for row in recent}
        story = next(story for story in stories if story.primary is not None)
        assert story.primary == original
        assert story.coverage_sources == ["coindesk", "decrypt"]
        assert {doc.id for doc in story.documents} == {coverage[0].id, coverage[2].id}
        unlinked = next(story for story in stories if story.primary is None)
        assert unlinked.documents == [coverage[1]]

        for at in (
            published,
            published - timedelta(minutes=30),
            asof - timedelta(hours=1),
            asof - timedelta(hours=24),
        ):
            writer.event(tick("65000", at))
        writer.event(tick("64600", published, timedelta(minutes=111)))
        current = tick("64600", asof)
        scored_event = Event(
            id=original.id,
            document=story.primary,
            processed_at=asof - timedelta(minutes=10),
            expires_at=published + timedelta(hours=24),
            model_version="synthetic",
            status="valid",
            extraction=Extraction(
                event_type="security",
                asset_scope="BTC",
                directional_implication="bearish",
                relevance=0.9,
                extraction_reliability=0.9,
                quoted_claim=original.excerpt,
                uncertainty_reason="Synthetic test",
            ),
        )
        press_event = scored_event.model_copy(
            update={"id": coverage[2].id, "document": coverage[2], "processed_at": asof}
        )
        early_event = press_event.model_copy(
            update={
                "id": early_coverage.id,
                "document": early_coverage,
                "processed_at": published + timedelta(minutes=93),
            }
        )
        for item in (early_event, scored_event, press_event):
            reader.event(item)
        chart_only = assess(-0.25, asof, current, [press_event], reader.reference)
        shadow = assess(
            -0.25, asof, current, [scored_event, press_event], reader.reference, lambda *_: [3] * 25
        )
        assert chart_only["event"] is None
        assert chart_only["suggested_target"] < 0
        assert shadow["event"]["id"] == original.id
        assert shadow["event"]["published_at"] == published.isoformat()
        assert shadow["event"]["news_age_seconds"] == 110 * 60
        assert shadow["event"]["post_publication_bps"] == pytest.approx((64600 / 65000 - 1) * 10000)
        assert shadow["suggested_target"] == 0
        assert shadow["priced_in_probability"] is None

        from unittest.mock import AsyncMock

        from btc_os.intel.service import Intelligence

        horizon = timedelta(minutes=30)
        reader.save(
            "score_events",
            "event-replay-decision",
            asof,
            {
                "asof_utc": asof.isoformat(),
                "shadow": shadow,
                "decision_quote": current.model_dump(mode="json"),
                "friction_bps": 14,
            },
        )
        assert not reader.pending_outcomes(
            instrument, asof + horizon - timedelta(seconds=1), horizon
        )
        end = asof + horizon
        writer.event(tick("64600", end))
        writer.event(tick("63000", end, timedelta(seconds=1)))
        intel = Intelligence(
            Settings(database_url=url, _env_file=None), lambda: (None, 0, 0, 0), AsyncMock()
        )
        try:
            just_press = reader.recent_news_events(published + timedelta(minutes=94), 1)
            assert [item.id for item in just_press] == [early_event.id]
            assert just_press[0].document.primary_reference == original_url
            signals, _ = intel.news_signals(just_press, published + timedelta(minutes=94), None)
            assert signals[1].score == pytest.approx(-0.45)

            full_story = reader.recent_news_events(asof, 3)
            assert {item.id for item in full_story} == {early_event.id, original.id, press_event.id}
            signals, _ = intel.news_signals(full_story, asof, None)
            assert signals[1].supporting_event_ids == [original.id]
            assert signals[1].score == pytest.approx(-0.9)

            assert intel.evaluate_outcomes(tick("64600", end), end)["n"] == 1
            assert intel.evaluate_outcomes(tick("64600", end), end)["n"] == 1
            (outcome,) = reader.calibration_outcomes(instrument)
            assert outcome["priced_in"] is True
            assert outcome["outcome_known_at"] == end.isoformat()
        finally:
            intel.close()
    finally:
        reader.close()
        writer.close()


@pytest.mark.skipif(
    not os.environ.get("BTC_TEST_DATABASE_URL"), reason="Isolated PostgreSQL required"
)
def test_intelligence_stores_10k_documents_with_bounded_queue_reads():
    from datetime import UTC, datetime, timedelta

    from btc_os.intel.models import Document
    from btc_os.intel.store import IntelStore

    store = IntelStore(os.environ["BTC_TEST_DATABASE_URL"])
    stamp = datetime(2020, 1, 1, tzinfo=UTC)
    rows = [
        Document(
            id=f"bulk-ci-{index:05}",
            event_key=f"bulk-ci-{index:05}",
            source="synthetic",
            url=f"https://example.test/{index}",
            title="Synthetic volume test",
            excerpt="",
            published_at=stamp,
            first_seen_at=stamp,
            verified_source=False,
        )
        for index in range(10_000)
    ]
    try:
        for start in range(0, len(rows), 100):
            store.add_documents(rows[start : start + 100])
        assert [doc.id for doc in store.pending(stamp - timedelta(seconds=1), 8)] == [
            doc.id for doc in rows[:8]
        ]
        timeline, stories = store.news_timeline(stamp, 15)
        assert len(timeline) == len(stories) == 15
        for minute in range(20):
            point = stamp + timedelta(minutes=minute)
            store.save(
                "score_events",
                f"volume-batch-{minute}",
                point,
                {
                    "shadow": {"instrument": "SYNTHETIC-VOLUME"},
                    "experts": [
                        {
                            "expert": "microstructure",
                            "availability": "real_time",
                            "values": {"trade_contracts": minute + 1},
                        }
                    ],
                },
            )
        assert (
            store.historical_trade_volume(
                "SYNTHETIC-VOLUME", [stamp], stamp + timedelta(minutes=18)
            )
            == []
        )
        assert store.historical_trade_volume(
            "SYNTHETIC-VOLUME", [stamp], stamp + timedelta(minutes=20)
        ) == [10.5]
    finally:
        store.close()
