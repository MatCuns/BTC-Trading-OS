import json
import time
from datetime import timedelta
from decimal import Decimal as D
from zipfile import ZipFile

import httpx
import pytest
from test_demo_cycle import CREDENTIALS, Venue
from test_demo_cycle import demo_urls as demo_urls  # noqa: F811
from test_multifactor import snapshot

from btc_os import __version__
from btc_os.config import Settings
from btc_os.demo_ledger import DemoLedger
from btc_os.demo_orders import DemoOrderRejected, DemoOrders
from btc_os.demo_report import HOUR, REQUIRED, Report
from btc_os.demo_runner import Session
from btc_os.demo_strategy import SIGNAL_SYMBOL, SYMBOL, decide, validate_feed
from btc_os.domain import now


def score(raw=0.25, **factors):
    stamp = now()
    snap = snapshot(stamp, **factors)
    snap.update(
        shadow=dict(raw_target=raw, instrument=SIGNAL_SYMBOL, asof_utc=stamp.isoformat()),
        reference_samples=60,
        inputs={"ollama": "enabled"},
        sources=[],
        extractions={"valid": 1},
        runtime_metrics={},
    )
    return snap


def local():
    return dict(
        account=dict(quantity="0", kill_switch=True, strategy_enabled=False),
        orders=[],
        reference={"strategy": "multifactor"},
        system=dict(
            version=__version__,
            environment_id="INTERNAL_PAPER",
            live_enabled=False,
            database=True,
            reconciled=True,
            feed={"connected": True},
            risk_flags=["KILL_SWITCH"],
            run_id="fixture",
        ),
        quote=dict(
            bid="64999.9",
            ask="65000",
            last="65000",
            source="OKX_EEA_PUBLIC",
            timestamp=now().isoformat(),
            inst_id=SIGNAL_SYMBOL,
        ),
        feed_age_seconds=0.3,
    )


@pytest.mark.parametrize(
    "change", ["stale", "fixture", "unlocked", "wrong_asset", "live", "db", "position"]
)
def test_locked_source(change):
    s = local()
    assert validate_feed(s, now(), 10).inst_id == SIGNAL_SYMBOL
    if change == "stale":
        s["quote"]["timestamp"] = (now() - timedelta(seconds=30)).isoformat()
    if change == "fixture":
        s["quote"]["source"] = "fixture"
    if change == "unlocked":
        s["account"]["kill_switch"] = False
    if change == "wrong_asset":
        s["quote"]["inst_id"] = "OTHER"
    if change == "live":
        s["system"]["live_enabled"] = True
    if change == "db":
        s["system"]["database"] = False
    if change == "position":
        s["account"]["quantity"] = "1"
    with pytest.raises(DemoOrderRejected):
        validate_feed(s, now(), 10)


@pytest.mark.parametrize("direction", [1, -1])
def test_forward_attributes_news_without_order_from_news_alone(direction):
    data = score(direction * 0.25, microstructure=0.5 * direction, news=0.5 * direction)
    t, a = decide(data, D(0), now())
    assert t == D(".25") * direction and a["news_changes_target"] and D(a["without_news"]) == 0
    assert not decide(score(news=1), D(0), now())[0]
    with pytest.raises(DemoOrderRejected):
        decide(data, D(0), now() + timedelta(seconds=91))


@pytest.mark.parametrize("mode", ["ok", "no_fills", "failed", "gap", "degraded"])
def test_checkpoints_are_independent_and_not_a_timer_pass(mode, tmp_path):
    r = Report(tmp_path, Settings(_env_file=None))
    r.record("PREFLIGHT")
    for gate in REQUIRED:
        if gate != "opening_fill" or mode != "no_fills":
            r.mark(gate)
    if mode == "degraded":
        r.data["sources"] = {"bls": {"state": "degraded"}}
    r.start -= 30 * HOUR
    if mode == "gap":
        r.previous -= 46
    r.record("FLAT", "feed_problem" if mode == "failed" else "")
    first = (r.folder / "30h.zip").read_bytes()
    with ZipFile(r.folder / "30h.zip") as z:
        result = json.loads(z.read("summary.json"))
        assert result["verdict"] == {"ok": "PASS", "failed": "FAIL", "gap": "FAIL"}.get(
            mode, "INCOMPLETE"
        )
        assert "database_url" not in str(result)
    r.start -= 168 * HOUR
    r.record("PROTECTED", "later_issue")
    assert (r.folder / "30h.zip").read_bytes() == first
    with ZipFile(r.folder / "30h_plus_7d.zip") as z:
        assert json.loads(z.read("summary.json"))["verdict"] == "FAIL"


