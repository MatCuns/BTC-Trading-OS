"""Measure the local Ollama model using a reproducible synthetic event corpus."""

import argparse
import asyncio
import json
from statistics import median, quantiles
from time import perf_counter
from typing import Any

import httpx

from btc_os.intel.sources import MODEL, OLLAMA_URL, extract

# Synthetic subjects match the Extraction schema but do not assume any trading outcome.
SAMPLES = (
    ("Fed policy statement", "The Federal Reserve kept the target rate unchanged.", "macro"),
    (
        "Quarterly GDP",
        "Real gross domestic product grew at an annual rate of 2.1 percent.",
        "macro",
    ),
    ("Payroll release", "Nonfarm payroll employment rose by 150,000 in May.", "macro"),
    ("Consumer prices", "The consumer price index rose 0.3 percent in June.", "macro"),
    ("ECB policy rates", "The deposit facility rate will remain at 2 percent.", "macro"),
    ("Central bank inflation", "The Bank of Japan revised its inflation forecast.", "macro"),
    (
        "Exchange outage",
        "Bitcoin withdrawals were paused after a signing service outage.",
        "security",
    ),
    (
        "Bridge incident",
        "The protocol confirmed unauthorized transfers from its Bitcoin bridge.",
        "security",
    ),
    (
        "Custodian attack",
        "A Bitcoin custodian reported theft from an operational wallet.",
        "security",
    ),
    ("Wallet release", "The vendor patched a bug that exposed wallet private keys.", "security"),
    (
        "Exchange investigation",
        "The regulator opened an investigation into the exchange.",
        "regulation",
    ),
    (
        "Digital assets ruling",
        "A court affirmed the licensing requirement for crypto brokers.",
        "regulation",
    ),
    (
        "Bitcoin fund approved",
        "The regulator approved the exchange listing of a spot Bitcoin fund.",
        "regulation",
    ),
    ("Crypto license", "The regulator granted a license for digital asset custody.", "regulation"),
    ("Spot BTC fund flows", "The fund reported $80 million in net subscriptions.", "flows"),
    ("Fund redemptions", "Bitcoin exchange-traded funds recorded net redemptions.", "flows"),
    ("Custody transfer", "The custodian received 300 BTC from a corporate treasury.", "flows"),
    ("Volatility jump", "Bitcoin fell 5 percent in a 30-minute interval.", "market"),
    ("Stablecoin quote", "The stablecoin traded below its intended dollar peg.", "market"),
    ("Derivatives snapshot", "Open interest in Bitcoin futures increased this week.", "market"),
)


async def active_model(client: httpx.AsyncClient) -> dict[str, Any]:
    response = await client.get(OLLAMA_URL + "/api/tags", timeout=5)
    response.raise_for_status()
    entry = next((row for row in response.json()["models"] if row["name"] == MODEL), None)
    if entry is None:
        raise ValueError(f"{MODEL} is not installed")
    return {
        "name": MODEL,
        "digest": entry["digest"],
        "quantization": entry.get("details", {}).get("quantization_level"),
    }


async def run(cpu_only: bool) -> dict[str, Any]:
    elapsed = []
    rate = []
    okay = hits = 0
    peak_vram = None
    async with httpx.AsyncClient(trust_env=False) as client:
        identity = await active_model(client)
        for headline, excerpt, expected in SAMPLES:
            start = perf_counter()
            try:
                result, stats = await extract(client, headline, excerpt, cpu_only=cpu_only)
            except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError):
                continue
            elapsed.append(perf_counter() - start)
            okay += 1
            hits += int(result.event_type == expected)
            if tokens := stats.get("eval_duration"):
                rate.append(stats.get("eval_count", 0) * 1_000_000_000 / tokens)
            try:
                reply = await client.get(OLLAMA_URL + "/api/ps", timeout=5)
                reply.raise_for_status()
                for model in reply.json()["models"]:
                    if model["name"] == MODEL and "size_vram" in model:
                        peak_vram = max(peak_vram or 0, model["size_vram"])
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                continue
    return {
        "model": identity,
        "samples": len(SAMPLES),
        "validated_json": okay,
        "type_accuracy": hits / okay if okay else None,
        "latency_seconds_mean": sum(elapsed) / len(elapsed) if elapsed else None,
        "latency_seconds_p50": median(elapsed) if elapsed else None,
        "latency_seconds_p95": quantiles(elapsed, n=20, method="inclusive")[-1]
        if len(elapsed) > 1
        else None,
        "mean_tokens_per_second": sum(rate) / len(rate) if rate else None,
        "highest_observed_allocated_vram_bytes": peak_vram,
        "cpu_only": cpu_only,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpu-only", action="store_true")
    args = parser.parse_args()
    try:
        report = asyncio.run(run(args.cpu_only))
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"benchmark": "unavailable", "reason": type(exc).__name__}))
        raise SystemExit(1) from None
    print(json.dumps(report, indent=2))
    if not report["validated_json"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
