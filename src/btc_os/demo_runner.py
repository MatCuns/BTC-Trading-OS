"""Opt-in local forward test. A locked public-feed engine supplies scores only."""

import asyncio
import getpass
import re
import shutil
import sys
import time
import webbrowser
from contextlib import suppress
from datetime import datetime
from decimal import Decimal as D
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url

from btc_os.brokers import DemoRequestRejected
from btc_os.config import Settings
from btc_os.demo_ledger import DemoLedger
from btc_os.demo_login import dialog
from btc_os.demo_orders import DemoIntent, DemoOrderRejected, DemoOrders, decimal, one
from btc_os.demo_report import HOUR, Report
from btc_os.demo_strategy import (
    SYMBOL,
    decide,
    funds,
    intent_for,
    remove_orphan,
    require,
    validate_feed,
    venue_limits,
)
from btc_os.demo_ws import PrivateOrders
from btc_os.domain import Instrument, now
from btc_os.feed import parse_ticker
from btc_os.intel.sources import MODEL, OLLAMA_URL
from btc_os.okx_demo import DemoCredentials
from btc_os.risk import RiskRejected

ROOT = Path(".runtime")
LOCAL = "http://127.0.0.1:8765"


def provision(root: Path, paper: str, password: str) -> str:
    """Fixed local role. An existing database without its local secret requires recovery."""
    url = make_url(paper)
    require(url.host in ("localhost", "127.0.0.1"), "local_postgresql_required")
    host = url.host or "127.0.0.1"
    name = "btc_demo_forward"
    role = "btc_forward_owner"
    secret = root / "demo-db.key"
    with psycopg.connect(
        host=host,
        port=url.port or 5432,
        dbname="postgres",
        user="postgres",
        password=password,
        autocommit=True,
        connect_timeout=5,
    ) as conn:
        has_role = conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone()
        has_db = conn.execute("SELECT 1 FROM pg_database WHERE datname=%s", (name,)).fetchone()
        require(not has_role and not has_db, "existing_demo_db_restore_local_key")
        value = url.set(username=role, password=uuid4().hex + uuid4().hex, database=name)
        with secret.open("x", encoding="utf-8") as f:
            f.write(value.render_as_string(hide_password=False))
        conn.execute(
            sql.SQL(
                "CREATE ROLE btc_forward_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}"
            ).format(sql.Literal(value.password))
        )
        conn.execute("CREATE DATABASE btc_demo_forward OWNER btc_forward_owner")
        conn.execute("REVOKE ALL ON DATABASE btc_demo_forward FROM PUBLIC")
    return value.render_as_string(hide_password=False)


def reason(exc: Exception) -> str:
    if isinstance(exc, DemoRequestRejected):
        code = (exc.order_result or {}).get("sCode", exc.code)
        return "okx_" + str(code) if re.fullmatch(r"[0-9]{1,6}", str(code)) else "okx_rejected"
    if isinstance(exc, DemoOrderRejected) and re.fullmatch("[a-z0-9_]+", str(exc)):
        return str(exc)
    if isinstance(exc, RiskRejected):
        return "risk_limit"
    if isinstance(exc, httpx.HTTPStatusError):
        return "http_" + str(exc.response.status_code)
    return type(exc).__name__


