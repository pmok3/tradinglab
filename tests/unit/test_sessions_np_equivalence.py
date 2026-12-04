"""Phase 2b equivalence: session helpers — candle vs Bars-view paths."""

from __future__ import annotations

import datetime as dt
import random
from typing import List

import numpy as np
import pytest

from tradinglab.core.bars import Bars
from tradinglab.indicators.sessions import (
    is_intraday,
    is_intraday_np,
    session_filter_mask_np,
    session_filter_predicate,
    session_groups,
    session_groups_np,
    tod_key,
    tod_key_np,
)
from tradinglab.models import Candle


def _intraday_candles(
    days: int = 3, per_day: int = 78, seed: int = 7, *, tz_aware: bool = False,
) -> list[Candle]:
    from tradinglab.core.timezones import get_et

    rng = random.Random(seed)
    tz = get_et() if tz_aware else None
    out: list[Candle] = []
    # Start Monday 2024-01-08; include prior evening 21:00 (overnight),
    # 04:30 (legacy pre-market), 09:30+ (regular), and 16:30 (post-close).
    base_day = dt.date(2024, 1, 8)
    for d in range(days):
        day = base_day + dt.timedelta(days=d)
        prev_day = day - dt.timedelta(days=1)
        # Overnight bars belonging to `day`'s trade_date (21:00, 21:05)
        for i in range(2):
            t = dt.datetime.combine(prev_day, dt.time(21, 0), tzinfo=tz) + dt.timedelta(minutes=5 * i)
            out.append(Candle(
                date=t, open=100.0, high=100.5, low=99.5, close=100.1,
                volume=rng.randint(50, 200), session="extended",
            ))
        # Legacy pre-market bars [04:00, 09:30)
        for i in range(3):
            t = dt.datetime.combine(day, dt.time(8, 0), tzinfo=tz) + dt.timedelta(minutes=5 * i)
            out.append(Candle(
                date=t, open=100.0, high=100.5, low=99.5, close=100.1,
                volume=rng.randint(100, 500), session="extended",
            ))
        # Regular bars [09:30, 16:00)
        for i in range(min(per_day, 78)):
            t = dt.datetime.combine(day, dt.time(9, 30), tzinfo=tz) + dt.timedelta(minutes=5 * i)
            out.append(Candle(
                date=t, open=100.0, high=100.5, low=99.5, close=100.1,
                volume=rng.randint(100, 1000), session="regular",
            ))
        # Post-close bars [16:00, 20:00)
        for i in range(3):
            t = dt.datetime.combine(day, dt.time(16, 30), tzinfo=tz) + dt.timedelta(minutes=5 * i)
            out.append(Candle(
                date=t, open=100.0, high=100.5, low=99.5, close=100.1,
                volume=rng.randint(100, 500), session="extended",
            ))
    return out


def _daily_candles(n: int = 50) -> list[Candle]:
    out: list[Candle] = []
    base = dt.datetime(2023, 1, 3)
    for i in range(n):
        out.append(Candle(
            date=base + dt.timedelta(days=i),
            open=100.0, high=101.0, low=99.0, close=100.5,
            volume=10_000, session="regular",
        ))
    return out


@pytest.mark.parametrize("tz_aware", [False, True])
@pytest.mark.parametrize("regular_only", [True, False])
def test_session_groups_np_matches_candle(tz_aware, regular_only):
    candles = _intraday_candles(days=3, per_day=10, tz_aware=tz_aware)
    bars = Bars.from_candles(candles)
    py_groups = session_groups(candles, regular_only=regular_only)
    np_groups = session_groups_np(bars, regular_only=regular_only)
    # 3 trade dates (21:00 prior evening merges into each day's group — NOT 6!)
    assert len(py_groups) == 3
    assert len(py_groups) == len(np_groups)
    for a, b in zip(py_groups, np_groups, strict=False):
        np.testing.assert_array_equal(np.asarray(a, dtype=np.int64), b)


def test_session_groups_np_empty():
    assert session_groups_np(Bars.from_candles([])) == []


@pytest.mark.parametrize("candles_factory", [_intraday_candles, _daily_candles])
def test_is_intraday_np_matches_candle(candles_factory):
    candles = candles_factory()
    bars = Bars.from_candles(candles)
    assert is_intraday(candles) == is_intraday_np(bars)


def test_is_intraday_np_empty_and_short():
    assert is_intraday_np(Bars.from_candles([])) is False
    assert is_intraday_np(Bars.from_candles(_intraday_candles()[:1])) is False


@pytest.mark.parametrize("tz_aware", [False, True])
@pytest.mark.parametrize("mode", ["regular_only", "regular_plus_premarket", "extended", "weird_unknown"])
def test_session_filter_mask_np_matches_predicate(tz_aware, mode):
    candles = _intraday_candles(days=2, per_day=6, tz_aware=tz_aware)
    bars = Bars.from_candles(candles)
    pred = session_filter_predicate(mode)
    expected = np.array([pred(c) for c in candles], dtype=bool)
    actual = session_filter_mask_np(bars, mode)
    np.testing.assert_array_equal(actual, expected)
    if mode == "regular_plus_premarket":
        # Per day: 2 overnight (excluded) + 3 pre-market [04:00,09:30) (included)
        # + 6 regular (included) + 3 post-close (excluded) = 9 per day.
        assert int(actual.sum()) == 2 * 9


@pytest.mark.parametrize("tz_aware", [False, True])
def test_tod_key_np_matches_tuple(tz_aware):
    candles = _intraday_candles(days=2, per_day=6, tz_aware=tz_aware)
    bars = Bars.from_candles(candles)
    keys_np = tod_key_np(bars)
    for i, c in enumerate(candles):
        h, m = tod_key(c)  # type: ignore[misc]
        assert keys_np[i] == h * 60 + m
