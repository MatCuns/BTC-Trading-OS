import base64
import hmac
import os
from datetime import timedelta

import httpx
import pytest
from conftest import quote
from sqlalchemy import text

from btc_os.domain import now
from btc_os.intel.store import IntelStore
from btc_os.okx_demo import DemoCredentials, DemoProbeRejected, DemoReadOnly
from btc_os.retention import prune_market_quotes
from btc_os.storage import PostgresStore


async def test_okx_demo_probe_sends_only_signed_test_requests():
    instrument = "BTC-USD_UM_XPERP-310404"
    credentials = DemoCredentials.model_validate(
        {"key": "fake", "secret": "local-fixture", "passphrase": "test"}
    )
    replies = {
        "/api/v5/account/config": [{"perm": "read_only"}],
        "/api/v5/account/instruments": [{"instId": instrument, "state": "live"}],
        "/api/v5/account/balance": [{"totalEq": "42"}],
        "/api/v5/account/positions": [{"pos": "0.00"}, {"pos": "-3"}],
        "/api/v5/trade/orders-pending": [],
    }

    def handle(request):
        assert request.url.host == "eea.okx.com" and request.method == "GET"
        assert request.headers["x-simulated-trading"] == "1"
        if request.url.path == "/api/v5/account/instruments":
            assert dict(request.url.params) == {"instType": "FUTURES"}
        message = request.headers["OK-ACCESS-TIMESTAMP"].encode() + b"GET" + request.url.raw_path
        assert (
            request.headers["OK-ACCESS-SIGN"]
            == base64.b64encode(hmac.digest(b"local-fixture", message, "sha256")).decode()
        )
        return httpx.Response(200, json={"code": "0", "data": replies[request.url.path]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        demo = DemoReadOnly(client, credentials)
        report = await demo.probe(instrument)
        assert report["environment_id"] == "OKX_DEMO"
        assert report["account_instrument_visible"] is True
        assert report["nonflat_position_records"] == 1
        assert report["orders_enabled"] is False and report["live_enabled"] is False
        with pytest.raises(DemoProbeRejected, match="endpoint_not_allowed"):
            await demo.get("/api/v5/trade/order")
        replies["/api/v5/account/instruments"] = [
            {"instId": "BTC-USD_UM_XPERP-310328", "state": "live"},
            {"instId": "ETH-USD_UM_XPERP-310328", "state": "live"},
        ]
        del replies["/api/v5/account/positions"]
        missing = await demo.probe(instrument)
        assert not missing["account_instrument_visible"]
        assert missing["visible_demo_btc_xperps"] == ["BTC-USD_UM_XPERP-310328"]
        assert missing["instrument_id"] == instrument and not missing["orders_enabled"]
        replies["/api/v5/account/config"][0]["perm"] = "read_only,withdraw"
        with pytest.raises(DemoProbeRejected, match="unexpected_key_permissions"):
            await demo.probe(instrument)


@pytest.mark.skipif(
    not os.environ.get("BTC_TEST_DATABASE_URL"), reason="Isolated PostgreSQL required"
)
def test_market_retention_is_opt_in_bounded_and_leaves_recent_ticks_and_audit():
    store = PostgresStore(os.environ["BTC_TEST_DATABASE_URL"])
    inst = "RETENTION-ISOLATED-CI"
    with store.engine.connect() as conn:
        before = conn.scalar(text("SELECT count(*) FROM paper.fills"))
    try:
        for days in (600, 500, 300):
            record = quote(stamp=now() - timedelta(days=days)).model_copy(update={"inst_id": inst})
            store.event(record)
        dry = prune_market_quotes(store.engine)
        assert dry["eligible_before"] and dry["deleted_rows"] == 0
        result = prune_market_quotes(store.engine, apply=True, batch_size=1)
        assert result["deleted_rows"] == 1
        with store.engine.connect() as conn:
            saved = (
                conn.execute(
                    text(
                        "SELECT timestamp FROM market.event WHERE payload->>'inst_id' = :inst ORDER BY timestamp"
                    ),
                    {"inst": inst},
                )
                .scalars()
                .all()
            )
            assert len(saved) == 2 and now() - saved[0] < timedelta(days=501)
            assert conn.scalar(text("SELECT count(*) FROM paper.fills")) == before
    finally:
        with store.engine.begin() as conn:
            conn.execute(
                text("DELETE FROM market.event WHERE payload->>'inst_id' = :inst"), {"inst": inst}
            )
        store.close()


@pytest.mark.skipif(
    not os.environ.get("BTC_TEST_DATABASE_URL"), reason="Isolated PostgreSQL required"
)
def test_first_news_prediction_stays_immutable_and_waits_for_its_horizon():
    store = IntelStore(os.environ["BTC_TEST_DATABASE_URL"])
    inst = "NEWS-FORWARD-R3-CI"
    stamp = now()
    prediction = {
        "instrument": inst,
        "event_id": "immutable",
        "asof_utc": stamp.isoformat(),
        "direction": 1,
    }
    try:
        store.save_news_predictions(stamp, [prediction])
        store.save_news_predictions(stamp + timedelta(minutes=2), [prediction | {"direction": -1}])
        horizon = timedelta(minutes=30)
        assert not store.pending_news_predictions(
            inst, stamp + horizon - timedelta(seconds=1), horizon
        )
        [(key, row)] = store.pending_news_predictions(inst, stamp + horizon, horizon)
        assert row == prediction
        store.save(
            "score_events",
            "news-outcome:" + key,
            stamp + horizon,
            {"residual_bps": 4, "instrument": inst},
        )
        assert not store.pending_news_predictions(inst, stamp + horizon, horizon)
        assert store.news_prediction_results(inst) == [4]
    finally:
        with store.engine.begin() as conn:
            conn.execute(
                text("DELETE FROM intel.score_events WHERE payload->>'instrument' = :inst"),
                {"inst": inst},
            )
        store.close()


@pytest.mark.skipif(
    not os.environ.get("BTC_TEST_DATABASE_URL"), reason="Isolated PostgreSQL required"
)
def test_hour_marks_use_observed_closes_and_preserve_missing_minutes():
    store = PostgresStore(os.environ["BTC_TEST_DATABASE_URL"])
    inst = "R3-HOUR-MARKS-CI"
    end = now().replace(second=0, microsecond=0)
    try:
        marks = [
            (190, "123", end),
            (100, "125", end),
            (95, "999", end + timedelta(seconds=1)),
            (20, "124", end),
        ]
        for seconds, price, seen in marks:
            store.event(
                quote(price, stamp=end - timedelta(seconds=seconds)).model_copy(
                    update={"inst_id": inst, "ingest_time": seen}
                )
            )
        context = quote(stamp=end).model_copy(update={"inst_id": inst})
        observed = store.hour_marks(context, end, end)
        assert [mark["price"] for mark in observed] == ["123", "125", "124"]
        from datetime import datetime

        assert datetime.fromisoformat(observed[1]["timestamp"]) - datetime.fromisoformat(
            observed[0]["timestamp"]
        ) == timedelta(minutes=2)
    finally:
        with store.engine.begin() as conn:
            conn.execute(
                text("DELETE FROM market.event WHERE payload->>'inst_id' = :inst"), {"inst": inst}
            )
        store.close()
