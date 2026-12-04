"""Tests for ``core.pairing.align_pair`` daily-vs-intraday alignment.

Regression focus: the compare-mode "today gap" bug. A primary ticker's
*synthesized* today daily bar carries the session-open time (e.g. 09:30 ET,
see ``data.today_upsample``), while the compare ticker's today bar is a
provider partial at midnight (its intraday wasn't cached, so no synth). With
exact-timestamp keying these two same-day bars landed in DIFFERENT slots,
producing a gap before today on the primary and a blank "tomorrow" on the
compare. ``align_pair`` now keys daily+ intervals on the calendar date.
Audit ``compare-daily-today-align``.
"""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

from tradinglab.core.pairing import align_pair, apply_pair_filter_and_align
from tradinglab.models import Candle

ET = ZoneInfo("America/New_York")


def _daily(day: dt.date, px: float, *, hour: int = 0, minute: int = 0,
           tz: ZoneInfo | None = ET) -> Candle:
    d = dt.datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz)
    return Candle(date=d, open=px, high=px + 1, low=px - 1, close=px + 0.5,
                  volume=1000)


def _intraday(day: dt.date, t: dt.time, px: float) -> Candle:
    d = dt.datetime(day.year, day.month, day.day, t.hour, t.minute, tzinfo=ET)
    return Candle(date=d, open=px, high=px + 0.5, low=px - 0.5, close=px + 0.2,
                  volume=500)


_TODAY = dt.date(2026, 6, 5)
_DAYS = [_TODAY - dt.timedelta(days=k) for k in range(4, 0, -1)]  # 4 prior days


# ---------------------------------------------------------------------------
# The core regression: synth-today (09:30) vs provider-today (midnight).
# ---------------------------------------------------------------------------

def test_daily_today_synth_aligns_with_midnight_provider():
    primary = [_daily(d, 100 + i) for i, d in enumerate(_DAYS)]
    primary.append(_daily(_TODAY, 105.0, hour=9, minute=30))  # synth @ open
    compare = [_daily(d, 200 + i) for i, d in enumerate(_DAYS)]
    compare.append(_daily(_TODAY, 206.0))  # provider partial @ midnight

    out_p, out_c = align_pair(primary, compare, interval="1d")

    # One slot per distinct calendar day — NOT one extra for the time skew.
    assert len(out_p) == len(out_c) == len(_DAYS) + 1
    # No gap anywhere: every day has a real bar on both sides.
    assert not any(c.is_gap for c in out_p)
    assert not any(c.is_gap for c in out_c)
    # Today is the last slot on both sides, both real.
    assert out_p[-1].close == 105.5
    assert out_c[-1].close == 206.5
    assert out_p[-1].date.date() == _TODAY
    assert out_c[-1].date.date() == _TODAY


def test_daily_today_gap_before_fix_signature_without_interval():
    """Back-compat: without ``interval`` the legacy exact-timestamp keying
    is preserved, so the 09:30-vs-midnight skew still splits into two slots.
    (Pins that the daily snap is gated on the interval argument.)"""
    primary = [_daily(d, 100 + i) for i, d in enumerate(_DAYS)]
    primary.append(_daily(_TODAY, 105.0, hour=9, minute=30))
    compare = [_daily(d, 200 + i) for i, d in enumerate(_DAYS)]
    compare.append(_daily(_TODAY, 206.0))

    out_p, out_c = align_pair(primary, compare)  # no interval

    assert len(out_p) == len(_DAYS) + 2  # the spurious extra today slot
    assert any(c.is_gap for c in out_p)
    assert any(c.is_gap for c in out_c)


def test_apply_pair_filter_and_align_threads_interval_1d():
    """End-to-end through the public entry point: 1d removes the skew gap."""
    primary = [_daily(d, 100 + i) for i, d in enumerate(_DAYS)]
    primary.append(_daily(_TODAY, 105.0, hour=9, minute=30))
    compare = [_daily(d, 200 + i) for i, d in enumerate(_DAYS)]
    compare.append(_daily(_TODAY, 206.0))

    out_p, out_c = apply_pair_filter_and_align(primary, compare, "1d", False)

    assert len(out_p) == len(out_c) == len(_DAYS) + 1
    assert not any(c.is_gap for c in out_p)
    assert not any(c.is_gap for c in out_c)