class Exchange(Venue):
    def __init__(self):
        super().__init__()
        self.snap = score(microstructure=0.4, news=0.5)
        self.stop = None
        self.lever = "1"
        self.foreign = False

    def handle(self, req):
        path = req.url.path
        if req.url.host == "127.0.0.1":
            assert "OK-ACCESS-KEY" not in req.headers
            return httpx.Response(
                200,
                json={
                    "/api/state": local(),
                    "/api/intelligence": self.snap,
                    "/api/tags": {"models": [{"name": "qwen3:1.7b"}]},
                    "/api/ps": {
                        "models": [{"name": "qwen3:1.7b", "size": 1000, "size_vram": 1000}]
                    },
                }[path],
            )
        assert req.headers["x-simulated-trading"] == "1"
        assert req.url.host == "eea.okx.com"
        if path.endswith(("/ticker", "/positions", "/order")) and req.method == "GET":
            assert req.url.params["instId"] == SYMBOL
            original = super().handle(req)
            if original.json()["code"] != "0":
                return original
            return self.ok([item | {"instId": SYMBOL} for item in original.json()["data"]])
        if path.endswith("/leverage-info"):
            return self.ok([dict(instId=SYMBOL, mgnMode="isolated", lever=self.lever)])
        if path.endswith("/trade-fee"):
            return self.ok([{"feeGroup": [{"taker": "-0.0005"}]}])
        if path.endswith("/instruments"):
            data = super().handle(req).json()["data"]
            data[0].update(
                instId=SYMBOL,
                ctVal="1",
                lotSz="0.0001",
                minSz="0.0001",
                instFamily="BTC-USD_UM_XPERP",
                expTime="1932451200000",
            )
            return self.ok(data)
        if path.endswith("/orders-algo-pending"):
            return self.ok([self.stop] if self.stop else [])
        if path.endswith("/cancel-algos"):
            assert self.position == 0 and json.loads(req.content) == [
                {"instId": SYMBOL, "algoId": "2345"}
            ]
            self.stop = None
            return self.ok([{"algoId": "2345", "sCode": "0"}])
        if req.method == "POST":
            p = json.loads(req.content)
            self.posts.append(p)
            key = p["clOrdId"]
            if self.lose_response:
                raise httpx.ReadTimeout("timeout", request=req)
            side = p["side"]
            size = D(p["sz"])
            if p.get("reduceOnly"):
                assert p["ordType"] == "ioc" and size == abs(self.position)
                assert (side == "buy") == (self.position < 0)
                if len(self.posts) == 2:
                    size -= D(".0001")
            else:
                assert not self.position and p["ordType"] == "fok" and p["tdMode"] == "isolated"
                sl = p["attachAlgoOrds"][0]
                self.stop = dict(
                    algoClOrdId=sl["attachAlgoClOrdId"],
                    algoId="2345",
                    instId=SYMBOL,
                    state="live",
                    side="sell" if side == "buy" else "buy",
                    slOrdPx="-1",
                    slTriggerPxType="last",
                    slTriggerPx=sl["slTriggerPx"],
                    reduceOnly="true",
                    sz=p["sz"],
                )
            self.position += size if side == "buy" else -size
            self.orders[key] = self.order(key, "filled" if size == D(p["sz"]) else "canceled", size)
            return self.ok([{"sCode": "0", "clOrdId": key}])
        return super().handle(req)


