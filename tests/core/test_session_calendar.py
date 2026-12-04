"""Unit tests for :mod:`tradinglab.core.session_calendar`.

``session_calendar`` is the single source of truth for US-equity 23/5
trading-session boundaries (binary ``"regular"`` / ``"extended"``),
canonical 21:00 ET ``trade_date`` rollover, holiday-aware live market
state, and scheduling helpers:

* the ``09:30`` / ``16:00`` / ``20:00`` / ``21:00`` ET boundaries,
* :func:`classify_session` / :func:`classify_session_arr` (half-open
  binary ``"regular"`` vs ``"extended"``),
* clock-window predicates (:func:`is_pre_open_window`,
  :func:`is_post_close_window`, :func:`is_daily_pause`,
  :func:`is_legacy_premarket_window`),
* :func:`trade_date` + vectorized :func:`compute_et_bar_arrays` /
  :func:`trade_date_ints_from_epoch_s` / :func:`trade_date_ints_from_epoch_ns`,
* :func:`is_regular_session` (closed ``[09:30, 16:00]``) &
  :func:`is_active_23_5_bar` (23/5 bar membership excluding pause/weekend),
* :func:`market_state_now` (``"regular"`` / ``"extended"`` / ``"closed"``),
  :func:`is_market_open_now`, :func:`is_rth_now`, :func:`next_market_open`,
  and :func:`market_window`.
"""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from pathlib import Path

import numpy as np
import pytest

from tradinglab.core import market_holidays as mh
from tradinglab.core import session_calendar as sc

# 2025-05-12 is a Monday; 05-16 Friday; 05-17 Saturday; 05-18 Sunday; 05-19 Monday.
_MON = (2025, 5, 12)
_TUE = (2025, 5, 13)
_FRI = (2025, 5, 16)
_SAT = (2025, 5, 17)
_SUN = (2025, 5, 18)
_NEXT_MON = (2025, 5, 19)

# 2026-01-19 is MLK Day (Monday holiday); 2026-12-24 early close (13:00), 12-25 Christmas.
_SAMPLE_HOLIDAYS = mh.HolidayCalendar(
    closed_dates=frozenset({
        date(2026, 1, 19),
        date(2026, 4, 3),
        date(2026, 12, 25),
    }),
    early_closes={
        date(2026, 11, 27): time(13, 0),
        date(2026, 12, 24): time(13, 0),
    },
    fetched_at_utc="2026-12-04T00:00:00Z",
    source="test",
    years=(2026,),
)


