import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from btc_os import __version__
from btc_os.config import Settings
from btc_os.domain import Quote, TargetRequest, now
from btc_os.engine import TradingEngine
from btc_os.feed import MarketFeed
from btc_os.intel.research import completed_episodes, observed_metrics
from btc_os.intel.service import Intelligence
from btc_os.observability import RUN_ID, configure_logs
from btc_os.paper_history import decision_history, paper_window
from btc_os.risk import RiskRejected
from btc_os.storage import PostgresStore, Store


class Controls(BaseModel):
    kill_switch: bool | None = None
    strategy_enabled: bool | None = None


def create_app(
    settings: Settings | None = None, store: Store | None = None, start_feed: bool = True
) -> FastAPI:
    config = settings or Settings()
    storage = store or PostgresStore(config.database_url.get_secret_value())
    engine = TradingEngine(config, storage)
    feed = MarketFeed(engine)

    def market_sample() -> tuple[Quote | None, float, float, int]:
        return (
            engine.quote,
            float(feed.buy_contracts),
            float(feed.sell_contracts),
            feed.metrics["trade_count"],
        )

    intelligence = (
        Intelligence(config, market_sample, feed.public)
        if config.intel_enabled and start_feed and isinstance(storage, PostgresStore)
        else None
    )
    if intelligence and config.paper_strategy == "multifactor":
        engine.factor_snapshot = lambda: intelligence.snapshot
    if intelligence and config.intel_paper_filter_enabled:
        engine.reference_entry_cap = intelligence.reference_entry_cap
    log = configure_logs(config.data_root)
    started = now()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine.start()
        log.info("startup_reconciliation_complete" if engine.reconciled else "startup_blocked")
        task = asyncio.create_task(feed.run()) if start_feed else None
        intel_task = asyncio.create_task(intelligence.run()) if intelligence else None
        try:
            yield
        finally:
            running = [job for job in (task, intel_task) if job is not None]
            for job in running:
                job.cancel()
            await asyncio.gather(*running, return_exceptions=True)
            if intelligence:
                intelligence.close()
            log.info("shutdown")
            if isinstance(storage, PostgresStore):
                storage.close()

    app = FastAPI(title="BTC Quant OS PAPER", version=__version__, lifespan=lifespan)
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )
    app.state.engine, app.state.feed = engine, feed

    @app.exception_handler(RiskRejected)
    async def rejected(request: Request, exc: RiskRejected) -> JSONResponse:
        log.warning("risk_rejected")
        return JSONResponse(
            {"detail": str(exc), "environment_id": "INTERNAL_PAPER"}, status_code=409
        )

    async def write_guard(
        request: Request, x_btc_os: Annotated[str | None, Header()] = None
    ) -> None:
        if Path(".runtime/demo.lock").exists():
            raise HTTPException(409, "OKX DEMO session. PAPER controls locked.")
        origin = request.headers.get("origin")
        if x_btc_os != "paper-terminal" or (
            origin
            and origin not in {f"http://127.0.0.1:{config.port}", f"http://localhost:{config.port}"}
        ):
            raise HTTPException(403, "Local PAPER terminal header/origin required")

    @app.get("/demo")
    async def demo_page() -> FileResponse:
        return FileResponse(
            Path(__file__).with_name("demo.html"),
            headers={
                "Cache-Control": "no-store",
                "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'",
            },
        )

    @app.get("/demo.js")
    async def demo_js() -> FileResponse:
        return FileResponse(
            Path(__file__).with_name("demo.js"),
            media_type="text/javascript",
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/demo/status")
    async def demo_status() -> FileResponse:
        path = Path(".runtime/demo-status.json")
        if not path.is_file():
            raise HTTPException(404, "No DEMO session")
        return FileResponse(
            path, media_type="application/json", headers={"Cache-Control": "no-store"}
        )

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {
            "version": __version__,
            "run_id": RUN_ID,
            "environment_id": "INTERNAL_PAPER",
            "live_enabled": False,
            "database": engine.persistence_ok,
            "last_fault": engine.last_fault,
            "reconciled": engine.reconciled,
            "uptime_seconds": (now() - started).total_seconds(),
            "risk_flags": engine.snapshot()["risk_flags"],
            "feed": feed.metrics,
            "feed_message": feed.message,
        }

    reports_lock = asyncio.Lock()

    @app.get("/api/paper/decisions")
    async def decisions(
        hours: int = Query(default=24, ge=1, le=72),
        changes_only: bool = False,
        until: datetime | None = None,
    ) -> dict[str, Any]:
        if until is not None and until.tzinfo is None:
            raise HTTPException(422, "Time zone required")
        if not isinstance(storage, PostgresStore):
            return {"rows": engine.ledger.decisions[-100:][::-1], "truncated": True}
        async with reports_lock:
            try:
                return await asyncio.to_thread(
                    decision_history, storage.engine, until or now(), hours, changes_only
                )
            except SQLAlchemyError:
                raise HTTPException(503, "Decision history unavailable") from None

    @app.get("/api/research")
    async def research(
        hours: int = Query(default=24, ge=1, le=72), until: datetime | None = None
    ) -> dict[str, Any]:
        if until is not None and (until.tzinfo is None or until > now()):
            raise HTTPException(422, "A past timestamp with time zone is required")
        if not engine.reconciled:
            return {"status": "unavailable"}
        cost = float(2 * (config.taker_fee + config.slippage_bps / 10_000))
        history, ledger = list(engine.history), engine.ledger.model_copy(deep=True)
        window: dict[str, Any] = {"source": "session_ticks", "status": "ready"}
        paths = None
        if isinstance(storage, PostgresStore):
            if not ledger.instrument:
                return {"status": "waiting"}
            try:
                async with reports_lock:
                    history, ledger, window, paths = await asyncio.to_thread(
                        paper_window, storage.engine, ledger.instrument, until or now(), hours
                    )
            except (SQLAlchemyError, ValueError, KeyError):
                return {"status": "history_unavailable"}
            if window["status"] != "ready" or not engine.reconciled:
                return {"status": window["status"] if engine.reconciled else "unavailable"}
        context = {}
        if intelligence and ledger.instrument and (episodes := completed_episodes(ledger)):
            entries = [datetime.fromisoformat(row["start"]) for row in episodes[-60:]]
            with suppress(SQLAlchemyError):
                context = await asyncio.to_thread(
                    intelligence.store.episode_context, ledger.instrument.inst_id, entries
                )
        report = await asyncio.to_thread(observed_metrics, history, ledger, cost, context, paths)
        return report | window | {"configured_slippage_bps": float(config.slippage_bps)}

    @app.get("/api/intelligence")
    async def intel_state() -> dict[str, Any]:
        return intelligence.snapshot if intelligence else {"mode": "shadow", "status": "disabled"}

    @app.get("/api/market/hour")
    async def market_hour() -> dict[str, Any]:
        quote = engine.quote
        if not quote or not isinstance(storage, PostgresStore):
            return {"status": "waiting", "points": []}
        stamp = now()
        end = stamp.replace(second=0, microsecond=0)
        try:
            points = await asyncio.to_thread(storage.hour_marks, quote, end, stamp)
        except SQLAlchemyError:
            return {"status": "unavailable", "points": [], "instrument": quote.inst_id}
        return {"status": "ready", "points": points, "instrument": quote.inst_id}

    @app.get("/api/intelligence/overview")
    async def intel_overview() -> dict[str, Any]:
        instrument = engine.ledger.instrument
        if not intelligence or not instrument:
            return {"status": "waiting" if intelligence else "disabled", "history": []}
        return await intelligence.summary(instrument.inst_id)

    @app.get("/api/state")
    async def state() -> dict[str, Any]:
        return {**engine.snapshot(), "system": await health()}

    @app.post("/api/paper/target")
    async def target(
        body: TargetRequest, request: Request, x_btc_os: Annotated[str | None, Header()] = None
    ) -> dict[str, Any]:
        await write_guard(request, x_btc_os)
        orders = await engine.target(body)
        log.info(
            "paper_target_committed",
            extra={
                "decision_id": orders[0].decision_id if orders else None,
                "correlation_id": body.client_id,
            },
        )
        return {
            "environment_id": "INTERNAL_PAPER",
            "orders": [o.model_dump(mode="json") for o in orders],
        }

    @app.post("/api/paper/controls")
    async def controls(
        body: Controls, request: Request, x_btc_os: Annotated[str | None, Header()] = None
    ) -> dict[str, Any]:
        await write_guard(request, x_btc_os)
        await engine.controls(body.kill_switch, body.strategy_enabled)
        log.info("paper_controls_committed")
        return engine.snapshot()

    @app.websocket("/ws")
    async def stream(socket: WebSocket) -> None:
        origin = socket.headers.get("origin")
        if origin and origin not in {
            f"http://127.0.0.1:{config.port}",
            f"http://localhost:{config.port}",
        }:
            await socket.close(code=1008)
            return
        await socket.accept()
        try:
            while True:
                await socket.send_json({**engine.snapshot(), "system": await health()})
                await asyncio.sleep(1)
        except WebSocketDisconnect:
            return

    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/")
        async def index() -> FileResponse:
            return FileResponse(
                dist / "index.html",
                headers={
                    "Cache-Control": "no-cache",
                    "Content-Security-Policy": "default-src 'self'; connect-src 'self' ws://127.0.0.1:* ws://localhost:*; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'",
                },
            )

    return app
