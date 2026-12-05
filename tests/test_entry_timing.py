from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from conftest import MemoryStore, quote
from fastapi.testclient import TestClient

from btc_os.api import create_app
from btc_os.config import Settings
from btc_os.domain import NewsInput, now
from btc_os.engine import TradingEngine
from btc_os.entry_timing import assess_entry
from btc_os.feed import fixture_instrument

D = Decimal


async def strategy_tick(engine, quote_now, target):
    await engine.controls(kill=False, strategy=True)
    engine.strategy.prices.extend([65000.0] * 60)
    engine.last_strategy = now() - timedelta(minutes=2)
    with patch.object(engine.strategy, "target", return_value=D(target)):
        await engine.tick(quote_now)


async def test_restart_blocks_chasing_a_crash_without_news(engine):
    engine.settings.entry_timing_enabled = True
    stamp = now()
    engine.store.event(quote("65000", stamp=stamp - timedelta(minutes=61)))
    engine.store.event(quote("67000", stamp=stamp - timedelta(hours=24, minutes=1)))

    restarted = TradingEngine(engine.settings, engine.store)
    restarted.start()
    await strategy_tick(restarted, quote("62000", stamp=stamp), "-0.25")

    assert restarted.ledger.account.quantity == 0
    assert restarted.ledger.orders == []
    audit = restarted.ledger.decisions[-1]["entry_timing"]
    assert audit["market_extension_score"] == 1
    assert audit["entry_multiplier"] == 0
    assert audit["news"] is None


async def test_late_headline_uses_price_from_before_publication_and_keeps_first_seen(engine):
    engine.settings.entry_timing_enabled = True
    stamp = now()
    published = stamp - timedelta(minutes=12)
    headline = NewsInput(
        event_id="canonical-incident",
        inst_id=engine.ledger.instrument.inst_id,
        direction="bearish",
        source="fixture",
        published_at=published,
    )
    event = await engine.record_news(headline)
    restarted = TradingEngine(engine.settings, engine.store)
    restarted.start()
    repeat = headline.model_copy(update={"published_at": stamp - timedelta(minutes=1)})
    assert await restarted.record_news(repeat) == event

    for age, price in [(1441, "65000"), (61, "65000"), (43, "67000"), (13, "65020")]:
        engine.store.event(quote(price, stamp=stamp - timedelta(minutes=age)))
    await strategy_tick(restarted, quote("65000", stamp=stamp), "-0.25")

    audit = restarted.ledger.decisions[-1]["entry_timing"]
    assert audit["market_extension_score"] == 0
    assert abs(D(audit["news"]["post_publication_bps"])) < 5
    assert audit["news"]["ingestion_delay_seconds"] >= 720
    assert audit["news"]["priced_in_score"] == 1
    assert audit["news"]["priced_in_probability"] is None
    assert not restarted.ledger.orders


async def test_small_move_scales_new_entries_and_preserves_strategy_reductions(engine):
    engine.settings.entry_timing_enabled = True
    stamp = now()
    engine.store.event(quote("65000", stamp=stamp - timedelta(minutes=61)))
    engine.store.event(quote("65000", stamp=stamp - timedelta(hours=24, minutes=1)))
    await strategy_tick(engine, quote("64350", stamp=stamp), "-0.25")
    audit = engine.ledger.decisions[-2]["entry_timing"]
    assert D(audit["adjusted_target"]) == D("-0.125")
    assert engine.ledger.account.quantity < 0

    await strategy_tick(engine, quote("64340", stamp=stamp + timedelta(microseconds=1)), "0")
    assert engine.ledger.account.quantity == 0
    assert engine.ledger.orders[-1].reduce_only


def test_baseline_requires_available_same_instrument_and_feed():
    store = MemoryStore()
    stamp = now()
    cutoff = stamp - timedelta(hours=1)
    latest = quote(stamp=stamp)
    baseline = quote("65000", stamp=cutoff)
    for attributes in (
        {"source": "other"},
        {"inst_id": "other"},
        {"ingest_time": stamp + timedelta(seconds=1)},
        {"timestamp": cutoff + timedelta(milliseconds=1)},
        {"timestamp": cutoff - timedelta(minutes=6)},
    ):
        store.event(baseline.model_copy(update=attributes))
    multiplier, audit = assess_entry(store, latest, stamp, -1, [])
    assert multiplier == 0
    assert audit["market_move_bps"]["1h"] is None
    assert audit["market_extension_score"] is None


def test_news_api_is_local_and_reports_missing_price_history(tmp_path):
    settings = Settings(entry_timing_enabled=True, data_root=tmp_path, _env_file=None)
    app = create_app(settings, MemoryStore(), start_feed=False)
    headers = {"X-BTC-OS": "paper-terminal"}
    with TestClient(app) as client:
        engine = app.state.engine
        engine.set_instrument(fixture_instrument())
        engine.quote = quote()
        payload = {
            "event_id": "headline",
            "inst_id": engine.quote.inst_id,
            "direction": "bearish",
            "source": "fixture",
            "published_at": (now() - timedelta(minutes=5)).isoformat(),
        }
        assert client.post("/api/paper/news", json=payload).status_code == 403
        assert (
            client.post(
                "/api/paper/news",
                headers=headers,
                json={**payload, "published_at": "2026-01-01T10:00"},
            ).status_code
            == 422
        )
        result = client.post("/api/paper/news", headers=headers, json=payload)
        assert result.status_code == 200
        assert result.json()["first_seen_at"]
        assessed = client.get("/api/paper/news/headline")
        assert assessed.status_code == 200
        assert assessed.json()["news"]["age_seconds"] >= 300
        assert assessed.json()["news"]["priced_in_score"] is None
        assert assessed.json()["entry_multiplier"] == 0


async def test_reverse_rechecks_before_opening_opposite_side(engine):
    from btc_os.domain import TargetRequest

    engine.settings.entry_timing_enabled = True
    await engine.target(TargetRequest(client_id="initialLong", target="0.10"))
    stamp = now()
    for window in (timedelta(minutes=61), timedelta(hours=24, minutes=1)):
        engine.store.event(quote("65000", stamp=stamp - window))
    await strategy_tick(engine, quote("65000", stamp=stamp), "-0.25")
    assert engine.ledger.orders[-1].reduce_only
    assert engine.ledger.account.quantity == 0
    assert engine.ledger.reverse

    await engine.record_news(
        NewsInput(
            event_id="late",
            inst_id=engine.ledger.instrument.inst_id,
            direction="bearish",
            source="fixture",
            published_at=stamp - timedelta(minutes=150),
        )
    )
    await engine.tick(quote())
    assert engine.ledger.reverse is None
    assert engine.ledger.account.quantity == 0
    assert engine.ledger.orders[-1].reduce_only
    assert engine.ledger.decisions[-1]["entry_timing"]["entry_multiplier"] == 0
