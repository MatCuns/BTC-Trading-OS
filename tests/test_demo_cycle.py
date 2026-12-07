import base64
import hmac
import json
import os
from datetime import timedelta
from uuid import uuid4

import httpx
import psycopg
import pytest
from psycopg import sql
from sqlalchemy.engine import make_url

from btc_os.config import Settings
from btc_os.demo_cli import Command, run
from btc_os.demo_ledger import DemoLedger
from btc_os.demo_orders import DemoIntent, DemoOrderRejected, DemoOrders
from btc_os.domain import now
from btc_os.okx_demo import DemoCredentials

INSTRUMENT = "BTC-USD_UM_XPERP-310404"
CREDENTIALS = DemoCredentials.model_validate(
    {"key": "demo-api", "secret": "fixture", "passphrase": "local"}
)


@pytest.fixture
def demo_urls():
    raw = os.environ.get("BTC_TEST_DATABASE_URL")
    if not raw:
        pytest.skip("Isolated PostgreSQL required")
    url = make_url(raw)
    name = "btc_demo_ci_" + uuid4().hex[:12]
    admin = url.set(drivername="postgresql").render_as_string(hide_password=False)
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            yield (
                url.set(database=name).render_as_string(hide_password=False),
                url.set(username="paper_only_ci").render_as_string(hide_password=False),
            )
        finally:
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


class Venue:
    def __init__(self):
        self.orders = {}
        self.posts = []
        self.position = 0
        self.lose_response = False
        self.stop_active = False
        self.stop_fired = False
        self.permissions = "read_only,trade"

    def handle(self, request):
        path, params = request.url.path, request.url.params
        assert request.url.host == "eea.okx.com"
        if not path.startswith(("/api/v5/public/", "/api/v5/market/")):
            assert request.headers["x-simulated-trading"] == "1"
        if request.method == "POST":
            payload = json.loads(request.content)
            self.posts.append((path, payload))
            key = payload["clOrdId"]
            if self.lose_response:
                raise httpx.ReadTimeout("no ACK", request=request)
            if path.endswith("/cancel-order"):
                self.orders[key]["state"] = "canceled"
            elif payload.get("reduceOnly"):
                assert request.headers["expTime"].isdigit()
                assert payload["ordType"] == "ioc" and payload["side"] == "sell"
                self.orders[key] = self.order(key, "canceled", "1")
                self.position -= 1
            else:
                assert request.headers["expTime"].isdigit()
                assert payload["ordType"] == "fok" and payload["tdMode"] == "isolated"
                assert payload["attachAlgoOrds"][0]["attachAlgoClOrdId"] == key + "SL"
                assert payload["attachAlgoOrds"][0]["slTriggerPx"] == "64400"
                self.orders[key] = self.order(key, "filled", payload["sz"])
                self.position += int(payload["sz"])
                self.stop_active = True
            return self.ok([{"sCode": "0", "clOrdId": key}])
        if path.endswith("/config"):
            return self.ok(
                [
                    {
                        "acctLv": "2",
                        "posMode": "net_mode",
                        "uid": "fixture-account",
                        "perm": self.permissions,
                    }
                ]
            )
        if path.endswith("/instruments"):
            return self.ok(
                [
                    {
                        "instId": INSTRUMENT,
                        "instType": "FUTURES",
                        "ruleType": "xperp",
                        "state": "live",
                        "ctType": "linear",
                        "ctValCcy": "BTC",
                        "settleCcy": "USD",
                        "expTime": str(int((now() + timedelta(days=30)).timestamp() * 1000)),
                        "tickSz": "0.1",
                        "lotSz": "1",
                        "minSz": "1",
                        "ctVal": "0.0001",
                    }
                ]
            )
        if path.endswith("/balance"):
            return self.ok([{"details": [{"ccy": "USD", "eq": "10000", "availEq": "9000"}]}])
        if path.endswith("/ticker"):
            return self.ok(
                [
                    {
                        "instId": INSTRUMENT,
                        "bidPx": "64999.9",
                        "askPx": "65000.0",
                        "last": "65000.0",
                        "bidSz": "10",
                        "askSz": "10",
                        "ts": str(int(now().timestamp() * 1000)),
                    }
                ]
            )
        if path.endswith("/positions"):
            return self.ok(
                [
                    {
                        "instId": INSTRUMENT,
                        "pos": str(self.position),
                        "posSide": "net",
                        "mgnMode": "isolated",
                    }
                ]
                if self.position
                else []
            )
        if path.endswith("/orders-pending"):
            return self.ok(
                [
                    row
                    for row in self.orders.values()
                    if row["state"] in {"live", "partially_filled"}
                ]
            )
        if path.endswith("/orders-algo-pending"):
            return self.ok(
                [
                    {
                        "algoClOrdId": "openSL",
                        "instId": INSTRUMENT,
                        "state": "live",
                        "side": "sell",
                        "slOrdPx": "-1",
                        "slTriggerPxType": "last",
                        "slTriggerPx": "64400",
                        "reduceOnly": "true",
                        "sz": "2",
                    }
                ]
                if self.stop_active
                else []
            )
        if path.endswith("/order-algo") and self.stop_fired:
            return self.ok(
                [
                    {
                        "instId": INSTRUMENT,
                        "algoClOrdId": "openSL",
                        "state": "effective",
                        "ordIdList": ["9123"],
                    }
                ]
            )
        if path.endswith("/order"):
            if self.stop_fired and params.get("ordId") == "9123":
                return self.ok(
                    [
                        {
                            "instId": INSTRUMENT,
                            "ordId": "9123",
                            "side": "sell",
                            "reduceOnly": True,
                            "accFillSz": "2",
                        }
                    ]
                )
            order = self.orders.get(params.get("clOrdId"))
            return self.ok([order]) if order else httpx.Response(200, json={"code": "51603"})
        raise AssertionError(path)

    @staticmethod
    def order(key, state, filled):
        return {
            "instId": INSTRUMENT,
            "clOrdId": key,
            "state": state,
            "accFillSz": str(filled),
            "avgPx": "65000",
            "ordId": "1234",
        }

    @staticmethod
    def ok(data):
        return httpx.Response(200, json={"code": "0", "data": data})


