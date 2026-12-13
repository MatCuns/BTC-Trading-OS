import os
from datetime import timedelta
from decimal import Decimal as D
from unittest.mock import AsyncMock

import httpx
import pytest
from conftest import quote
from sqlalchemy import text

from btc_os.domain import Account, now
from btc_os.engine import ReferenceStrategy
from btc_os.feed import MarketFeed, fixture_instrument
from btc_os.intel.optional import fred_release_dates
from btc_os.intel.sources import InvalidExtraction, extract
from btc_os.paper_history import decision_history, paper_window
from btc_os.storage import PostgresStore


@pytest.mark.parametrize(
    ("prices", "signal", "target"),
    [
        ([100] * 59, "warming_up", "0"),
        ([100] * 60, "zero_volatility", "0"),
        ([100, 101] * 30, "volatility_above_limit", "0"),
        ([100, 100.01] * 30, "trend_below_threshold", "0"),
        ([100 + i / 100 for i in range(60)], "positive_trend", "0.25"),
        ([100 - i / 100 for i in range(60)], "negative_trend", "-0.25"),
    ],
)
def test_flat_reasons(prices, signal, target):
    strategy = ReferenceStrategy()
    for p in prices:
        value = strategy.target(D(str(p)))
    assert strategy.audit["signal"] == signal and value == D(target)
    if len(prices) == 60:
        assert strategy.audit["threshold_bp"] == pytest.approx(
            max(15, 3 * strategy.audit["volatility_bp"])
        )


async def test_real_reference_hold_records_inputs_and_controls_clear_samples(engine):
    await engine.controls(strategy=True)
    for i in range(60):
        engine.last_strategy = now() - timedelta(seconds=61)
        await engine.tick(quote(str(65000 + i % 2)))
    assert engine.reconciled
    row = engine.store.saved.decisions[-1]
    assert row["action"] == "HOLD" and row["origin"] == "reference"
    assert row["reference"]["signal"] == "trend_below_threshold"
    assert row["reference"]["target"] == "0"
    assert engine.snapshot()["reference"]["last"]["threshold_bp"] == 15
    await engine.controls(kill=True)
    assert not engine.strategy.prices and engine.snapshot()["reference"]["gate"] == "kill_switch"


async def test_out_of_sequence_and_reconnect(engine):
    feed = MarketFeed(engine)
    old = engine.quote
    stamp = now()
    await engine.tick(quote(stamp=stamp + timedelta(minutes=1)))
    assert engine.quote == old
    engine.quote = None
    await engine.tick(quote(stamp=stamp - timedelta(minutes=2)))
    assert engine.quote is None and engine.reconciled
    await engine.tick(quote())
    assert engine.quote
    for _ in range(7):
        feed.disconnected(stamp, TimeoutError())
    feed.fresh_ticker(stamp + timedelta(seconds=5))
    assert feed.metrics["last_outage_seconds"] == 5
    feed.fresh_ticker(stamp + timedelta(seconds=66))
    assert feed.disconnected(stamp + timedelta(seconds=67), ValueError("private")) <= 3
    assert feed.metrics["reconnects"] == 8 and "private" not in str(feed.metrics)


async def test_lookup_fault_during_strategy_cannot_be_committed(engine, monkeypatch):
    await engine.controls(strategy=True)

    def failure(_):
        raise ConnectionError("private")

    monkeypatch.setattr(engine.store, "lookup_request", failure)
    engine.strategy.prices.extend([65000.0] * 59)
    engine.last_strategy = now() - timedelta(seconds=61)
    version = engine.ledger.version
    await engine.tick(quote())
    assert not engine.persistence_ok and not engine.reconciled
    assert engine.last_fault["stage"] == "request_lookup" and "private" not in str(
        engine.last_fault
    )
    assert engine.store.saved.version == version


