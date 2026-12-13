from datetime import timedelta
from decimal import Decimal as D

import pytest
from conftest import quote

from btc_os.config import Settings
from btc_os.domain import now
from btc_os.intel.context import EXPERTS
from btc_os.intel.models import Signal
from btc_os.multifactor import multifactor_target, paired_targets

INST = "FIXTURE-BTC-LINEAR"


def snapshot(stamp, **scores):
    return {
        "status": "ready",
        "asof_utc": stamp.isoformat(),
        "shadow": {"instrument": INST},
        "experts": [
            Signal(
                expert=k,
                asof_utc=stamp,
                expiry_utc=stamp + timedelta(seconds=75),
                availability="real_time" if k in scores else "unavailable",
                horizon="1m",
                score=scores.get(k),
                quality=0.5,
                evidence_count=int(k in scores),
            ).model_dump(mode="json")
            for k in EXPERTS
        ],
    }


@pytest.mark.parametrize("side", [1, -1])
def test_news_can_change_entry_without_price_confirmation(side):
    t = now()
    raw = D(".25") * side

    def decide(**factors):
        return multifactor_target(raw, D(0), snapshot(t, **factors), INST, t)

    assert not decide(news=side)[0]
    assert not decide(microstructure=side * 0.2)[0]
    assert decide(microstructure=side * 0.2, news=side * 0.3)[0] == raw
    assert not decide(microstructure=side * 0.2, news=-side * 0.3)[0]
    assert not decide(news=side, cross_asset=side)[0]
    assert not decide(microstructure=side * 0.01, derivatives=side * 0.01)[0]
    assert decide(microstructure=side, derivatives=side)[0] == raw


@pytest.mark.parametrize(
    "case",
    ["missing", "future", "stale", "wrong", "expired", "invalid", "duplicate", "no_evidence"],
)
def test_inputs_fail_closed(case):
    t = now()
    snap = snapshot(t, microstructure=0.5, news=0.5)
    when = t
    if case == "missing":
        snap = {}
    if case == "future":
        when = t - timedelta(seconds=1)
    if case == "stale":
        when = t + timedelta(seconds=91)
    if case == "wrong":
        snap["shadow"]["instrument"] = "OTHER"
    if case == "expired":
        when = t + timedelta(seconds=75)
    if case == "invalid":
        snap["experts"][2]["score"] = float("nan")
    if case == "duplicate":
        snap["experts"][0] = snap["experts"][2]
    if case == "no_evidence":
        snap["experts"][2]["evidence_count"] = 0
    target, detail = multifactor_target(D(".25"), D(0), snap, INST, when)
    assert target == 0 and detail["factor_reason"] != "confirmed"


def test_reversal_and_weak_signal():
    t = now()
    snap = snapshot(t, derivatives=0.6, microstructure=0.5)
    assert multifactor_target(D(".25"), D(-1), snap, INST, t)[0] == 0
    assert multifactor_target(D(0), D(1), snap, INST, t)[0] == 0
    assert multifactor_target(D("-.25"), D(-1), snap, INST, t)[0] == 0
    weak = snapshot(t, derivatives=-0.1, microstructure=0.1)
    assert (
        multifactor_target(D(".25"), D(1), weak, INST, t)[1]["factor_reason"]
        == "hold_without_increase"
    )


def test_incompatible_flags():
    assert Settings(_env_file=None).paper_strategy == "reference"
    for enabled, cap in [(False, False), (True, True)]:
        with pytest.raises(ValueError, match="Multifactor"):
            Settings(
                _env_file=None,
                paper_strategy="multifactor",
                intel_enabled=enabled,
                intel_paper_filter_enabled=cap,
            )


async def test_combined_paper_open_hold_close_then_kill(engine):
    engine.settings = Settings(_env_file=None, intel_enabled=True, paper_strategy="multifactor")
    engine.factor_snapshot = lambda: snapshot(
        now() - timedelta(seconds=1), microstructure=0.5, news=0.5
    )
    await engine.controls(strategy=True)

    async def step(price):
        engine.last_strategy = now() - timedelta(seconds=61)
        await engine.tick(quote(str(price)))
        assert engine.reconciled

    for i in range(59):
        await step(65000 + i * 8)
    assert not engine.ledger.orders
    await step(65472)
    assert engine.ledger.account.quantity > 0
    saved = engine.store.saved.decisions[-1]
    assert saved["origin"] == "multifactor" and saved["reference"]["factor_reason"] == "confirmed"
    assert engine.snapshot()["reference"]["strategy"] == "multifactor"
    engine.factor_snapshot = lambda: snapshot(
        now() - timedelta(seconds=1), microstructure=0.01, news=0.01
    )
    qty = engine.ledger.account.quantity
    await step(65470)
    assert 0 < engine.ledger.account.quantity <= qty
    engine.factor_snapshot = lambda: snapshot(
        now() - timedelta(seconds=1), microstructure=-0.5, news=-0.5
    )
    await step(65480)
    assert engine.ledger.account.quantity == 0 and engine.ledger.orders[-1].reduce_only
    assert engine.store.saved.decisions[-1]["reference"]["factor_reason"] == "factors_opposed"
    await engine.controls(kill=True)
    engine.factor_snapshot = lambda: snapshot(
        now() - timedelta(seconds=1), microstructure=0.5, news=0.5
    )
    await step(65490)
    assert not engine.ledger.account.quantity and not engine.strategy.prices