def open_intent(client_id="open"):
    return DemoIntent.model_validate(
        {
            "action": "open",
            "client_id": client_id,
            "side": "buy",
            "quantity": "2",
            "limit_price": "65000",
            "stop": "64400",
        }
    )


async def test_demo_cycle_recovers_after_restart_and_reconciles_verified_stop(demo_urls):
    venue = Venue()
    async with httpx.AsyncClient(transport=httpx.MockTransport(venue.handle)) as client:
        first = DemoLedger(*demo_urls)
        try:
            with first.locked(bootstrap=True):
                runtime = DemoOrders(client, CREDENTIALS, first, Settings(_env_file=None))
                await runtime.account(INSTRUMENT)
                assert (await runtime.submit(INSTRUMENT, open_intent()))["state"] == "filled"
                state = await runtime.reconcile(INSTRUMENT)
                assert (
                    state["protection"] == "exchange_stop_verified" and state["position_reconciled"]
                )
        finally:
            first.close()
        venue.position = 0
        venue.stop_active = False
        venue.stop_fired = True
        recovered = DemoLedger(*demo_urls)
        try:
            with recovered.locked():
                resumed = DemoOrders(client, CREDENTIALS, recovered, Settings(_env_file=None))
                await resumed.account(INSTRUMENT)
                state = await resumed.reconcile(INSTRUMENT)
                assert state["position_reconciled"] and state["journal_position"] == "0"
                assert recovered.record("open")["observation"]["stop_order_ids"] == ["9123"]
                assert (await resumed.submit(INSTRUMENT, open_intent()))["state"] == "filled"
                assert len(venue.posts) == 1
        finally:
            recovered.close()


async def test_unknown_post_is_not_replayed_and_partial_fill_is_preserved(demo_urls):
    venue = Venue()
    ledger = DemoLedger(*demo_urls)
    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(venue.handle)) as client:
            with ledger.locked(bootstrap=True):
                runtime = DemoOrders(client, CREDENTIALS, ledger, Settings(_env_file=None))
                await runtime.account(INSTRUMENT)
                venue.lose_response = True
                assert (await runtime.submit(INSTRUMENT, open_intent()))["state"] == "unknown"
                assert (await runtime.submit(INSTRUMENT, open_intent()))["state"] == "unknown"
                with pytest.raises(DemoOrderRejected, match="reconcile_or_cancel"):
                    await runtime.submit(INSTRUMENT, open_intent("other"))
                assert len(venue.posts) == 1
                venue.lose_response = False
                venue.position = 1
                venue.orders["open"] = venue.order("open", "partially_filled", "1")
                state = await runtime.reconcile(INSTRUMENT)
                assert state["pending"] == 1 and state["position_reconciled"]
                assert state["protection"] == "exchange_stop_unverified"
                cancel = DemoIntent(action="cancel", client_id="cancel", target_id="open")
                assert (await runtime.submit(INSTRUMENT, cancel))["state"] == "canceled"
                reduce = DemoIntent.model_validate(
                    {
                        "action": "reduce",
                        "client_id": "reduce",
                        "side": "sell",
                        "quantity": "1",
                        "limit_price": "64999.9",
                    }
                )
                assert (await runtime.submit(INSTRUMENT, reduce))["observation"]["filled"] == "1"
                assert (await runtime.reconcile(INSTRUMENT))["position_reconciled"]
    finally:
        ledger.close()


def test_demo_ledger_refuses_paper_target():
    with pytest.raises(ValueError, match="distinct"):
        candidate = "postgresql+psycopg://user@localhost/btc_demo_test"
        DemoLedger(candidate, candidate)


async def test_demo_cli_requires_explicit_confirmation_before_connecting():
    raw = Command.model_validate(
        {
            "database": "invalid",
            "instrument": INSTRUMENT,
            "intent": open_intent().model_dump(mode="json"),
        }
    )
    with pytest.raises(DemoOrderRejected, match="explicit_demo_confirmation_required"):
        await run(raw)


async def test_private_stream_uses_demo_login_and_order_subscription(monkeypatch):
    from btc_os import demo_orders

    subscription = {"channel": "orders", "instType": "FUTURES", "instId": INSTRUMENT}
    sent = []

    class Socket:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return None

        async def send(self, value):
            sent.append(json.loads(value))

        async def recv(self):
            return '{"event":"login","code":"0"}'

        async def __aiter__(self):
            yield json.dumps({"event": "subscribe", "arg": subscription})

    def connect(url, **kwargs):
        assert url == "wss://wseeapap.okx.com/ws/v5/private"
        assert kwargs["proxy"] is None
        return Socket()

    monkeypatch.setattr(demo_orders, "connect", connect)
    async with httpx.AsyncClient() as client:
        demo = DemoOrders(client, CREDENTIALS, None, Settings(_env_file=None))
        demo.instrument_id = INSTRUMENT
        assert await demo.verify_private_stream(INSTRUMENT) == "orders_subscription_acknowledged"
    login = sent[0]["args"][0]
    value = (login["timestamp"] + "GET/users/self/verify").encode()
    assert login["sign"] == base64.b64encode(hmac.digest(b"fixture", value, "sha256")).decode()
    assert sent[1] == {"op": "subscribe", "args": [subscription]}
