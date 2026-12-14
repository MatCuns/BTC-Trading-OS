"""Small redacted evidence records, immutable trial checkpoints and rolling status."""

import json
import time
from collections import Counter
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from btc_os import __version__
from btc_os.config import Settings
from btc_os.demo_strategy import SIGNAL_SYMBOL, STOP, SYMBOL
from btc_os.domain import now
from btc_os.multifactor import MIN_COVERAGE, MIN_EDGE

HOUR = 3600
CHECKPOINTS = {30: "30h", 198: "30h_plus_7d"}
REQUIRED = (
    "rest",
    "private_ws",
    "local_feed",
    "gpu_full",
    "database",
    "fee_leverage",
    "demo_quote",
    "ollama_ready",
    "strategy_ready",
    "ollama_valid",
    "news_weight",
    "opening_fill",
    "verified_stop",
    "closing_fill",
    "private_order",
)
OPTIONAL = (
    "news_changes_target",
    "fred_ready",
    "macro_used",
    "cross_asset_used",
    "stop_fill",
    "partial_fill",
    "reconnect",
    "cancel",
    "stop_cleanup",
)


def atomic(path: Path, data: str) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(data, encoding="utf-8")
    for retry in range(5):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if retry == 4:
                raise
            time.sleep(0.05)


class Report:
    def __init__(self, root: Path, settings: Settings):
        self.start = time.monotonic()
        self.previous = self.start
        self.root = root
        self.folder = root / "demo" / (now().strftime("%Y%m%d_%H%M%SZ_") + uuid4().hex[:6])
        self.folder.mkdir(parents=True)
        self.count: Counter[str] = Counter()
        self.reasons: Counter[str] = Counter()
        self.errors: Counter[str] = Counter()
        self.factors: Counter[str] = Counter()
        self.completed: set[int] = set()
        self.last_score = ""
        self.initial: Decimal | None = None
        self.high: Decimal | None = None
        self.drawdown = Decimal(0)
        self.last_seen: dict[str, Any] = {}
        self.data: dict[str, Any] = {
            "version": __version__,
            "environment": "OKX_DEMO",
            "live_enabled": False,
            "instrument": SYMBOL,
            "signal_instrument": SIGNAL_SYMBOL,
            "started": now().isoformat(),
            "session": self.folder.name,
            "parameters": {
                "policy": "mf1",
                "target_cap": ".25",
                "stop": str(STOP),
                "min_coverage": MIN_COVERAGE,
                "min_net": MIN_EDGE,
                "edge_assumption_bp": 30,
                "window": [10, 60],
                **settings.model_dump(
                    mode="json",
                    include={
                        "max_leverage",
                        "trade_loss_budget",
                        "daily_loss",
                        "max_drawdown",
                        "slippage_bps",
                        "stale_seconds",
                        "intel_news_poll_seconds",
                    },
                ),
            },
        }

    def mark(self, name: str) -> None:
        self.count[name] += 1

    def portfolio(self, equity: Decimal) -> None:
        self.initial = self.initial or equity
        self.high = max(self.high or equity, equity)
        self.drawdown = max(self.drawdown, 1 - equity / self.high)
        self.data.update(
            equity=str(equity),
            equity_delta=str(equity - self.initial),
            drawdown_pct=round(float(self.drawdown) * 100, 4),
        )

    def observe(self, snap: dict[str, Any], audit: dict[str, Any]) -> None:
        self.data["decision"] = audit
        if self.last_score == audit["score_at"]:
            return
        if (
            self.last_score
            and (
                datetime.fromisoformat(audit["score_at"]) - datetime.fromisoformat(self.last_score)
            ).total_seconds()
            > 95
        ):
            self.mark("score_gap")
        self.last_score = audit["score_at"]
        self.reasons[audit["factor_reason"]] += 1
        self.factors.update(audit["contributions"].keys())
        self.mark("scores")
        if audit["samples"] == 60:
            self.mark("strategy_ready")
        if audit["contributions"].get("news"):
            self.mark("news_weight")
        if audit["news_changes_target"]:
            self.mark("news_changes_target")
        self.data["sources"] = {
            s["source"]: {k: s[k] for k in ("state", "successes", "errors", "updated_at")}
            for s in snap["sources"]
        }
        self.data["inputs"] = snap["inputs"]
        for k in ("macro", "cross_asset"):
            if k in audit["contributions"]:
                self.mark(k + "_used")
        if self.data["sources"].get("fred", {}).get("state") == "ready":
            self.mark("fred_ready")
        self.data["news_outcomes"] = {
            k: snap.get("news_validation", {}).get(k) for k in ("n", "status")
        }
        self.data["extractions"] = snap["extractions"]
        self.data["metrics"] = snap["runtime_metrics"]
        n = int(snap["extractions"]["valid"])
        if self.last_seen.get("valid", n) < n:
            self.mark("ollama_valid")
        self.last_seen["valid"] = n
        self.event(
            "decision",
            {
                "decision": audit,
                "sources": self.data["sources"],
                "extractions": snap["extractions"],
                "metrics": snap["runtime_metrics"],
            },
        )

    def event(self, kind: str, details: dict[str, Any]) -> None:
        with (self.folder / "events.jsonl").open("a", encoding="utf-8") as f:
            f.write(
                json.dumps({"utc": now().isoformat(), "kind": kind, **details}, allow_nan=False)
                + "\n"
            )

    def record(self, status: str, fault: str = "", *, end: bool = False) -> None:
        t = time.monotonic()
        elapsed = t - self.start
        if t - self.previous > 45:
            self.errors["monitor_gap"] += 1
        self.previous = t
        if fault:
            self.errors[fault] += 1
        self.mark("samples")
        gates = {
            name: "OBSERVED" if self.count[name] else "NOT_OBSERVED" for name in REQUIRED + OPTIONAL
        }
        unavailable = [
            k
            for k, s in self.data.get("sources", {}).items()
            if s["state"] in ("degraded", "unavailable")
        ]
        verdict = (
            "FAIL"
            if self.errors
            else "INCOMPLETE"
            if any(not self.count[k] for k in REQUIRED)
            or unavailable
            or self.data.get("reconciled") is False
            or self.data.get("ws") is False
            or self.data.get("pending")
            or self.data.get("kill")
            or self.count["cpu_offload"]
            or self.count["score_gap"]
            or (
                self.data.get("inputs", {}).get("fred") == "enabled"
                and not self.count["fred_ready"]
            )
            or self.count["ws_disconnects"]
            or self.count["uncertain_ack"]
            else "PASS"
        )
        self.data.update(
            status=status,
            fault=fault,
            updated=now().isoformat(),
            seconds=int(elapsed),
            progress=min(100, round(elapsed / (30 * HOUR) * 100, 2)),
            gates=gates,
            counts=dict(self.count),
            reasons=dict(self.reasons),
            factors=dict(self.factors),
            errors=dict(self.errors),
            degraded=unavailable,
            verdict=verdict if end or elapsed >= 30 * HOUR else "RUNNING",
        )
        if end and elapsed < 30 * HOUR and verdict != "FAIL":
            self.data["verdict"] = "INCOMPLETE"
        self.event(
            "heartbeat",
            {
                k: self.data.get(k)
                for k in (
                    "seconds",
                    "status",
                    "fault",
                    "position",
                    "position_details",
                    "reported_order_fee",
                    "reported_order_pnl",
                    "protection",
                    "equity",
                    "pending",
                    "ws",
                    "price",
                    "feed_age",
                    "reconciled",
                    "latency_ms",
                    "feed",
                    "model_gpu_pct",
                    "free_disk_mib",
                    "spread_bp",
                    "basis_bp",
                    "demo_price",
                    "run",
                    "kill",
                    "halt",
                )
            },
        )
        for limit, name in CHECKPOINTS.items():
            if elapsed >= limit * HOUR and limit not in self.completed:
                self.data[name] = self.data["verdict"]
                self.archive(name)
                self.completed.add(limit)
        if end:
            self.archive("stopped")
        atomic(self.root / "demo-status.json", json.dumps(self.data, allow_nan=False))

    def archive(self, name: str) -> None:
        path = self.folder / (name + ".zip")
        with ZipFile(path.with_suffix(".tmp"), "w", ZIP_DEFLATED) as z:
            z.writestr("summary.json", json.dumps(self.data, indent=2, allow_nan=False))
            z.write(self.folder / "events.jsonl", "events.jsonl")
        path.with_suffix(".tmp").replace(path)
