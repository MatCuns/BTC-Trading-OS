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
def test_resumable_bootstrap_and_minimum_runtime_privileges(tmp_path):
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
        with patch(
            "sys.stdin",
            StringIO(json.dumps({"admin": url.username, "password": url.password or ""}) + "\n"),
        ):
            restore_drill("pg_restore")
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
def test_btc_chart_reads_stored_samples_after_new_store_start():
    from datetime import UTC, datetime, timedelta

    start = datetime(2026, 11, 6, 18, tzinfo=UTC)
    instrument, source = "BTC-CHART-CI", "OKX_EEA_PUBLIC"
    url = os.environ["BTC_TEST_DATABASE_URL"]
    writer = PostgresStore(url)
    try:
        for i, price, market, provider in (
            (12, "65000", instrument, source),
            (14, "65100", instrument, source),
            (29, "65200", instrument, source),
            (28, "91000", "ANOTHER-MARKET", source),
            (13, "1", instrument, "SYNTHETIC_FIXTURE"),
        ):
            stamp = start + timedelta(seconds=i)
            item = quote(price, stamp=stamp).model_copy(
                update={
                    "inst_id": market,
                    "source": provider,
                    "ingest_time": stamp,
                }
            )
            writer.event(item)
    finally:
        writer.close()

    reader = PostgresStore(url)
    try:
        history = reader.market_chart(instrument, source, start, start + timedelta(minutes=1))
        assert [row["price"] for row in history] == ["65100", "65200"]
        assert datetime.fromisoformat(history[-1]["timestamp"]) == start + timedelta(seconds=29)
    finally:
        reader.close()