class Session:
    def __init__(self, broker: DemoOrders, report: Report, inst: Instrument):
        self.broker = broker
        self.report = report
        self.inst = inst
        self.ws = PrivateOrders(broker, report)
        self.root = report.root
        self.stop = self.root / "demo.stop"
        self.lock = self.root / "demo.lock"
        self.broker.before_send = self.before_send
        self.checked = 0.0
        self.deadline = 0.0
        self.closing = False
        self.halt = ""
        self.states = {
            r["client_id"]: (r["state"], r["observation"]) for r in broker.ledger.orders()
        }
        self.last_action = ""
        self.last_order_at = 0.0
        self.last_ollama = 0.0
        self.shutdown = False
        self.offline_since = 0.0

    def killing(self) -> bool:
        return self.stop.exists() or not self.lock.exists()

    def admission(self) -> bool:
        elapsed = time.monotonic() - self.report.start
        return elapsed < 30 * HOUR or (
            elapsed < 198 * HOUR and self.report.data.get("30h") == "PASS"
        )

    def before_send(self, intent: DemoIntent) -> None:
        self.broker.ledger.assert_lock()
        if intent.action == "open":
            require(
                not self.killing()
                and not self.halt
                and self.admission()
                and self.ws.ready()
                and time.monotonic() < self.deadline,
                "entry_guard_expired",
            )

    def capture(self) -> None:
        for record in self.broker.ledger.orders():
            key = record["client_id"]
            state, obs = record["state"], record["observation"]
            previous = self.states.get(key, ("", {}))
            if previous == (state, obs):
                continue
            self.states[key] = (state, obs)
            action = record["intent"]["action"]
            public = {k: record[k] for k in ("client_id", "state", "intent", "observation")}
            self.report.event("order", public)
            self.report.data["last_order"] = public
            for field in ("fee", "pnl"):
                if field in obs:
                    total = "reported_order_" + field
                    self.report.data[total] = str(
                        decimal(self.report.data.get(total, 0))
                        + decimal(obs[field])
                        - decimal(previous[1].get(field, 0))
                    )
            if state == "rejected":
                self.halt = "rejected_" + str(obs.get("venue_code", "unknown"))
            if action == "cancel":
                self.report.mark("cancel")
                continue
            size = decimal(obs.get("filled", 0))
            if size > decimal(previous[1].get("filled", 0)):
                self.report.mark("opening_fill" if action == "open" else "closing_fill")
                if size < decimal(record["intent"]["quantity"]):
                    self.report.mark("partial_fill")
            if decimal(obs.get("stop_filled", 0)) > decimal(previous[1].get("stop_filled", 0)):
                self.report.mark("stop_fill")
                self.report.mark("closing_fill")
                self.last_action = self.report.last_score

    async def send(self, intent: DemoIntent) -> None:
        self.report.event(
            "intent", {"intent": intent.model_dump(mode="json"), "score": self.report.last_score}
        )
        self.last_order_at = time.monotonic()
        result = await self.broker.submit(SYMBOL, intent)
        self.capture()
        self.report.data["reconciled"] = False
        self.ws.wake.set()
        if result["state"] == "unknown":
            self.report.mark("uncertain_ack")
        if result["state"] == "rejected":
            raise DemoOrderRejected(self.halt)

    async def inputs(self) -> tuple[dict[str, Any], dict[str, Any]]:
        async def read(url: str) -> dict[str, Any]:
            r = await self.broker.client.get(url, timeout=3)
            r.raise_for_status()
            return dict(r.json())

        state, snap = await asyncio.gather(
            read(LOCAL + "/api/state"), read(LOCAL + "/api/intelligence")
        )
        return state, snap

    async def step(self) -> str:
        b, r = self.broker, self.report
        b.ledger.assert_lock()
        r.mark("database")
        r.data.update(reconciled=False, ws=self.ws.ready())
        info = await b.reconcile(SYMBOL)
        self.capture()
        r.mark("rest")
        p = decimal(info["position"])
        r.data.update(
            position=str(p),
            position_details=info["position_details"],
            pending=info["pending"],
            protection=info["protection"],
            journal_position=info["journal_position"],
        )
        require(not info["unmanaged_pending"], "unmanaged_order")
        working = b.ledger.for_sync()
        if working or info["pending"]:
            if info["uncertain"]:
                raise DemoOrderRejected("unknown_order_wait_for_venue")
            if (
                len(working) == 1
                and working[0]["state"] in {"live", "partially_filled"}
                and working[0]["intent"]["action"] != "cancel"
            ):
                await self.send(
                    DemoIntent(
                        action="cancel",
                        target_id=working[0]["client_id"],
                        client_id="cx" + uuid4().hex[:24],
                    )
                )
            return "RECONCILING"
        require(info["position_reconciled"], "position_mismatch")
        r.data["reconciled"] = True
        if not p:
            self.closing = False
            if await remove_orphan(b):
                r.mark("stop_cleanup")
                return "RECONCILING"
            if self.killing():
                self.shutdown = True
                return "STOPPED_FLAT"
        elif info["protection"] != "exchange_stop_verified":
            self.halt = "unprotected_position"
        else:
            r.mark("verified_stop")
        if p and decimal(info["position_details"].get("lever", "1")) != 1:
            self.halt = "unexpected_leverage"
        if self.killing() or self.halt or self.closing:
            if p:
                return await self.close(p)
            raise DemoOrderRejected(self.halt)
        equity, breach = await funds(b, self.inst)
        r.portfolio(equity)
        if breach:
            self.halt = "equity_limit"
            if p:
                return await self.close(p)
            raise DemoOrderRejected(self.halt)
        if time.monotonic() - self.checked >= 300 or not self.checked:
            await b.account(SYMBOL)
            instrument = await b.instrument(SYMBOL)
            for attr in ("tick", "lot", "contract_btc", "settle_ccy", "min_size", "expiry"):
                require(
                    getattr(instrument, attr) == getattr(self.inst, attr),
                    "instrument_metadata_changed",
                )
            r.data["parameters"].update(await venue_limits(b, instrument))
            r.mark("fee_leverage")
            self.checked = time.monotonic()
        state, snap = await self.inputs()
        q = validate_feed(state, now(), b.settings.stale_seconds)
        if r.data.get("run") and r.data["run"] != state["system"]["run_id"]:
            r.errors["data_service_restarted"] += 1
        r.data["feed"] = {
            k: state["system"]["feed"].get(k)
            for k in ("clock_offset_ms", "reconnects", "exceptions", "queue_lag_ms", "trade_count")
        }
        r.data.update(
            price=str(q.last), feed_age=state["feed_age_seconds"], run=state["system"]["run_id"]
        )
        r.mark("local_feed")
        demo_quote = parse_ticker(
            one(await b.public("/api/v5/market/ticker", {"instId": SYMBOL})), self.inst
        )
        diff = (demo_quote.last / q.last - 1) * 10000
        r.data.update(
            demo_price=str(demo_quote.last),
            spread_bp=round(float((demo_quote.ask - demo_quote.bid) / demo_quote.last * 10000), 3),
            basis_bp=round(float(diff), 3),
        )
        require(
            -2 <= (now() - demo_quote.timestamp).total_seconds() <= b.settings.stale_seconds,
            "stale_demo_ticker",
        )
        r.mark("demo_quote")
        if time.monotonic() - self.last_ollama > 60 or not self.last_ollama:
            response = await b.client.get(OLLAMA_URL + "/api/tags", timeout=3)
            response.raise_for_status()
            model_info = next(
                (m for m in response.json()["models"] if m.get("name") == MODEL), None
            )
            if model_info is None:
                raise DemoOrderRejected("qwen_missing")
            r.data["parameters"].update(
                model_digest=model_info.get("digest"),
                quantization=model_info.get("details", {}).get("quantization_level"),
            )
            r.data["free_disk_mib"] = shutil.disk_usage(self.root).free // 1048576
            r.data["model_gpu_pct"] = None
            try:
                reply = await b.client.get(OLLAMA_URL + "/api/ps", timeout=2)
                reply.raise_for_status()
                for model in reply.json()["models"]:
                    if model.get("name") == MODEL and model.get("size", 0) > 0:
                        pct = round(100 * model["size_vram"] / model["size"], 2)
                        r.data["model_gpu_pct"] = pct
                        r.mark("gpu_full" if pct >= 100 else "cpu_offload")
            except (httpx.HTTPError, ValueError, TypeError, KeyError):
                r.mark("ollama_placement_unavailable")
            if r.data["free_disk_mib"] < 1024:
                self.halt = "low_disk"
                raise DemoOrderRejected(self.halt)
            self.last_ollama = time.monotonic()
            r.mark("ollama_ready")
        if snap.get("status") != "ready":
            require(time.monotonic() - r.start < 120 and not p, "intelligence_unavailable")
            return "WAITING_INTELLIGENCE"
        target, audit = decide(snap, p, now())
        r.observe(snap, audit)
        if p and not target:
            return await self.close(p)
        if not self.ws.ready():
            require(time.monotonic() - r.start < 25, "private_stream_down")
            return "WAITING_PRIVATE_WS"
        if p:
            return "PROTECTED"
        if not self.admission():
            return "OBSERVATION_ONLY"
        if not target:
            return "FLAT"
        if self.last_action == r.last_score:
            return "AWAIT_NEW_SCORE"
        if abs(diff) > 50:
            r.mark("divergence_blocks")
            return "BASIS_LIMIT"
        # Expired observations must not slip through a long broker preflight.
        remaining = [
            (datetime.fromisoformat(audit["factors"][name]["expiry_utc"]) - now()).total_seconds()
            for name in audit["contributions"]
        ]
        self.deadline = time.monotonic() + min(
            *remaining,
            90 - (now() - datetime.fromisoformat(r.last_score)).total_seconds(),
            b.settings.stale_seconds - (now() - q.timestamp).total_seconds(),
        )
        # Do not rely on an earlier account configuration for a new exposure.
        await b.account(SYMBOL)
        r.data["parameters"].update(await venue_limits(b, self.inst))
        intent = await intent_for(b, self.inst, p, target, equity, r.last_score, q)
        self.last_action = r.last_score
        if b.ledger.record(intent.client_id):
            return "AWAIT_NEW_SCORE"
        try:
            await self.send(intent)
        except RiskRejected:
            r.mark("risk_blocks")
            return "RISK_BLOCK"
        except DemoOrderRejected as exc:
            if str(exc) == "price_outside_slippage_cap":
                r.mark("price_blocks")
                return "PRICE_MOVED"
            raise
        return "VERIFY_ENTRY"

    async def close(self, p: D) -> str:
        self.closing = True
        if time.monotonic() - self.last_order_at < 2 and self.last_order_at:
            return "VERIFY_EXIT"
        intent = await intent_for(self.broker, self.inst, p, D(0), D(0), "", None)
        await self.send(intent)
        return "VERIFY_EXIT"

    async def run(self) -> None:
        stream = asyncio.create_task(self.ws.watch())
        r = self.report
        try:
            while not self.shutdown:
                self.ws.wake.clear()
                fault = ""
                start = time.monotonic()
                try:
                    async with asyncio.timeout(35):
                        status = await self.step()
                    self.offline_since = 0
                    fault = self.halt
                except Exception as exc:
                    fault = reason(exc)
                    status = "BLOCKED"
                    self.offline_since = self.offline_since or start
                    if time.monotonic() - self.offline_since > 90:
                        self.halt = self.halt or "watchdog_timeout"
                r.data.update(
                    latency_ms=round((time.monotonic() - start) * 1000),
                    kill=self.killing(),
                    halt=self.halt,
                )
                r.data["new_entries_in_window"] = self.admission()
                r.record(status, fault, end=self.shutdown)
                print(
                    f"{r.data['progress']:6.2f}% | OKX DEMO | {status} {fault} | position {r.data.get('position', '?')} | equity {r.data.get('equity', '?')} | WS {self.ws.ready()} | news {r.count['news_weight']}",
                    flush=True,
                )
                if self.shutdown:
                    self.lock.unlink(missing_ok=True)
                    self.stop.unlink(missing_ok=True)
                    return
                with suppress(TimeoutError):
                    await asyncio.wait_for(
                        self.ws.wake.wait(), 3 if self.closing or self.killing() else 10
                    )
        finally:
            stream.cancel()
            with suppress(asyncio.CancelledError):
                await stream