@pytest.mark.parametrize(
    "case", ["normal", "short", "kill", "missing_stop", "lost_ack", "foreign", "ws", "leverage"]
)
async def test_forward_full_cycle(tmp_path, demo_urls, case):  # noqa: F811
    venue = Exchange()
    if case == "short":
        venue.snap = score(-0.25, microstructure=-0.5, news=-0.5)
    ledger = DemoLedger(*demo_urls)
    settings = Settings(_env_file=None)
    async with httpx.AsyncClient(transport=httpx.MockTransport(venue.handle)) as client:
        with ledger.locked(bootstrap=True):
            broker = DemoOrders(client, CREDENTIALS, ledger, settings)
            await broker.account(SYMBOL)
            runner = Session(broker, Report(tmp_path, settings), await broker.instrument(SYMBOL))
            runner.lock.touch()
            runner.ws.seen = time.monotonic()
            if case == "foreign":
                venue.position = 1
                runner.stop.touch()
                with pytest.raises(DemoOrderRejected, match="position_mismatch"):
                    await runner.step()
                assert not venue.posts
                return
            if case == "ws":
                runner.ws.seen = 0
                assert await runner.step() == "WAITING_PRIVATE_WS" and not venue.posts
                return
            if case == "leverage":
                venue.lever = "10"
                with pytest.raises(DemoOrderRejected, match="leverage"):
                    await runner.step()
                assert not venue.posts
                return
            if case == "lost_ack":
                venue.lose_response = True
                await runner.step()
                with pytest.raises(DemoOrderRejected, match="unknown_order"):
                    await runner.step()
                assert len(venue.posts) == 1
                return
            assert await runner.step() == "VERIFY_ENTRY"
            assert abs(venue.position) == D(".0384")
            assert await runner.step() == "PROTECTED"
            assert len(venue.posts) == 1 and runner.report.count["news_changes_target"] == 1
            if case == "kill":
                runner.stop.touch()
            elif case == "missing_stop":
                venue.stop = None
            else:
                venue.snap = score(0, microstructure=0.2)
            runner.last_order_at = 0
            assert await runner.step() == "VERIFY_EXIT"
            assert abs(venue.position) == D(".0001") and runner.report.count["partial_fill"] == 1
            runner.last_order_at = 0
            assert await runner.step() == "VERIFY_EXIT"
            assert not venue.position and len(venue.posts) == 3
            if case == "missing_stop":
                assert runner.halt == "unprotected_position"
            else:
                assert await runner.step() == "RECONCILING" and not venue.stop
            runner.stop.touch()
            assert await runner.step() == "STOPPED_FLAT" and runner.shutdown
            runner.report.record("STOPPED_FLAT", end=True)
            assert "passphrase" not in (runner.report.folder / "events.jsonl").read_text()
    ledger.close()


@pytest.mark.parametrize(
    "hour,verdict,expected",
    [
        (29, None, True),
        (30, None, False),
        (31, "PASS", True),
        (32, "INCOMPLETE", False),
        (34, "FAIL", False),
        (198, "PASS", False),
    ],
)
def test_week_only_when_qualified(hour, verdict, expected, tmp_path):
    r = Report(tmp_path, Settings(_env_file=None))
    r.data["30h"] = verdict
    r.start -= hour * HOUR
    assert Session.admission(type("Trial", (), {"report": r})()) == expected


async def test_private_events_reconcile_without_replay(monkeypatch, tmp_path):
    import asyncio
    from types import SimpleNamespace

    from btc_os.demo_ws import PrivateOrders

    subscription = {"channel": "orders", "instType": "FUTURES", "instId": SYMBOL}
    ready = asyncio.Event()
    messages = iter(
        [
            {"event": "login", "code": "0"},
            {"event": "subscribe", "arg": subscription},
            {
                "arg": subscription,
                "data": [
                    {"instId": SYMBOL, "clOrdId": "mine"},
                    {"instId": SYMBOL, "clOrdId": "other"},
                ],
            },
        ]
    )

    class Socket:
        response = True

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def send(self, data):
            assert json.loads(data)["op"] in ("login", "subscribe")

        async def recv(self):
            msg = next(messages, None)
            if msg:
                return json.dumps(msg)
            ready.set()
            await asyncio.sleep(10)

    def mock(url, **kwargs):
        assert url == "wss://wseeapap.okx.com/ws/v5/private" and kwargs["proxy"] is None
        return Socket()

    monkeypatch.setattr("btc_os.demo_ws.connect", mock)
    broker = SimpleNamespace(
        adapter=SimpleNamespace(websocket_login=lambda stamp: {"op": "login"}),
        ledger=SimpleNamespace(record=lambda key: key == "mine"),
    )
    r = Report(tmp_path, Settings(_env_file=None))
    ws = PrivateOrders(broker, r)
    task = asyncio.create_task(ws.watch())
    await asyncio.wait_for(ready.wait(), 2)
    assert ws.ready() and r.count["private_order"] == 1
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not ws.ready()
