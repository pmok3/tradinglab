"""Events render-descriptor builder tests.

Locks in:
* past dividends + earnings produce in-pane glyphs anchored by date
* forward-only earnings produce a right-edge badge (bar_index = -1)
* blind mode emits a relative tooltip ("T-N") not an absolute date
* splits produce GLYPH_SPLIT, specials produce GLYPH_SPECIAL_DIVIDEND
* events whose calendar day doesn't appear in the visible window are
  dropped (no spurious in-pane glyphs)
"""
from __future__ import annotations

import datetime as _dt
import math
from dataclasses import dataclass

from tradinglab.events.base import DividendRecord, EarningsRecord
from tradinglab.events.gating import EventsView, ForwardEarningsBadge
from tradinglab.events.render import (
    EVENT_MARKER_GLYPH,
    GLYPH_DIVIDEND,
    GLYPH_EARNINGS_FORWARD,
    GLYPH_EARNINGS_PAST,
    GLYPH_SPECIAL_DIVIDEND,
    GLYPH_SPLIT,
    build_event_glyphs,
)


@dataclass
class _Candle:
    """Minimal candle with a ``date`` attribute, as the renderer expects."""
    date: _dt.datetime


def _day(y: int, m: int, d: int) -> _dt.datetime:
    return _dt.datetime(y, m, d, tzinfo=_dt.timezone.utc)


def _ms(y: int, m: int, d: int) -> int:
    return int(_day(y, m, d).timestamp() * 1000)


def _candles_jan() -> list:
    return [_Candle(date=_day(2024, 1, i)) for i in range(2, 12)]


def test_event_marker_glyph_mapping_table():
    assert EVENT_MARKER_GLYPH == {
        "earnings_amc": "A",
        "earnings_bmo": "B",
        "dividend": "D",
    }


def test_past_earnings_anchors_to_matching_bar():
    candles = _candles_jan()
    view = EventsView(past_earnings=[
        EarningsRecord(ts=_ms(2024, 1, 5), symbol="X", when="AMC",
                       eps_estimate=1.0, eps_actual=1.1,
                       revenue_estimate=math.nan,
                       revenue_actual=math.nan,
                       source="test"),
    ])
    glyphs = build_event_glyphs(view, candles, blind=False)
    assert len(glyphs) == 1
    g = glyphs[0]
    assert g.glyph_kind == GLYPH_EARNINGS_PAST
    assert g.marker_glyph == "A"
    assert candles[g.bar_index].date.day == 5
    assert "EPS" in g.tooltip


def test_dividends_emit_correct_glyph_kinds():
    candles = _candles_jan()
    view = EventsView(past_dividends=[
        DividendRecord(ex_ts=_ms(2024, 1, 3), symbol="X",
                       amount=0.25, kind="cash", source="t"),
        DividendRecord(ex_ts=_ms(2024, 1, 7), symbol="X",
                       amount=2.00, kind="special", source="t"),
        DividendRecord(ex_ts=_ms(2024, 1, 9), symbol="X",
                       amount=0.0, kind="stock_split",
                       ratio_num=2, ratio_den=1, source="t"),
    ])
    glyphs = build_event_glyphs(view, candles, blind=False)
    by_kind = {g.glyph_kind: g for g in glyphs}
    assert GLYPH_DIVIDEND in by_kind
    assert GLYPH_SPECIAL_DIVIDEND in by_kind
    assert GLYPH_SPLIT in by_kind
    assert by_kind[GLYPH_DIVIDEND].marker_glyph == "D"
    assert by_kind[GLYPH_SPECIAL_DIVIDEND].marker_glyph == "D"
    assert by_kind[GLYPH_SPLIT].marker_glyph == "S"


def test_earnings_bmo_marker_glyph_is_b():
    candles = _candles_jan()
    view = EventsView(past_earnings=[
        EarningsRecord(ts=_ms(2024, 1, 6), symbol="X", when="BMO"),
    ])
    glyphs = build_event_glyphs(view, candles, blind=False)
    assert [g.marker_glyph for g in glyphs] == ["B"]


def test_event_outside_visible_window_is_dropped():
    candles = _candles_jan()
    view = EventsView(past_earnings=[
        # 2023-12-15 — earlier than any candle in the window.
        EarningsRecord(ts=_ms(2023, 12, 15), symbol="X", when="AMC"),
    ])
    glyphs = build_event_glyphs(view, candles, blind=False)
    assert glyphs == []


def test_forward_badge_in_blind_mode_uses_relative_tooltip():
    candles = _candles_jan()
    view = EventsView(forward_badges=[
        ForwardEarningsBadge(trading_days_until=4, when="BMO"),
    ])
    glyphs = build_event_glyphs(view, candles, blind=True)
    assert len(glyphs) == 1
    g = glyphs[0]
    assert g.bar_index == -1
    assert g.glyph_kind == GLYPH_EARNINGS_FORWARD
    assert "T-4" in g.tooltip
    # No absolute date leakage
    assert "2024" not in g.tooltip


