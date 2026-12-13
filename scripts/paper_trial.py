"""Read-only combined PAPER observation. No broker, credentials or control requests."""

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import httpx

from btc_os import __version__

ROOT = Path(__file__).resolve().parents[1]
HOURS = 30


def select(row, fields):
    return {key: row.get(key) for key in fields.split()}


def read(client, path, params=None):
    try:
        response = client.get(path, params=params)
        response.raise_for_status()
        result = response.json()
        return result if isinstance(result, dict) else {}
    except (httpx.HTTPError, ValueError):
        return {}


def sample(client):
    state = read(client, "/api/state")
    health = state.get("system", {})
    policy = state.get("reference", {})
    if state and (
        health.get("environment_id") != "INTERNAL_PAPER"
        or health.get("live_enabled") is not False
        or health.get("version") != __version__
        or policy.get("strategy") != "multifactor"
    ):
        return {"status": "wrong_build_or_mode"}
    if not state:
        return {"status": "unreachable"}
    intel = read(client, "/api/intelligence")
    account = state["account"]
    active = (
        account["strategy_enabled"]
        and not account["kill_switch"]
        and health["database"]
        and health["reconciled"]
        and health["feed"].get("connected") is True
        and not health.get("risk_flags")
        and (state.get("quote") or {}).get("source") == "OKX_EEA_PUBLIC"
    )
    return {
        "status": "active" if active else "restricted",
        "health": select(health, "version run_id database reconciled risk_flags uptime_seconds"),
        "feed": select(
            health.get("feed", {}), "connected reconnects exceptions queue_lag_ms trade_count"
        ),
        "feed_age_seconds": state.get("feed_age_seconds"),
        "account": select(
            account, "quantity fees funding realized_pnl strategy_enabled kill_switch"
        ),
        "equity": state.get("equity"),
        "gate": policy.get("gate"),
        "decision": select(
            policy.get("last") or {},
            "at action signal factor_reason samples raw_target target adjusted_net coverage aligned",
        ),
        "intelligence": select(
            intel, "status asof_utc coverage inputs runtime_metrics extractions news_validation"
        ),
        "factors": [
            select(row, "expert availability effective_weight contribution")
            for row in (intel.get("signals") or {}).get("factors", [])
        ],
        "sources": [
            select(row, "source state errors successes") for row in intel.get("sources", [])
        ],
    }


def run(client, once=False):
    first = sample(client)
    if first["status"] in {"wrong_build_or_mode", "unreachable"}:
        raise SystemExit("Start R3.2 multifactor PAPER on port 8765 first.")
    if not once and (first["status"] != "active" or first["feed"].get("connected") is not True):
        raise SystemExit(
            "Check feed, reconciliation, Multifactor strategy and PAPER unlock in Overview."
        )
    folder = ROOT / ("PAPER_trial_" + datetime.now(UTC).strftime("%Y%m%d_%H%M%S_%fZ"))
    folder.mkdir()
    print("Read-only monitor. Closing it or finishing 30h leaves PAPER unchanged.", flush=True)
    print(folder, flush=True)
    start = datetime.now(UTC)
    duration = 0 if once else HOURS * 3600
    deadline = time.monotonic() + duration
    counts = {}
    current = first
    runs = set()
    intel_ready = 0
    with (folder / "samples.jsonl").open("w", encoding="utf8") as stream:
        while True:
            status = current["status"]
            counts[status] = counts.get(status, 0) + 1
            if run_id := current.get("health", {}).get("run_id"):
                runs.add(run_id)
            intel_ready += int(current.get("intelligence", {}).get("status") == "ready")
            current["utc"] = datetime.now(UTC).isoformat()
            print(json.dumps(current), file=stream, flush=True)
            left = max(0, deadline - time.monotonic())
            percent = 100 * (1 - left / duration) if duration else 100
            print(
                f"{percent:5.1f}% | {status} | {current.get('gate', '-')} | equity {current.get('equity', '-')} | {(current.get('decision') or {}).get('factor_reason') or '-'} | {left / 3600:.2f} h remaining",
                flush=True,
            )
            if not left or status == "wrong_build_or_mode":
                break
            time.sleep(min(300, left))
            current = sample(client)
    end = datetime.now(UTC)
    args = {"hours": HOURS, "until": end.isoformat()}
    compare = {}
    metrics = {}
    if status not in {"wrong_build_or_mode", "unreachable"}:
        compare = (
            read(client, "/api/paper/decisions", args | {"changes_only": "true"}).get("comparison")
            or {}
        )
        metrics = read(client, "/api/research", args)
    result = {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "samples": counts,
        "engine_runs": len(runs),
        "intelligence_ready_samples": intel_ready,
        "duration_complete": bool(not once and left == 0),
        "report_window_hours": HOURS,
        "target_estimates": compare,
        "paper": select(
            metrics,
            "status start end missing_minutes opening_contracts order_count one_contract_orders fees_by_origin reentries_120s fee_total funding_total realized_gross realized_after_costs sample_return benchmark_return observed_max_drawdown notional_turnover",
        ),
    }
    (folder / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    with ZipFile(folder.with_suffix(".zip"), "w", ZIP_DEFLATED) as archive:
        for name in ("summary.json", "samples.jsonl"):
            archive.write(folder / name, name)
    print("Report:", folder.with_suffix(".zip"))
    if not once and (
        not compare.get("intervals")
        or metrics.get("status") != "ready"
        or set(counts) != {"active"}
        or len(runs) != 1
        or intel_ready != sum(counts.values())
    ):
        print("Review required: restricted samples or incomplete data. No automatic PASS.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="Collect a single diagnostic sample")
    with httpx.Client(base_url="http://127.0.0.1:8765", timeout=30, trust_env=False) as local:
        run(local, parser.parse_args().once)