async def launch(settings: Settings, url: str, credentials: DemoCredentials) -> None:
    ledger = DemoLedger(url, settings.database_url.get_secret_value())
    try:
        with ledger.locked(bootstrap=True):
            r = Report(ROOT, settings)
            r.data["parameters"].update(
                model=MODEL,
                num_ctx=2048,
                num_predict=256,
                temperature=0.1,
                think=False,
                keep_alive="2m",
            )
            r.record("PREFLIGHT")
            print("Report:", r.folder.resolve(), flush=True)
            with suppress(Exception):
                webbrowser.open(LOCAL + "/demo")
            try:
                async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
                    b = DemoOrders(client, credentials, ledger, settings)
                    await b.account(SYMBOL)
                    inst = await b.instrument(SYMBOL)
                    r.data.update(
                        currency=inst.settle_ccy,
                        contract_btc=str(inst.contract_btc),
                        tick=str(inst.tick),
                        lot=str(inst.lot),
                    )
                    (ROOT / "demo.lock").write_text(r.folder.name, encoding="ascii")
                    await Session(b, r, inst).run()
            except Exception as exc:
                r.record("BLOCKED", reason(exc), end=True)
                raise
    finally:
        ledger.close()


def main() -> int:
    try:
        require(
            sys.stdin.isatty() and sys.argv[1:] in (["--okx-demo"], ["--okx-demo", "--gui"]),
            "use_start_demo_bat",
        )
        settings = Settings()
        require(
            settings.feed_mode == "okx"
            and settings.intel_enabled
            and settings.intel_ollama_enabled
            and settings.paper_strategy == "multifactor"
            and settings.port == 8765,
            "demo_profile_required",
        )
        keyfile = ROOT / "demo-db.key"
        url = (
            keyfile.read_text(encoding="utf-8")
            if keyfile.exists()
            else provision(
                ROOT,
                settings.database_url.get_secret_value(),
                getpass.getpass("PostgreSQL local password (postgres, first setup): "),
            )
        )
        print("OKX DEMO only. Automatic simulated orders. STOP_DEMO.bat requests a protected exit.")
        if "--gui" in sys.argv:
            credentials = dialog(closing=(ROOT / "demo.stop").exists())
            if credentials is None:
                print("Accesso annullato. Nessuna connessione OKX DEMO da questo avvio.")
                return 2
        else:
            credentials = DemoCredentials.model_validate(
                {k: getpass.getpass("DEMO " + k + ": ") for k in ("key", "secret", "passphrase")}
            )
        asyncio.run(launch(settings, url, credentials))
        return 0
    except KeyboardInterrupt:
        print("Interrupted. Verify position and protection on OKX DEMO. Restart to reconcile.")
    except Exception as exc:
        print("DEMO blocked:", reason(exc))
        if reason(exc) in {"okx_51001", "instrument_not_available_to_demo_account"}:
            print("Required DEMO X-Perp unavailable. No fallback.")
        print("Check OKX DEMO before restarting.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