@pytest.fixture(autouse=True)
def _isolate_holidays(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("TRADINGLAB_DATA_DIR", str(tmp_path))
    mh.reset_holiday_calendar()
    yield
    mh.reset_holiday_calendar()


# ---------------------------------------------------------------------------
# 1. Boundary constants — single source of truth
# ---------------------------------------------------------------------------
class TestBoundaryConstants:
    def test_minute_of_day_boundaries(self):
        assert sc.PRE_OPEN_MIN == 4 * 60          # 240
        assert sc.RTH_OPEN_MIN == 9 * 60 + 30     # 570
        assert sc.RTH_CLOSE_MIN == 16 * 60        # 960
        assert sc.POST_CLOSE_MIN == 20 * 60       # 1200
        assert sc.OVERNIGHT_OPEN_MIN == 21 * 60   # 1260
        assert sc.RTH_SPAN_MIN == 390
        assert sc.EXTENDED_SPAN_MIN == 23 * 60    # 1380

    def test_second_of_day_boundaries(self):
        assert sc.RTH_OPEN_SEC == 9 * 3600 + 30 * 60   # 34200
        assert sc.RTH_CLOSE_SEC == 16 * 3600           # 57600
        assert sc.POST_CLOSE_SEC == 20 * 3600          # 72000
        assert sc.OVERNIGHT_OPEN_SEC == 21 * 3600      # 75600

    def test_time_forms(self):
        assert sc.PRE_OPEN_TIME == time(4, 0)
        assert sc.RTH_OPEN_TIME == time(9, 30)
        assert sc.RTH_CLOSE_TIME == time(16, 0)
        assert sc.POST_CLOSE_TIME == time(20, 0)
        assert sc.OVERNIGHT_OPEN_TIME == time(21, 0)

    def test_label_and_state_tuples(self):
        assert sc.SESSION_LABELS == ("extended", "regular")
        assert sc.MARKET_STATES == ("regular", "extended", "closed")

    def test_derived_constants_are_internally_consistent(self):
        assert sc.RTH_OPEN_SEC == sc.RTH_OPEN_MIN * 60
        assert sc.RTH_CLOSE_SEC == sc.RTH_CLOSE_MIN * 60
        assert sc.POST_CLOSE_SEC == sc.POST_CLOSE_MIN * 60
        assert sc.OVERNIGHT_OPEN_SEC == sc.OVERNIGHT_OPEN_MIN * 60
        assert sc.RTH_SPAN_MIN == sc.RTH_CLOSE_MIN - sc.RTH_OPEN_MIN
        assert sc.RTH_OPEN_TIME == time(sc.RTH_OPEN_MIN // 60, sc.RTH_OPEN_MIN % 60)
        assert sc.RTH_CLOSE_TIME == time(sc.RTH_CLOSE_MIN // 60, sc.RTH_CLOSE_MIN % 60)


# ---------------------------------------------------------------------------
# 2. classify_session (half-open, binary) — regular / extended
# ---------------------------------------------------------------------------
class TestClassifySession:
    @pytest.mark.parametrize(
        "hour,minute,expected",
        [
            # Regular session is [09:30, 16:00).
            (9, 30, "regular"),
            (9, 29, "extended"),
            (10, 0, "regular"),
            (15, 59, "regular"),
            # Everything outside [09:30, 16:00) is binary "extended".
            (16, 0, "extended"),
            (16, 30, "extended"),
            (19, 59, "extended"),
            (20, 0, "extended"),
            (21, 0, "extended"),
            (23, 59, "extended"),
            (4, 0, "extended"),
            (3, 30, "extended"),
            (0, 0, "extended"),
        ],
    )
    def test_boundaries(self, hour, minute, expected):
        assert sc.classify_session(hour, minute) == expected


class TestClassifySessionArr:
    def test_bit_for_bit_identical_to_scalar_across_full_day(self):
        """The vectorized twin must match the scalar classifier for every
        (hour, minute) of a full day."""
        hours = np.repeat(np.arange(24), 60)
        minutes = np.tile(np.arange(60), 24)
        got = sc.classify_session_arr(hours, minutes)
        expected = [
            sc.classify_session(int(h), int(m))
            for h, m in zip(hours, minutes, strict=True)
        ]
        assert got == expected

    def test_returns_plain_python_str(self):
        got = sc.classify_session_arr(np.array([10]), np.array([0]))
        assert type(got[0]) is str  # not numpy.str_ (would break json.dumps)

    def test_labels_are_shared_objects(self):
        hours = np.repeat(np.arange(24), 60)
        minutes = np.tile(np.arange(60), 24)
        got = sc.classify_session_arr(hours, minutes)
        assert len({id(s) for s in got}) == 2
        assert set(got) == {"regular", "extended"}

    def test_empty_input(self):
        assert sc.classify_session_arr(
            np.array([], dtype=int), np.array([], dtype=int)
        ) == []


# ---------------------------------------------------------------------------
# 2b. Clock-window predicates (derived from ET time, not Candle.session)
# ---------------------------------------------------------------------------
class TestClockWindowPredicates:
    @pytest.mark.parametrize(
        "hour,minute,pre_open,post_close,pause,legacy_pre",
        [
            (0, 0, True, False, False, False),
            (3, 59, True, False, False, False),
            (4, 0, True, False, False, True),
            (9, 29, True, False, False, True),
            (9, 30, False, False, False, False),
            (15, 59, False, False, False, False),
            (16, 0, False, True, False, False),
            (19, 59, False, True, False, False),
            (20, 0, False, False, True, False),
            (20, 59, False, False, True, False),
            (21, 0, True, False, False, False),
            (23, 59, True, False, False, False),
        ],
    )
    def test_window_predicates(
        self, hour, minute, pre_open, post_close, pause, legacy_pre,
    ):
        assert sc.is_pre_open_window(hour, minute) is pre_open
        assert sc.is_post_close_window(hour, minute) is post_close
        assert sc.is_daily_pause(hour, minute) is pause
        assert sc.is_legacy_premarket_window(hour, minute) is legacy_pre


# ---------------------------------------------------------------------------
# 2c. Canonical trade_date (21:00 ET roll) — scalar & vectorized parity
# ---------------------------------------------------------------------------
class TestTradeDate:
    def test_rolls_at_2100_et(self):
        et = sc_et()
        assert et is not None
        # Sunday 20:59 ET stays Sunday; Sunday 21:00 ET rolls to Monday.
        assert sc.trade_date(datetime(*_SUN, 20, 59, tzinfo=et)) == date(*_SUN)
        assert sc.trade_date(datetime(*_SUN, 21, 0, tzinfo=et)) == date(*_NEXT_MON)
        assert sc.trade_date(datetime(*_SUN, 23, 59, tzinfo=et)) == date(*_NEXT_MON)
        # Monday 00:00..20:59 stays Monday; Monday 21:00 rolls to Tuesday.
        assert sc.trade_date(datetime(*_MON, 0, 0, tzinfo=et)) == date(*_MON)
        assert sc.trade_date(datetime(*_MON, 9, 30, tzinfo=et)) == date(*_MON)
        assert sc.trade_date(datetime(*_MON, 20, 59, tzinfo=et)) == date(*_MON)
        assert sc.trade_date(datetime(*_MON, 21, 0, tzinfo=et)) == date(*_TUE)

    def test_converts_utc_aware_to_et_before_rolling(self):
        # 2026-12-07 02:00 UTC == 2026-12-06 21:00 EST (Sunday evening) → Mon Dec 7
        dt_utc = datetime(2026, 12, 7, 2, 0, tzinfo=timezone.utc)
        assert sc.trade_date(dt_utc) == date(2026, 12, 7)
        # 2026-12-07 01:59 UTC == 2026-12-06 20:59 EST → Sun Dec 6
        dt_before = datetime(2026, 12, 7, 1, 59, tzinfo=timezone.utc)
        assert sc.trade_date(dt_before) == date(2026, 12, 6)
        # 2026-12-08 01:00 UTC == 2026-12-07 20:00 EST (Mon pause) → Mon Dec 7
        assert sc.trade_date(datetime(2026, 12, 8, 1, 0, tzinfo=timezone.utc)) == date(2026, 12, 7)
        # 2026-12-08 02:00 UTC == 2026-12-07 21:00 EST (Mon evening) → Tue Dec 8
        assert sc.trade_date(datetime(2026, 12, 8, 2, 0, tzinfo=timezone.utc)) == date(2026, 12, 8)

    def test_accepts_naive_datetime_and_plain_date(self):
        assert sc.trade_date(datetime(*_SUN, 21, 0)) == date(*_NEXT_MON)
        assert sc.trade_date(datetime(*_MON, 0, 0)) == date(*_MON)
        assert sc.trade_date(date(*_MON)) == date(*_MON)

    def test_vectorized_matches_scalar_across_dst_transitions(self):
        """Spring-forward (2026-03-08) and fall-back (2026-11-01) Sundays."""
        et = sc_et()
        assert et is not None
        # Build hourly UTC samples spanning both DST transition weekends.
        starts = [
            datetime(2026, 3, 7, 0, 0, tzinfo=timezone.utc),
            datetime(2026, 10, 31, 0, 0, tzinfo=timezone.utc),
            datetime(2026, 12, 6, 0, 0, tzinfo=timezone.utc),
        ]
        dts = [
            datetime.fromtimestamp(int(s.timestamp()) + h * 1800, tz=timezone.utc)
            for s in starts
            for h in range(96)  # 48h in 30m steps
        ]
        ts_s = np.array([int(d.timestamp()) for d in dts], dtype=np.int64)
        ts_ns = (ts_s * 1_000_000_000).astype("datetime64[ns]")

        arr = sc.compute_et_bar_arrays(ts_s)
        epoch_ord = date(1970, 1, 1).toordinal()

        expected_td = np.array(
            [sc.trade_date(d).toordinal() - epoch_ord for d in dts],
            dtype=np.int64,
        )
        expected_rth = np.array(
            [sc.is_regular_session(d.astimezone(et)) for d in dts],
            dtype=bool,
        )
        expected_235 = np.array(
            [sc.is_active_23_5_bar(d.astimezone(et)) for d in dts],
            dtype=bool,
        )

        np.testing.assert_array_equal(arr.trade_date_ints, expected_td)
        np.testing.assert_array_equal(sc.trade_date_ints_from_epoch_s(ts_s), expected_td)
        np.testing.assert_array_equal(sc.trade_date_ints_from_epoch_ns(ts_ns), expected_td)
        np.testing.assert_array_equal(arr.rth_mask, expected_rth)
        np.testing.assert_array_equal(arr.active_23_5_mask, expected_235)


# ---------------------------------------------------------------------------
# 3. is_regular_session & is_active_23_5_bar (bar-level closed endpoints)
# ---------------------------------------------------------------------------
class TestIsRegularSession:
    @pytest.mark.parametrize(
        "hm,expected",
        [
            ((9, 29), False),
            ((9, 30), True),    # inclusive open
            ((12, 0), True),
            ((15, 59), True),
            ((16, 0), True),    # inclusive CLOSE (differs from classify_session)
            ((16, 1), False),
            ((4, 0), False),
            ((19, 55), False),
        ],
    )
    def test_weekday_boundaries(self, hm, expected):
        dt = datetime(*_MON, hm[0], hm[1])
        assert sc.is_regular_session(dt) is expected

    def test_saturday_is_never_regular(self):
        assert sc.is_regular_session(datetime(*_SAT, 12, 0)) is False

    def test_sunday_is_never_regular(self):
        assert sc.is_regular_session(datetime(*_SUN, 12, 0)) is False

    def test_works_with_tz_aware_et_datetime(self):
        et = sc_et()
        if et is None:  # pragma: no cover - tzdata missing
            pytest.skip("tzdata unavailable")
        dt = datetime(*_MON, 9, 30, tzinfo=et)
        assert sc.is_regular_session(dt) is True


class TestIsActive235Bar:
    @pytest.mark.parametrize(
        "day_tuple,hm,expected",
        [
            (_SUN, (20, 59), False),  # weekend before Sunday open
            (_SUN, (21, 0), True),    # Sunday 21:00 ET opens Monday trade_date
            (_SUN, (23, 55), True),
            (_MON, (0, 0), True),
            (_MON, (4, 0), True),
            (_MON, (9, 30), True),
            (_MON, (16, 0), True),
            (_MON, (20, 0), True),    # inclusive close endpoint
            (_MON, (20, 1), False),   # daily maintenance pause
            (_MON, (20, 59), False),  # daily maintenance pause
            (_MON, (21, 0), True),    # opens Tuesday trade_date
            (_FRI, (20, 0), True),    # Friday week close endpoint
            (_FRI, (20, 1), False),   # weekend
            (_FRI, (21, 0), False),   # Friday evening is weekend (Sat trade_date)
            (_SAT, (12, 0), False),
            (_SAT, (21, 0), False),   # Saturday evening (Sun trade_date)
        ],
    )
    def test_23_5_bar_membership(self, day_tuple, hm, expected):
        dt = datetime(*day_tuple, hm[0], hm[1])
        assert sc.is_active_23_5_bar(dt) is expected

    def test_respects_explicit_holiday_calendar(self):
        # Sunday Jan 18 21:00 ET rolls into Mon Jan 19 (MLK holiday) -> False
        assert sc.is_active_23_5_bar(
            datetime(2026, 1, 18, 21, 0), holidays=_SAMPLE_HOLIDAYS,
        ) is False
        # Monday Jan 19 21:00 ET rolls into Tue Jan 20 (normal day) -> True
        assert sc.is_active_23_5_bar(
            datetime(2026, 1, 19, 21, 0), holidays=_SAMPLE_HOLIDAYS,
        ) is True


# ---------------------------------------------------------------------------
# 4. market_state_now, is_market_open_now, is_rth_now, next_market_open
# ---------------------------------------------------------------------------
class TestMarketStateAndScheduling:
    @pytest.mark.parametrize(
        "dt_tuple,expected",
        [
            ((2026, 12, 6, 20, 59), "closed"),     # Sun before 21:00
            ((2026, 12, 6, 21, 0), "extended"),    # Sun 21:00 Dec 6 launch!
            ((2026, 12, 7, 2, 0), "extended"),     # Mon overnight
            ((2026, 12, 7, 9, 29), "extended"),    # Mon pre-open
            ((2026, 12, 7, 9, 30), "regular"),     # Mon RTH open
            ((2026, 12, 7, 15, 59), "regular"),    # Mon RTH
            ((2026, 12, 7, 16, 0), "extended"),    # Mon post-close
            ((2026, 12, 7, 19, 59), "extended"),   # Mon post-close
            ((2026, 12, 7, 20, 0), "closed"),      # Mon 20:00 pause start
            ((2026, 12, 7, 20, 59), "closed"),     # Mon pause
            ((2026, 12, 7, 21, 0), "extended"),    # Mon 21:00 opens Tue
            ((2026, 12, 11, 19, 59), "extended"),  # Fri post-close
            ((2026, 12, 11, 20, 0), "closed"),     # Fri 20:00 week close
            ((2026, 12, 11, 21, 0), "closed"),     # Fri night closed
            ((2026, 12, 12, 12, 0), "closed"),     # Saturday closed
        ],
    )
    def test_market_state_23_5_week(self, dt_tuple, expected):
        et = sc_et()
        assert et is not None
        now = datetime(*dt_tuple, tzinfo=et)
        assert sc.market_state_now(now=now, holidays=_SAMPLE_HOLIDAYS) == expected

    def test_market_state_holidays_and_early_close(self):
        et = sc_et()
        assert et is not None
        # MLK holiday Mon 2026-01-19: Sun 21:00 closed, Mon 12:00 closed, Mon 21:00 opens Tue!
        assert sc.market_state_now(datetime(2026, 1, 18, 21, 0, tzinfo=et), holidays=_SAMPLE_HOLIDAYS) == "closed"
        assert sc.market_state_now(datetime(2026, 1, 19, 12, 0, tzinfo=et), holidays=_SAMPLE_HOLIDAYS) == "closed"
        assert sc.market_state_now(datetime(2026, 1, 19, 21, 0, tzinfo=et), holidays=_SAMPLE_HOLIDAYS) == "extended"
        # Good Friday 2026-04-03: Thu 21:00 closed, Fri closed
        assert sc.market_state_now(datetime(2026, 4, 2, 21, 0, tzinfo=et), holidays=_SAMPLE_HOLIDAYS) == "closed"
        assert sc.market_state_now(datetime(2026, 4, 3, 10, 0, tzinfo=et), holidays=_SAMPLE_HOLIDAYS) == "closed"
        # Early close Christmas Eve Thu 2026-12-24 (13:00 RTH close, 17:00 extended close)
        assert sc.market_state_now(datetime(2026, 12, 24, 12, 59, tzinfo=et), holidays=_SAMPLE_HOLIDAYS) == "regular"
        assert sc.market_state_now(datetime(2026, 12, 24, 13, 0, tzinfo=et), holidays=_SAMPLE_HOLIDAYS) == "extended"
        assert sc.market_state_now(datetime(2026, 12, 24, 16, 59, tzinfo=et), holidays=_SAMPLE_HOLIDAYS) == "extended"
        assert sc.market_state_now(datetime(2026, 12, 24, 17, 0, tzinfo=et), holidays=_SAMPLE_HOLIDAYS) == "closed"
        # Thu Dec 24 21:00 rolls into Dec 25 Christmas -> closed
        assert sc.market_state_now(datetime(2026, 12, 24, 21, 0, tzinfo=et), holidays=_SAMPLE_HOLIDAYS) == "closed"

    def test_is_market_open_now(self):
        et = sc_et()
        assert et is not None
        sun_2100 = datetime(2026, 12, 6, 21, 0, tzinfo=et)
        assert sc.is_market_open_now(False, now=sun_2100, holidays=_SAMPLE_HOLIDAYS) is False
        assert sc.is_market_open_now(True, now=sun_2100, holidays=_SAMPLE_HOLIDAYS) is True
        mon_pause = datetime(2026, 12, 7, 20, 30, tzinfo=et)
        assert sc.is_market_open_now(True, now=mon_pause, holidays=_SAMPLE_HOLIDAYS) is False

    def test_next_market_open_extended(self):
        et = sc_et()
        assert et is not None
        # Mon 20:15 pause -> Mon 21:00
        assert sc.next_market_open(
            datetime(2026, 12, 7, 20, 15, tzinfo=et),
            include_extended=True,
            holidays=_SAMPLE_HOLIDAYS,
        ) == datetime(2026, 12, 7, 21, 0, tzinfo=et)
        # Fri 20:05 -> Sun 21:00
        assert sc.next_market_open(
            datetime(2026, 12, 11, 20, 5, tzinfo=et),
            include_extended=True,
            holidays=_SAMPLE_HOLIDAYS,
        ) == datetime(2026, 12, 13, 21, 0, tzinfo=et)
        # Fri Jan 16 20:05 before Mon Jan 19 MLK holiday -> Mon Jan 19 21:00 (for Tue Jan 20)
        assert sc.next_market_open(
            datetime(2026, 1, 16, 20, 5, tzinfo=et),
            include_extended=True,
            holidays=_SAMPLE_HOLIDAYS,
        ) == datetime(2026, 1, 19, 21, 0, tzinfo=et)
        # Thu Dec 24 17:30 (early close, Dec 25 Christmas) -> Sun Dec 27 21:00 (for Mon Dec 28)
        assert sc.next_market_open(
            datetime(2026, 12, 24, 17, 30, tzinfo=et),
            include_extended=True,
            holidays=_SAMPLE_HOLIDAYS,
        ) == datetime(2026, 12, 27, 21, 0, tzinfo=et)

    def test_next_market_open_rth(self):
        et = sc_et()
        assert et is not None
        # Mon 08:00 -> Mon 09:30
        assert sc.next_market_open(
            datetime(2026, 12, 7, 8, 0, tzinfo=et),
            include_extended=False,
            holidays=_SAMPLE_HOLIDAYS,
        ) == datetime(2026, 12, 7, 9, 30, tzinfo=et)
        # Fri Jan 16 16:05 before Mon Jan 19 MLK holiday -> Tue Jan 20 09:30
        assert sc.next_market_open(
            datetime(2026, 1, 16, 16, 5, tzinfo=et),
            include_extended=False,
            holidays=_SAMPLE_HOLIDAYS,
        ) == datetime(2026, 1, 20, 9, 30, tzinfo=et)


class TestIsRthNow:
    @pytest.mark.parametrize(
        "hm,expected",
        [
            ((9, 29), False),
            ((9, 30), True),    # inclusive open
            ((13, 0), True),
            ((15, 59), True),
            ((16, 0), False),   # EXCLUSIVE close (half-open)
            ((6, 0), False),
            ((19, 0), False),
        ],
    )
    def test_injected_now_weekday(self, hm, expected):
        now = datetime(*_MON, hm[0], hm[1])
        assert sc.is_rth_now(now=now) is expected

    def test_injected_now_weekend_false(self):
        assert sc.is_rth_now(now=datetime(*_SAT, 13, 0)) is False
        assert sc.is_rth_now(now=datetime(*_SUN, 13, 0)) is False

    def test_holiday_daytime_is_not_rth(self):
        mh.set_holiday_calendar(_SAMPLE_HOLIDAYS)
        assert sc.is_rth_now(now=datetime(2026, 1, 19, 11, 0)) is False

    def test_missing_tzdata_returns_true_conservatively(self, monkeypatch):
        """now=None + ET unavailable ⇒ conservative True (poll at live
        cadence rather than silently downgrade to off-hours)."""
        from tradinglab.core import timezones as _tz
        monkeypatch.setattr(_tz, "ET", None)
        assert sc.is_rth_now() is True

    def test_default_now_reads_patched_stdlib_clock(self, monkeypatch):
        """now=None must resolve the clock at CALL time so delegating
        tests that patch ``datetime.datetime`` keep working."""
        from tradinglab.core import timezones as _tz
        et = _tz.get_et()
        if et is None:  # pragma: no cover - tzdata missing
            pytest.skip("tzdata unavailable")

        real = datetime

        class _FakeDT(real):
            @classmethod
            def now(cls, tz=None):
                fixed = real(*_MON, 13, 0, tzinfo=et)
                return fixed if tz is None else fixed.astimezone(tz)

        monkeypatch.setattr("datetime.datetime", _FakeDT)
        assert sc.is_rth_now() is True

    def test_default_now_returns_bool_without_error(self):
        assert isinstance(sc.is_rth_now(), bool)


# ---------------------------------------------------------------------------
# 5. market_window — open/close ET pair
# ---------------------------------------------------------------------------
class TestMarketWindow:
    def test_regular_hours(self):
        assert sc.market_window(include_extended=False) == (time(9, 30), time(16, 0))

    def test_extended_hours(self):
        assert sc.market_window(include_extended=True) == (time(21, 0), time(20, 0))


# ---------------------------------------------------------------------------
# 6. Intentional half-open vs closed difference at exactly 16:00
# ---------------------------------------------------------------------------
class TestClosedVsHalfOpenAtClose:
    def test_agree_everywhere_inside_rth_except_the_close_minute(self):
        """classify_session (half-open) and is_regular_session (closed) must
        agree for every RTH minute EXCEPT exactly 16:00, where the closed
        predicate says regular and the half-open classifier says extended.
        """
        disagreements = []
        for minutes in range(sc.RTH_OPEN_MIN, sc.RTH_CLOSE_MIN + 1):
            h, m = divmod(minutes, 60)
            classified_regular = sc.classify_session(h, m) == "regular"
            predicate_regular = sc.is_regular_session(datetime(*_MON, h, m))
            if classified_regular != predicate_regular:
                disagreements.append(minutes)
        assert disagreements == [sc.RTH_CLOSE_MIN]  # only 16:00

    def test_close_minute_specifics(self):
        assert sc.classify_session(16, 0) == "extended"
        assert sc.is_regular_session(datetime(*_MON, 16, 0)) is True


# ---------------------------------------------------------------------------
# 7. Adoption invariant — RTH boundary literals live only here
# ---------------------------------------------------------------------------
class TestAdoptionInvariant:
    """Mirrors the ``core.timezones`` adoption invariant (test_timezones.py):
    the RTH open/close boundaries must be defined in exactly ONE production
    module so a future edit can't reintroduce the drift Finding #1 retired.
    """

    _RTH_LITERALS = ("9*60+30", "9*3600+30*60")

    def test_rth_open_literals_only_in_session_calendar(self):
        src_root = Path(__file__).resolve().parents[2] / "src" / "tradinglab"
        allowed = src_root / "core" / "session_calendar.py"
        offenders: list[str] = []

        for path in sorted(src_root.rglob("*.py")):
            if path == allowed:
                continue
            rel = path.relative_to(src_root)
            for lineno, raw in enumerate(
                path.read_text(encoding="utf-8").splitlines(), start=1
            ):
                collapsed = "".join(raw.split())
                if any(lit in collapsed for lit in self._RTH_LITERALS):
                    offenders.append(f"{rel}:{lineno}: {raw.strip()}")

        assert offenders == [], (
            "RTH-open boundary literals must live only in "
            "core/session_calendar.py; found:\n" + "\n".join(offenders)
        )


def sc_et():
    from tradinglab.core.timezones import get_et
    return get_et()