def test_forward_in_pane_glyph_suppresses_right_edge_badge():
    candles = _candles_jan()
    # Forward earnings whose ts lands inside the visible window —
    # in-pane glyph wins, the right-edge badge is suppressed.
    view = EventsView(
        forward_earnings=[
            EarningsRecord(ts=_ms(2024, 1, 8), symbol="X",
                           when="AMC", eps_estimate=2.0),
        ],
        forward_badges=[
            ForwardEarningsBadge(trading_days_until=4, when="AMC"),
        ],
    )
    glyphs = build_event_glyphs(view, candles, blind=False)
    assert len(glyphs) == 1
    assert glyphs[0].bar_index >= 0
    assert glyphs[0].glyph_kind == GLYPH_EARNINGS_FORWARD
    assert glyphs[0].marker_glyph == "A"


def test_none_view_returns_empty():
    assert build_event_glyphs(None, _candles_jan()) == []


_MS_PER_DAY = 86_400_000


def test_day_index_map_matches_linear_scan():
    """Perf opt: the O(1) ``_build_day_index_map`` lookup must agree with the
    legacy O(bars) ``_bar_index_for_ts`` linear scan for every visible day AND
    for an off-window timestamp (-1)."""
    from tradinglab.events.render import _bar_index_for_ts, _build_day_index_map

    candles = _candles_jan()  # Jan 2..11 2024
    day_map = _build_day_index_map(candles)
    for i in range(2, 12):
        ts_ms = _ms(2024, 1, i)
        assert day_map.get(ts_ms // _MS_PER_DAY, -1) == _bar_index_for_ts(candles, ts_ms)
    off = _ms(2023, 12, 1)
    assert day_map.get(off // _MS_PER_DAY, -1) == _bar_index_for_ts(candles, off) == -1


def test_day_index_map_first_index_wins_on_duplicate_day():
    """Two candles on the same calendar day → map points at the FIRST (matches
    the linear scan's first-match semantics)."""
    from tradinglab.events.render import _build_day_index_map

    same_day = [
        _Candle(date=_dt.datetime(2024, 1, 5, 9, 30, tzinfo=_dt.timezone.utc)),
        _Candle(date=_dt.datetime(2024, 1, 5, 15, 0, tzinfo=_dt.timezone.utc)),
    ]
    m = _build_day_index_map(same_day)
    assert m[_ms(2024, 1, 5) // _MS_PER_DAY] == 0


def test_intraday_23_5_events_anchor_time_aware_bmo_amc_on_et_trade_date():
    """On a 23/5 intraday chart (Extended Hours ON), events for Monday Dec 7:
    * BMO earnings, dividends, splits, and untimed earnings anchor to the
      09:30 ET first regular-session bar (NOT Sunday 21:00 overnight).
    * AMC earnings anchor to the 16:00 ET post-close bar.
    """
    from tradinglab.core.timezones import get_et
    from tradinglab.models import Candle

    et = get_et()
    candles = [
        # Index 0: Sun 21:00 ET (Monday Dec 7 trade_date, overnight extended)
        Candle(_dt.datetime(2026, 12, 6, 21, 0, tzinfo=et), 100, 101, 99, 100, 100, "extended"),
        # Index 1: Mon 08:00 ET (pre-open extended)
        Candle(_dt.datetime(2026, 12, 7, 8, 0, tzinfo=et), 100, 101, 99, 100, 100, "extended"),
        # Index 2: Mon 09:30 ET (RTH open)
        Candle(_dt.datetime(2026, 12, 7, 9, 30, tzinfo=et), 101, 102, 100, 101, 1000, "regular"),
        # Index 3: Mon 15:55 ET (RTH close)
        Candle(_dt.datetime(2026, 12, 7, 15, 55, tzinfo=et), 102, 103, 101, 102, 1000, "regular"),
        # Index 4: Mon 16:00 ET (post-close AMC bar)
        Candle(_dt.datetime(2026, 12, 7, 16, 0, tzinfo=et), 105, 106, 104, 105, 500, "extended"),
        # Index 5: Mon 21:00 ET (Tuesday Dec 8 trade_date, overnight extended)
        Candle(_dt.datetime(2026, 12, 7, 21, 0, tzinfo=et), 106, 107, 105, 106, 200, "extended"),
    ]
    view = EventsView(
        past_dividends=[
            DividendRecord(ex_ts=_ms(2026, 12, 7), symbol="X", amount=0.5, kind="cash", source="t"),
            DividendRecord(ex_ts=_ms(2026, 12, 7), symbol="X", amount=0.0, kind="stock_split",
                           ratio_num=2, ratio_den=1, source="t"),
        ],
        past_earnings=[
            EarningsRecord(ts=_ms(2026, 12, 7), symbol="X", when="BMO",
                           eps_estimate=1.0, eps_actual=1.2, source="t"),
            EarningsRecord(ts=_ms(2026, 12, 7), symbol="X", when="AMC",
                           eps_estimate=1.0, eps_actual=1.3, source="t"),
            EarningsRecord(ts=_ms(2026, 12, 7), symbol="X", when="",
                           eps_estimate=1.0, eps_actual=1.1, source="t"),
            # Tuesday Dec 8 with only overnight bar loaded -> fallback to index 5
            EarningsRecord(ts=_ms(2026, 12, 8), symbol="X", when="BMO",
                           eps_estimate=1.0, eps_actual=1.4, source="t"),
        ],
    )
    glyphs = build_event_glyphs(view, candles, blind=False)
    assert len(glyphs) == 6
    # Cash div & split -> index 2 (09:30 ET)
    assert glyphs[0].bar_index == 2
    assert glyphs[1].bar_index == 2
    # BMO earnings -> index 2 (09:30 ET)
    assert glyphs[2].bar_index == 2
    # AMC earnings -> index 4 (16:00 ET)
    assert glyphs[3].bar_index == 4
    # Untimed earnings -> index 2 (09:30 ET)
    assert glyphs[4].bar_index == 2
    # Tuesday BMO with only Sun/Mon-21:00 overnight bar loaded -> fallback index 5
    assert glyphs[5].bar_index == 5


def test_intraday_rth_only_amc_falls_back_to_last_rth_bar():
    from tradinglab.core.timezones import get_et
    from tradinglab.models import Candle

    et = get_et()
    candles = [
        Candle(_dt.datetime(2026, 12, 7, 9, 30, tzinfo=et), 101, 102, 100, 101, 1000, "regular"),
        Candle(_dt.datetime(2026, 12, 7, 15, 55, tzinfo=et), 102, 103, 101, 102, 1000, "regular"),
    ]
    view = EventsView(past_earnings=[
        EarningsRecord(ts=_ms(2026, 12, 7), symbol="X", when="AMC",
                       eps_estimate=1.0, eps_actual=1.3, source="t"),
    ])
    glyphs = build_event_glyphs(view, candles, blind=False)
    assert len(glyphs) == 1
    assert glyphs[0].bar_index == 1  # last RTH bar (15:55 ET)


def test_negative_pre_1970_and_overflow_event_timestamps_do_not_crash():
    """Windows datetime.fromtimestamp raises OSError on negative epochs;
    pre-1970 or out-of-range event timestamps must be handled cleanly."""
    from tradinglab.core.timezones import get_et
    from tradinglab.models import Candle

    et = get_et()
    candles = [
        Candle(_dt.datetime(2026, 12, 7, 9, 30, tzinfo=et), 100, 101, 99, 100, 1000, "regular"),
    ]
    view = EventsView(
        past_dividends=[
            DividendRecord(ex_ts=-86_400_000, symbol="X", amount=0.25, kind="cash", source="t"),
            DividendRecord(ex_ts=10**19, symbol="X", amount=0.25, kind="cash", source="t"),
        ],
        past_earnings=[
            EarningsRecord(ts=-86_400_000, symbol="X", when="AMC",
                           eps_estimate=1.0, eps_actual=1.1, source="t"),
            EarningsRecord(ts=_ms(2026, 12, 7), symbol="X", when="BMO",
                           eps_estimate=1.0, eps_actual=1.2, source="t"),
        ],
    )
    glyphs = build_event_glyphs(view, candles, blind=False)
    assert len(glyphs) == 1
    assert glyphs[0].bar_index == 0


def test_intraday_timestamped_event_resolves_to_et_wall_date():
    """Intraday-timestamped events (ts_ms % MS_PER_DAY != 0) convert UTC to ET
    wall date rather than passing a datetime to to_et(epoch_seconds)."""
    from tradinglab.core.timezones import get_et
    from tradinglab.models import Candle

    et = get_et()
    candles = [
        Candle(_dt.datetime(2026, 12, 7, 9, 30, tzinfo=et), 100, 101, 99, 100, 1000, "regular"),
        Candle(_dt.datetime(2026, 12, 7, 16, 0, tzinfo=et), 102, 103, 101, 102, 500, "extended"),
    ]
    # Mon Dec 7 19:30 EST == Tue Dec 8 00:30 UTC (non-midnight UTC!) -> Mon Dec 7 ET!
    ev_ts_ms = int(_dt.datetime(2026, 12, 8, 0, 30, tzinfo=_dt.timezone.utc).timestamp() * 1000)
    view = EventsView(past_earnings=[
        EarningsRecord(ts=ev_ts_ms, symbol="X", when="AMC",
                       eps_estimate=1.0, eps_actual=1.5, source="t"),
    ])
    glyphs = build_event_glyphs(view, candles, blind=False)
    assert len(glyphs) == 1
    assert glyphs[0].bar_index == 1  # Mon 16:00 ET AMC anchor