# ---------------------------------------------------------------------------
# Legitimate gaps (a genuinely missing day) must still be preserved.
# ---------------------------------------------------------------------------

def test_daily_missing_day_still_produces_gap():
    # Compare is missing the 2nd prior day (e.g. halted/no print).
    primary = [_daily(d, 100 + i) for i, d in enumerate(_DAYS)]
    compare = [_daily(d, 200 + i) for i, d in enumerate(_DAYS) if d != _DAYS[1]]

    out_p, out_c = align_pair(primary, compare, interval="1d")

    assert len(out_p) == len(out_c) == len(_DAYS)
    # The missing-day slot is a gap on the compare side only.
    gap_idx = [i for i, c in enumerate(out_c) if c.is_gap]
    assert gap_idx == [1]
    assert not out_p[1].is_gap
    # The gap borrows the real (primary) bar's date so the slot is keyed.
    assert out_c[1].date.date() == _DAYS[1]


def test_daily_aligned_real_bars_preserve_identity():
    primary = [_daily(d, 100 + i) for i, d in enumerate(_DAYS)]
    compare = [_daily(d, 200 + i) for i, d in enumerate(_DAYS)]

    out_p, out_c = align_pair(primary, compare, interval="1d")

    # Real bars are the SAME objects (streaming relies on this).
    for src, out in ((primary, out_p), (compare, out_c)):
        reals = [c for c in out if not c.is_gap]
        for orig, got in zip(src, reals, strict=False):
            assert got is orig


# ---------------------------------------------------------------------------
# Compare-mode "today drop" regression: a lagging side must NOT clip the
# other side's trailing bars (audit ``compare-today-drilldown-clip``).
# ---------------------------------------------------------------------------


def _intraday_session(day: dt.date, *, n: int = 6, px0: float = 100.0,
                      start: dt.time = dt.time(9, 30)) -> list[Candle]:
    out: list[Candle] = []
    t = dt.datetime(day.year, day.month, day.day, start.hour, start.minute, tzinfo=ET)
    px = px0
    for _ in range(n):
        out.append(Candle(date=t, open=px, high=px + 0.5, low=px - 0.5,
                          close=px + 0.2, volume=500))
        t += dt.timedelta(minutes=5)
        px += 0.1
    return out


def test_intraday_keeps_primary_today_when_compare_lags_a_day():
    """The reported bug: drilled into TODAY on 5m, toggle compare whose
    intraday cache still ends YESTERDAY. The aligned primary MUST keep
    today's bars — otherwise the index-based drill-down xlim points past the
    end of the now-shorter primary list and every candle vanishes. The
    compare side gets gap placeholders for today."""
    yest = _TODAY - dt.timedelta(days=1)
    primary = _intraday_session(yest, px0=100.0) + _intraday_session(_TODAY, px0=110.0)
    compare = _intraday_session(yest, px0=200.0)  # stale: no today bars

    out_p, out_c = align_pair(primary, compare, interval="5m")

    assert len(out_p) == len(out_c)
    # Every primary real bar survives (none clipped by the lagging compare).
    p_reals = [c for c in out_p if not c.is_gap]
    assert len(p_reals) == len(primary)
    today_p = [c for c in out_p if not c.is_gap and c.date.date() == _TODAY]
    assert len(today_p) == 6, "primary's today bars must survive alignment"
    # Today's slots are gaps on the (lagging) compare side.
    today_c = [c for c in out_c if c.date.date() == _TODAY]
    assert today_c and all(c.is_gap for c in today_c)
    # Real bars keep identity.
    assert today_p[0] is primary[6]