def test_comparison_costs_no_lookahead_and_no_gap_returns():
    t = now()

    def row(minute, price):
        return dict(
            at=(t + timedelta(minutes=minute)).isoformat(),
            price=str(price),
            raw_target=".25",
            candidate="0",
            one_way_bp=7,
            session="s",
            instrument=INST,
            factor_reason="insufficient_agreement",
        )

    data = [row(0, 100), row(1, 101), row(3, 202), row(4, 202)]
    assert paired_targets(data[:1])["candidate"]["net_bp"] is None
    data[-1]["candidate"] = ".25"
    p = paired_targets(data)
    assert p["intervals"] == 2 and p["segments"] == 2 and p["different"] == 3
    assert p["raw_target"] == {"gross_bp": 25, "cost_bp": 7, "net_bp": 18}
    assert p["candidate"]["net_bp"] == 0
    data[1]["session"] = "another"
    assert paired_targets(data)["intervals"] == 1


def test_trial_report_simulated_clock_is_read_only_and_redacted(tmp_path, monkeypatch):
    import json
    from pathlib import Path
    from zipfile import ZipFile

    import httpx

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import paper_trial

    clock = [0]

    class Clock:
        @staticmethod
        def monotonic():
            return clock[0]

        @staticmethod
        def sleep(seconds):
            clock[0] += seconds

    monkeypatch.setattr(paper_trial, "time", Clock)
    monkeypatch.setattr(paper_trial, "ROOT", tmp_path)

    def mock(req):
        assert req.method == "GET"
        if req.url.path == "/api/state":
            if clock[0] == 300:
                return httpx.Response(503)
            result = dict(
                system=dict(
                    environment_id="INTERNAL_PAPER",
                    live_enabled=False,
                    version=paper_trial.__version__,
                    database=True,
                    reconciled=True,
                    feed=dict(connected=True),
                    run_id="sim",
                ),
                reference=dict(strategy="multifactor"),
                account=dict(strategy_enabled=True, kill_switch=False),
                quote={"source": "OKX_EEA_PUBLIC"},
            )
        elif req.url.path == "/api/intelligence":
            result = dict(status="ready", recent_news=["UNEXPECTED_PAYLOAD"])
        elif req.url.path == "/api/paper/decisions":
            result = dict(comparison=dict(intervals=10), rows=["UNEXPECTED_PAYLOAD"])
        else:
            assert req.url.path == "/api/research"
            result = dict(status="ready", fee_total=12, normalized_curve=["UNEXPECTED_PAYLOAD"])
        return httpx.Response(200, json=result)

    with httpx.Client(
        base_url="http://127.0.0.1:8765", transport=httpx.MockTransport(mock)
    ) as client:
        paper_trial.run(client)
    with ZipFile(next(tmp_path.glob("*.zip"))) as z:
        assert set(z.namelist()) == {"summary.json", "samples.jsonl"}
        assert all(b"UNEXPECTED_PAYLOAD" not in z.read(name) for name in z.namelist())
        report = json.loads(z.read("summary.json"))
        assert report["duration_complete"] and report["samples"] == {
            "active": 360,
            "unreachable": 1,
        }
        assert report["target_estimates"]["intervals"] == 10 and report["paper"]["fee_total"] == 12


async def test_partial_entry_cancelled_if_intelligence_disappears(engine):
    engine.settings = Settings(_env_file=None, intel_enabled=True, paper_strategy="multifactor")
    engine.factor_snapshot = lambda: snapshot(
        now() - timedelta(seconds=1), microstructure=0.5, derivatives=0.5
    )
    await engine.controls(strategy=True)
    for i in range(59):
        engine.strategy.target(D(65000 + i * 8))
    engine.last_strategy = now() - timedelta(seconds=61)
    await engine.tick(quote("65472", size="1"))
    assert engine.ledger.orders[-1].status == "PARTIAL"
    engine.factor_snapshot = lambda: {}
    await engine.tick(quote("65473"))
    assert engine.ledger.account.quantity == 1 and engine.ledger.orders[-1].status == "CANCELLED"
    assert engine.ledger.account.stop_price and engine.reconciled
