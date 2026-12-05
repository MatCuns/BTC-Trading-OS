from datetime import UTC, datetime, timedelta

from btc_os import chart_history
from btc_os.chart_history import ChartHistory


async def test_chart_cache_loads_from_database_and_then_reads_incrementally(monkeypatch):
    stamp = datetime(2026, 12, 5, 18, 30, tzinfo=UTC)
    calls = []

    def query(instrument, source, start, end):
        calls.append((instrument, source, start, end))
        return [{"timestamp": (end - timedelta(seconds=2)).isoformat(), "price": "43000"}]

    chart = ChartHistory(query)
    monkeypatch.setattr(chart_history, "now", lambda: stamp)
    first = await chart.read("BTC", "OKX_EEA_PUBLIC")
    assert first["points"] and calls[0][3] - calls[0][2] == timedelta(minutes=61)
    await chart.read("BTC", "OKX_EEA_PUBLIC")
    assert len(calls) == 1
    stamp += timedelta(minutes=1)
    await chart.read("BTC", "OKX_EEA_PUBLIC")
    assert calls[-1][3] - calls[-1][2] == timedelta(minutes=2)
    result = await chart.read("FIXTURE", "SYNTHETIC_FIXTURE")
    assert len(result["points"]) == 1
    assert calls[-1][:2] == ("FIXTURE", "SYNTHETIC_FIXTURE")