def test_intraday_keeps_compare_when_it_extends_past_primary():
    """Symmetric: a compare that extends FURTHER than primary keeps its
    trailing bars too (primary gets the gaps)."""
    yest = _TODAY - dt.timedelta(days=1)
    primary = _intraday_session(yest, px0=100.0)  # primary stale
    compare = _intraday_session(yest, px0=200.0) + _intraday_session(_TODAY, px0=210.0)

    out_p, out_c = align_pair(primary, compare, interval="5m")
    c_reals = [c for c in out_c if not c.is_gap]
    assert len(c_reals) == len(compare)
    today_c = [c for c in out_c if not c.is_gap and c.date.date() == _TODAY]
    assert len(today_c) == 6


def test_daily_keeps_primary_today_when_compare_lacks_today():
    """Daily analogue: the compare daily series lacks today; the primary's
    today daily bar must not be clipped (a gap fills the compare slot)."""
    primary = [_daily(d, 100 + i) for i, d in enumerate(_DAYS)]
    primary.append(_daily(_TODAY, 105.0, hour=9, minute=30))
    compare = [_daily(d, 200 + i) for i, d in enumerate(_DAYS)]  # no today

    out_p, out_c = align_pair(primary, compare, interval="1d")
    assert out_p[-1].date.date() == _TODAY
    assert not out_p[-1].is_gap
    assert out_c[-1].is_gap  # compare has no today bar → gap


def test_low_end_still_intersects_to_avoid_long_leading_gaps():
    """The LOW end keeps the intersection (lo_day = max of the two starts) so
    a short-history side doesn't force a long leading gap-run on the other —
    only the trailing (today) clip was relaxed."""
    primary = [_daily(d, 100 + i) for i, d in enumerate(_DAYS)]       # 4 days
    compare = [_daily(d, 200 + i) for i, d in enumerate(_DAYS[2:])]   # last 2 days
    out_p, out_c = align_pair(primary, compare, interval="1d")
    assert len(out_p) == len(out_c) == 2
    assert not any(c.is_gap for c in out_p + out_c)


def test_no_shared_day_returns_unaligned():
    """Overlap guard preserved: two series with no common calendar day are
    left unaligned (no giant all-gap lists)."""
    a = [_daily(_DAYS[0], 100.0)]
    b = [_daily(_TODAY + dt.timedelta(days=10), 200.0)]
    out_p, out_c = align_pair(a, b, interval="1d")
    assert len(out_p) == 1 and len(out_c) == 1
    assert not out_p[0].is_gap and not out_c[0].is_gap


def test_intraday_keys_on_exact_timestamp():
    # Same calendar day, different minute stamps must NOT collapse.
    primary = [_intraday(_TODAY, dt.time(9, 30), 100.0),
               _intraday(_TODAY, dt.time(9, 35), 100.5)]
    compare = [_intraday(_TODAY, dt.time(9, 30), 200.0),
               _intraday(_TODAY, dt.time(9, 40), 200.5)]  # 9:40, not 9:35

    out_p, out_c = align_pair(primary, compare, interval="5m")

    # 9:30 aligns; 9:35 (primary-only) and 9:40 (compare-only) are separate
    # slots with gaps — exactly the legacy behaviour.
    assert len(out_p) == len(out_c) == 3
    assert sum(c.is_gap for c in out_p) == 1
    assert sum(c.is_gap for c in out_c) == 1


def test_weekly_keys_on_calendar_date():
    """1wk is daily-class: keyed on the date so same-week anchors align."""
    mondays = [dt.date(2026, 5, 4), dt.date(2026, 5, 11), dt.date(2026, 5, 18)]
    primary = [_daily(d, 100 + i) for i, d in enumerate(mondays)]
    compare = [_daily(d, 200 + i) for i, d in enumerate(mondays)]

    out_p, out_c = align_pair(primary, compare, interval="1wk")

    assert len(out_p) == len(out_c) == 3
    assert not any(c.is_gap for c in out_p + out_c)


