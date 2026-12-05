from datetime import UTC, datetime, timedelta

import pytest
from conftest import quote

from btc_os.intel.context import directional_scores
from btc_os.intel.models import Signal
from btc_os.intel.profile import MarketProfile, Minute, historical_slots


def test_slot_profile_queries_bounded_history_and_changes_without_restart():
    stamp = datetime(2026, 12, 4, 17, 7, tzinfo=UTC)
    calls = []

    def sample(current, starts, depth, asof):
        calls.append((tuple(starts), depth))
        recent = depth == 6
        return [
            Minute(start + timedelta(minutes=i), 10000 + i, 8 if recent else 1, 200, 30)
            for start in starts
            for i in range(1, depth + 1)
        ]

    service = MarketProfile(sample)
    current = quote(stamp=stamp).model_copy(update={"source": "OKX_EEA_PUBLIC"})
    decision = service.evaluate(stamp, current, -0.25)
    assert decision["status"] == "ready"
    assert decision["hour"] == 18
    assert decision["weekday"] == 5
    assert decision["matched_weeks"] >= 3
    assert decision["after_target"] == 0
    assert decision["changed"]
    assert "wide_spread" in decision["reasons"]
    assert len(calls[0][0]) <= 12
    later = stamp + timedelta(minutes=1)
    service.evaluate(later, current.model_copy(update={"timestamp": later}), 0)
    assert [length for _, length in calls] == [60, 6, 6]
    next_hour = stamp + timedelta(hours=1)
    decision = service.evaluate(next_hour, current.model_copy(update={"timestamp": next_hour}), 0)
    assert decision["hour"] == 19
    assert not decision["changed"]
    assert [length for _, length in calls] == [60, 6, 6, 60, 6]


def test_profile_preserves_local_weekday_and_hour_across_dst():
    recent = datetime(2026, 11, 6, 10, 5, tzinfo=UTC)
    matching = historical_slots(recent)
    assert matching
    assert all(prior.weekday() == 4 for prior in matching)
    assert {prior.hour for prior in matching} == {9, 10}


def test_missing_context_does_not_invent_a_baseline_or_change_the_shadow():
    stamp = datetime(2026, 12, 4, 17, 7, tzinfo=UTC)
    profile = MarketProfile(lambda *args: [])
    current = quote(stamp=stamp).model_copy(update={"source": "OKX_EEA_PUBLIC"})
    decision = profile.evaluate(stamp, current, 0.25)
    assert decision["status"] == "insufficient_history"
    assert decision["typical"] is None
    assert decision["after_target"] == 0.25
    assert not decision["changed"]


def test_directional_score_separates_net_and_factors_with_stale_input():
    stamp = datetime(2026, 12, 4, 17, 7, tzinfo=UTC)
    params = {
        "asof_utc": stamp,
        "expiry_utc": stamp + timedelta(minutes=1),
        "horizon": "1m",
        "availability": "real_time",
        "evidence_count": 1,
    }
    signals = [
        Signal(expert="news", score=0.8, quality=0.5, **params),
        Signal(expert="microstructure", score=-0.5, quality=1, **params),
        Signal(expert="cross_asset", score=1, quality=1, **(params | {"expiry_utc": stamp})),
    ]
    result = directional_scores(signals, stamp)
    assert result["long"] == pytest.approx(0.32)
    assert result["short"] == pytest.approx(0.30)
    assert result["net"] == pytest.approx(0.02)
    assert result["coverage"] == pytest.approx(0.25)
    assert result["factors"][2]["availability"] == "stale"
    assert result["factors"][2]["contribution"] is None
