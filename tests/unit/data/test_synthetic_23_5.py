"""Tests for 23/5 synthetic intraday generation (`data/synthetic_source.py`)."""
from __future__ import annotations

from datetime import time

from tradinglab.data.synthetic_source import fetch_synthetic_data


def test_synthetic_intraday_generates_23_5_schedule_with_sunday_open_and_no_pause():
    candles = fetch_synthetic_data("AAPL", "15m")
    assert candles and len(candles) > 200

    sessions = {c.session for c in candles}
    assert sessions == {"regular", "extended"}

    # Must include Sunday >= 21:00 ET extended-hours bars (Monday trade_date).
    sunday_bars = [c for c in candles if c.date.weekday() == 6]
    assert sunday_bars, "expected Sunday 21:00–23:45 ET extended-hours bars"
    assert all(c.date.time() >= time(21, 0) for c in sunday_bars)
    assert all(c.session == "extended" for c in sunday_bars)

    # Must NEVER include Saturday bars or daily pause [20:00, 21:00) bars.
    assert not any(c.date.weekday() == 5 for c in candles)
    assert not any(time(20, 0) <= c.date.time() < time(21, 0) for c in candles)
    # Must NOT include Friday >= 21:00 (weekend closed).
    assert not any(
        c.date.weekday() == 4 and c.date.time() >= time(20, 0)
        for c in candles
    )