# ---------------------------------------------------------------------------
# Intraday gap tz-consistency (audit ``compare-intraday-gap-tz``).
# A gap placeholder inserted into a tz-AWARE intraday series (e.g. Alpaca's
# ET-localized bars) must ALSO be tz-aware — a naive gap in an aware series
# produces a mixed-tz list that later trips "can't compare offset-naive and
# offset-aware datetimes" in downstream timestamp math.
# ---------------------------------------------------------------------------

def test_intraday_gap_is_tz_aware_when_series_is_aware():
    # 9:30 aligns; primary has 9:35, compare has 9:40 → one gap per side.
    primary = [_intraday(_TODAY, dt.time(9, 30), 100.0),
               _intraday(_TODAY, dt.time(9, 35), 100.5)]
    compare = [_intraday(_TODAY, dt.time(9, 30), 200.0),
               _intraday(_TODAY, dt.time(9, 40), 200.5)]

    out_p, out_c = align_pair(primary, compare, interval="5m")

    # The gaps must be tz-aware (borrowed from the real bar on the other
    # side), so EVERY bar in each output list is tz-aware — no mixed tz.
    for out in (out_p, out_c):
        kinds = {(c.date.tzinfo is not None) for c in out}
        assert kinds == {True}, (
            f"aligned intraday output must be uniformly tz-aware; got {kinds}"
        )
    # The compare gap (primary's 9:35 slot) borrows the primary bar's ET date.
    gap_c = next(c for c in out_c if c.is_gap)
    assert gap_c.date.tzinfo is not None
    assert gap_c.date == primary[1].date  # exact borrowed timestamp


def test_intraday_gap_tz_consistency_survives_naive_inputs():
    """Symmetric guard: when BOTH sides are tz-naive the gaps stay naive
    (no accidental tz injection) — the fix only borrows the neighbouring
    real bar's tzinfo, whatever it is."""
    def _naive(t: dt.time, px: float) -> Candle:
        d = dt.datetime(_TODAY.year, _TODAY.month, _TODAY.day, t.hour, t.minute)
        return Candle(date=d, open=px, high=px + 0.5, low=px - 0.5,
                      close=px + 0.2, volume=500)

    primary = [_naive(dt.time(9, 30), 100.0), _naive(dt.time(9, 35), 100.5)]
    compare = [_naive(dt.time(9, 30), 200.0), _naive(dt.time(9, 40), 200.5)]
    out_p, out_c = align_pair(primary, compare, interval="5m")
    for out in (out_p, out_c):
        assert {(c.date.tzinfo is not None) for c in out} == {False}


# ---------------------------------------------------------------------------
# keep_window: retain viewed primary bars that predate the compare's start
# (audit ``compare-toggle-drilldown-preserve``). A drilled/panned view of an
# OLD window the compare doesn't cover must survive the low-end intersection.
# ---------------------------------------------------------------------------

def test_keep_window_retains_old_primary_bars_with_compare_gaps():
    old = dt.date(2021, 12, 16)
    recent = _TODAY
    # Primary has an OLD day + a recent day; compare has ONLY the recent day.
    primary = _intraday_session(old, px0=50.0) + _intraday_session(recent, px0=80.0)
    compare = _intraday_session(recent, px0=200.0)

    # Default: the old day is DROPPED (lo_day = max => recent).
    p_def, _ = align_pair(primary, compare, interval="5m")
    assert old not in {c.date.date() for c in p_def if not c.is_gap}

    # With keep_window covering the old day, its primary bars survive and the
    # compare side is gap-filled there.
    lo = dt.datetime(old.year, old.month, old.day, 9, 30, tzinfo=ET).timestamp()
    hi = dt.datetime(old.year, old.month, old.day, 16, 0, tzinfo=ET).timestamp()
    p_kw, c_kw = align_pair(primary, compare, interval="5m", keep_window=(lo, hi))
    assert len(p_kw) == len(c_kw)
    old_slots = [(pp, cc) for pp, cc in zip(p_kw, c_kw, strict=False)
                 if not pp.is_gap and pp.date.date() == old]
    assert old_slots, "keep_window must retain the old-day primary bars"
    assert all(cc.is_gap for _, cc in old_slots), "compare gap-filled in window"
    # Small aligned length — NOT a multi-year continuous gap run.
    assert len(p_kw) <= len(primary) + len(compare) + 2


