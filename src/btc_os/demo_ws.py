"""Persistent private DEMO channel. Reconnects never imply an order retry."""

import asyncio
import json
import time

from websockets.asyncio.client import connect

from btc_os.demo_orders import DemoOrders
from btc_os.demo_report import Report
from btc_os.demo_strategy import SYMBOL, require
from btc_os.domain import now


class PrivateOrders:
    def __init__(self, broker: DemoOrders, report: Report):
        self.broker = broker
        self.report = report
        self.seen = 0.0
        self.wake = asyncio.Event()

    def ready(self) -> bool:
        return bool(self.seen) and time.monotonic() - self.seen < 30

    async def watch(self) -> None:
        subscription = {"channel": "orders", "instType": "FUTURES", "instId": SYMBOL}
        delay = 2
        while True:
            try:
                async with connect(
                    "wss://wseeapap.okx.com/ws/v5/private",
                    open_timeout=5,
                    close_timeout=2,
                    proxy=None,
                    host="wseeapap.okx.com",
                ) as sock:
                    require(sock.response is not None, "private_connection_failed")
                    async with asyncio.timeout(12):
                        await sock.send(
                            json.dumps(
                                self.broker.adapter.websocket_login(str(int(now().timestamp())))
                            )
                        )
                        login = json.loads(await sock.recv())
                        require(
                            login.get("event") == "login" and login.get("code") == "0",
                            "private_login_failed",
                        )
                        await sock.send(json.dumps({"op": "subscribe", "args": [subscription]}))
                        while True:
                            event = json.loads(await sock.recv())
                            require(event.get("event") != "error", "subscription_error")
                            if (
                                event.get("event") == "subscribe"
                                and event.get("arg") == subscription
                            ):
                                break
                    if self.report.count["private_ws"]:
                        self.report.mark("reconnect")
                    delay = 2
                    self.report.mark("private_ws")
                    self.seen = time.monotonic()
                    self.wake.set()
                    while True:
                        try:
                            message = await asyncio.wait_for(sock.recv(), 18)
                        except TimeoutError:
                            await sock.send("ping")
                            message = await asyncio.wait_for(sock.recv(), 6)
                        self.seen = time.monotonic()
                        if message == "pong":
                            continue
                        event = json.loads(message)
                        require(
                            event.get("event") not in {"error", "notice", "unsubscribe"},
                            "ws_interrupted",
                        )
                        if event.get("arg", {}).get("channel") == "orders":
                            for order in event.get("data", []):
                                key = order.get("clOrdId", "")
                                if (
                                    order.get("instId") == SYMBOL
                                    and key
                                    and self.broker.ledger.record(key)
                                ):
                                    self.report.mark("private_order")
                            self.wake.set()
            except Exception:
                self.report.mark("ws_disconnects")
            finally:
                self.seen = 0
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)