async def test_fred_calendar_is_only_context():
    day = now().date()

    def response(req):
        assert req.url.host == "api.stlouisfed.org"
        if req.url.params["release_id"] == "50":
            return httpx.Response(403)
        return httpx.Response(
            200, json={"release_dates": [{"date": day.isoformat(), "release_id": 10}]}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as client:
        dates = await fred_release_dates(client, "fixture", day)
    assert dates == {"CPI calendar date (FRED)": day.isoformat()}


async def test_output_limit_is_quarantined():
    client = AsyncMock()
    client.post.return_value = httpx.Response(
        200,
        json={"message": {"content": "{}"}, "done_reason": "length"},
        request=httpx.Request("POST", "http://localhost"),
    )
    with pytest.raises(InvalidExtraction) as err:
        await extract(client, "title", "excerpt")
    assert err.value.category == "output_limit"


@pytest.mark.skipif(not os.getenv("BTC_TEST_DATABASE_URL"), reason="requires isolated PostgreSQL")
def test_window_and_legacy_replay(monkeypatch):
    from btc_os.domain import Fill, Order

    store = PostgresStore(os.environ["BTC_TEST_DATABASE_URL"])
    stop = now().replace(second=0, microsecond=0) - timedelta(days=2)
    inst = fixture_instrument()
    account = Account(
        cash=D(1000), peak_equity=D(1000), day_equity=D(1000), strategy_enabled=True, fees=D("5")
    )
    import json
    from uuid import uuid4

    prefix = uuid4().hex
    try:
        with store.engine.begin() as conn:
            for i in range(63):
                at = stop - timedelta(minutes=64 - i) + timedelta(seconds=10)
                q = quote(str(65000 + i % 2), stamp=at)
                q.ingest_time = at
                ident = prefix + str(i)
                d = dict(timestamp=at.isoformat(), action="HOLD", decision_id=ident)

                def save(table, data, ident=ident, at=at):
                    conn.execute(
                        text(
                            f"INSERT INTO paper.{table}(id,environment_id,timestamp,payload) VALUES (:id,'INTERNAL_PAPER',:t,CAST(:p AS jsonb))"
                        ),
                        dict(id=ident, t=at, p=json.dumps(data)),
                    )

                if i in (3, 5):
                    d.update(action="OPEN_LONG" if i == 3 else "FLAT", origin="reference")
                    account.fees += D("0.1")
                    account.quantity = D(int(i == 3))
                    order = Order(
                        client_id=ident,
                        decision_id=ident,
                        inst_id=inst.inst_id,
                        quantity=D(1),
                        side="buy" if i == 3 else "sell",
                        reason=d["action"],
                    )
                    save("orders", order.model_dump(mode="json"))
                    fill = Fill(
                        id=ident,
                        client_id=ident,
                        inst_id=inst.inst_id,
                        quantity=D(1),
                        price=q.last,
                        fee=D("0.1"),
                        realized_pnl=D(0),
                        liquidity="taker",
                        timestamp=at,
                    )
                    conn.execute(
                        text(
                            "INSERT INTO paper.fills(id,environment_id,timestamp,payload,order_id,fee) VALUES (:id,'INTERNAL_PAPER',:t,CAST(:p AS jsonb),:id,0.1)"
                        ),
                        dict(id=ident, t=at, p=fill.model_dump_json()),
                    )
                save("decisions", d)
                save(
                    "snapshots",
                    {
                        "account": account.model_dump(mode="json"),
                        "quote": q.model_dump(mode="json"),
                        "equity": str(1005 - account.fees),
                    },
                )
                if i in (3, 4, 5):
                    conn.execute(
                        text(
                            "INSERT INTO market.event VALUES(:id,:at,:at,:source,'validated','test',CAST(:p AS jsonb))"
                        ),
                        dict(id=ident, at=at, source=q.source, p=q.model_dump_json()),
                    )
        history, ledger, meta, marks = paper_window(store.engine, inst, stop, 2)
        assert meta["status"] == "ready" and len(history) == 63
        assert ledger.account.fees == D("0.2") and meta["fees_by_origin"] == {"reference": 0.2}
        assert meta["order_count"] == 2 and meta["one_contract_orders"] == 2 and len(marks) == 3
        assert (
            decision_history(store.engine, stop, 2, False)["rows"][0]["inferred_reference"][
                "signal"
            ]
            == "trend_below_threshold"
        )
        assert len(decision_history(store.engine, stop, 2, True)["rows"]) == 2
        _, ledger, meta, _ = paper_window(store.engine, inst, stop, 1)
        assert meta["carry_fills_excluded_from_episodes"] == 1 and not ledger.fills
    finally:
        with store.engine.begin() as conn:
            for table in ("fills", "orders", "decisions", "snapshots"):
                conn.execute(
                    text(f"DELETE FROM paper.{table} WHERE id LIKE :id"), dict(id=prefix + "%")
                )
            conn.execute(
                text("DELETE FROM market.event WHERE dedupe_hash LIKE :id"), dict(id=prefix + "%")
            )
        store.close()


async def test_official_bls_feeds_keep_atom_content_and_report_403(monkeypatch):
    from unittest.mock import Mock

    from btc_os.config import Settings
    from btc_os.intel.service import Intelligence

    service = Intelligence(Settings(_env_file=None), Mock(), AsyncMock())
    stored = Mock()
    monkeypatch.setattr(service.store, "add_documents", stored)
    monkeypatch.setattr(service.store, "health", Mock())

    def reply(request):
        assert request.url.host == "www.bls.gov"
        if request.url.path == "/feed/empsit.rss":
            return httpx.Response(403)
        assert request.url.path == "/feed/cpi.rss"
        return httpx.Response(
            200,
            text=f"""
            <feed xmlns="http://www.w3.org/2005/Atom"><entry>
              <title>New CPI data</title>
              <link href="https://www.bls.gov/news.release/archives/cpi_01012026.htm"/>
              <published>{now().isoformat()}</published>
              <content type="text">Prices changed in November.</content>
            </entry></feed>""",
        )

    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            await service.bls_alternatives(client)
        item = stored.call_args.args[0][0]
        assert item.verified_source and item.source == "bls_cpi"
        assert item.excerpt == "Prices changed in November."
        assert service.health.records["bls_empsit"].detail == "http_403"
    finally:
        service.close()


async def test_fred_daily_partial_data_and_no_secret_in_report(monkeypatch):
    from unittest.mock import Mock

    from btc_os.config import Settings
    from btc_os.intel.service import Intelligence

    service = Intelligence(
        Settings(_env_file=None, intel_fred_key="test-key"), lambda: (None, 0, 0, 0), AsyncMock()
    )
    monkeypatch.setattr(service.store, "health", Mock())

    class Done(Exception):
        pass

    async def once(seconds):
        if seconds > 1:
            raise Done

    def reply(request):
        assert request.url.host == "api.stlouisfed.org"
        args = request.url.params
        assert args["api_key"] == "test-key" and args["limit"] == "60"
        if args["series_id"] == "SP500":
            return httpx.Response(
                200, json={"observations": [{"date": args["realtime_end"], "value": "5000"}]}
            )
        return httpx.Response(403)

    try:
        monkeypatch.setattr("btc_os.intel.service.asyncio.sleep", once)
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            with pytest.raises(Done):
                await service.optional_fred(client)
        signal = service.context["cross_asset"]
        assert signal.evidence_count == 1 and signal.score is None
        assert "HTTP 403" in signal.values["missing series"]
        assert "test-key" not in signal.model_dump_json()
    finally:
        service.close()


async def test_reference_goes_long_then_flat_and_keeps_evaluating(engine):
    await engine.controls(strategy=True)
    observed = {}
    for i in range(103):
        price = str(65000 + min(85, i) * 6 + i % 2)
        engine.last_strategy = now() - timedelta(seconds=61)
        await engine.tick(quote(price))
        row = engine.ledger.decisions[-1]
        observed[i + 1] = (row["action"], row["reference"]["signal"])
        assert engine.reconciled
    assert observed[59] == ("WARMUP", "warming_up")
    assert observed[60] == ("OPEN_LONG", "positive_trend")
    assert observed[102] == ("FLAT", "trend_below_threshold")
    assert observed[103] == ("HOLD", "trend_below_threshold")
    assert not engine.ledger.account.quantity and len(engine.ledger.orders) == 2


async def test_disable_reference_cancels_only_its_unfilled_entries(engine):
    from btc_os.domain import TargetRequest

    await engine.controls(strategy=True)
    engine.strategy.prices.extend([64000.0 + i * 17 for i in range(59)])
    engine.last_strategy = now() - timedelta(seconds=61)
    await engine.tick(quote(size="1"))
    assert engine.pending()[0].status == "PARTIAL"
    held = engine.ledger.account.quantity
    await engine.controls(strategy=False)
    assert not engine.pending() and engine.ledger.orders[-1].status == "CANCELLED"
    await engine.tick(quote())
    assert engine.ledger.account.quantity == held
    await engine.target(
        TargetRequest(client_id="manualopen", target=D("0.25"), limit_price=D(64000))
    )
    await engine.controls(strategy=False)
    assert engine.pending()[0].client_id == "manualopen-target"


async def test_disable_during_auto_reverse_prevents_reopening(engine):
    from btc_os.domain import TargetRequest

    await engine.target(TargetRequest(client_id="manualopen", target=D("0.25")))
    await engine.controls(strategy=True)
    engine.strategy.prices.extend([66000.0 - i * 17 for i in range(59)])
    engine.last_strategy = now() - timedelta(seconds=61)
    await engine.tick(quote())
    assert engine.ledger.reverse and engine.ledger.account.quantity == 0
    await engine.controls(strategy=False)
    await engine.tick(quote())
    assert not engine.ledger.reverse and engine.ledger.account.quantity == 0