def test_keep_window_none_is_legacy_behaviour():
    old = dt.date(2021, 12, 16)
    recent = _TODAY
    primary = _intraday_session(old, px0=50.0) + _intraday_session(recent, px0=80.0)
    compare = _intraday_session(recent, px0=200.0)
    a, b = align_pair(primary, compare, interval="5m")
    a2, b2 = align_pair(primary, compare, interval="5m", keep_window=None)
    assert [x.date for x in a] == [x.date for x in a2]
    assert [x.date for x in b] == [x.date for x in b2]


def test_keep_window_covered_window_adds_nothing():
    # When the window is already inside the intersection, keep_window is a no-op.
    primary = _intraday_session(_TODAY, px0=100.0)
    compare = _intraday_session(_TODAY, px0=200.0)
    lo = primary[0].date.timestamp()
    hi = primary[-1].date.timestamp()
    a, _ = align_pair(primary, compare, interval="5m")
    a2, _ = align_pair(primary, compare, interval="5m", keep_window=(lo, hi))
    assert len(a) == len(a2)


# ---------------------------------------------------------------------------
# 23/5 trade_date alignment (21:00 ET roll) & binary extended-hours filtering
# ---------------------------------------------------------------------------

def test_intraday_sunday_2100_aligns_with_monday_trade_date():
    """Sunday 2026-12-06 21:05 ET belongs to Monday 2026-12-07's trade_date.
    When primary has Sunday overnight bars and compare starts Monday 09:30 ET,
    both share Monday's trade_date — Sunday's bar must be kept (with a compare
    gap) instead of clipped out by calendar-date lo_day."""
    sun_2105 = Candle(
        date=dt.datetime(2026, 12, 6, 21, 5, tzinfo=ET),
        open=100.0, high=101.0, low=99.5, close=100.5,
        volume=200, session="extended",
    )
    mon_0930_p = Candle(
        date=dt.datetime(2026, 12, 7, 9, 30, tzinfo=ET),
        open=101.0, high=102.0, low=100.5, close=101.5,
        volume=1000, session="regular",
    )
    mon_0930_c = Candle(
        date=dt.datetime(2026, 12, 7, 9, 30, tzinfo=ET),
        open=200.0, high=201.0, low=199.5, close=200.5,
        volume=2000, session="regular",
    )
    out_p, out_c = align_pair([sun_2105, mon_0930_p], [mon_0930_c], interval="5m")
    assert len(out_p) == len(out_c) == 2
    assert out_p[0] is sun_2105
    assert out_c[0].is_gap
    assert out_p[1] is mon_0930_p
    assert out_c[1] is mon_0930_c


def test_apply_pair_filter_uses_binary_extended_session():
    ext_p = Candle(
        date=dt.datetime(2026, 12, 6, 21, 5, tzinfo=ET),
        open=100.0, high=101.0, low=99.5, close=100.5,
        volume=200, session="extended",
    )
    reg_p = _intraday(dt.date(2026, 12, 7), dt.time(9, 30), 101.0)
    ext_c = Candle(
        date=dt.datetime(2026, 12, 6, 21, 5, tzinfo=ET),
        open=200.0, high=201.0, low=199.5, close=200.5,
        volume=200, session="extended",
    )
    reg_c = _intraday(dt.date(2026, 12, 7), dt.time(9, 30), 201.0)

    p_on, c_on = apply_pair_filter_and_align([ext_p, reg_p], [ext_c, reg_c], "5m", True)
    assert len(p_on) == 2 and len(c_on) == 2
    p_off, c_off = apply_pair_filter_and_align([ext_p, reg_p], [ext_c, reg_c], "5m", False)
    assert len(p_off) == 1 and p_off[0] is reg_p
    assert len(c_off) == 1 and c_off[0] is reg_c



