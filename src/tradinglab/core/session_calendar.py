"""Single source of truth for US-equity 23/5 trading-session rules.

Consolidates all US-equity market-hours boundaries, binary session bar
classification (``"regular"`` / ``"extended"``), canonical 21:00 ET
``trade_date`` rollover (both scalar and DST-safe vectorized NumPy),
holiday-aware live market state, and next-open scheduling.

23/5 U.S. Equity Schedule (Eastern Time, effective Dec 6, 2026)
-------------------------------------------------------------
* **Trading week**: Sunday 21:00 ET through Friday 20:00 ET.
* **Daily maintenance pause & trade-date roll**: 20:00–21:00 ET (closed).
  Executions at or after 21:00 ET belong to the **next** calendar day's
  ``trade_date`` (e.g., Sunday 21:00–23:59 ET is Monday's ``trade_date``).
* **Regular trading hours (RTH)**: Mon–Fri 09:30–16:00 ET (13:00 ET on
  exchange early-close days).
* **Extended hours**: Binary ``"extended"`` label covering both pre-open
  (21:00–09:30 ET across midnight) and post-close (16:00–20:00 ET).

Two deliberately distinct RTH predicates share the same constants:

* :func:`classify_session` / :func:`classify_session_arr` — **half-open**
  ``[09:30, 16:00)`` bar tagging (a ``16:00`` bar is ``"extended"``).
* :func:`is_regular_session` — **closed** ``[09:30, 16:00]`` trading-engine
  RTH membership (a ``16:00`` bar still counts as regular).
* :func:`is_rth_now` / :func:`market_state_now` — **half-open** live
  wall-clock checks (holiday-aware via :mod:`core.market_holidays`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:  # pragma: no cover - typing only
    import numpy as np

    from .market_holidays import HolidayCalendar

# ---------------------------------------------------------------------------
# Boundary constants (US equities, Eastern time). Single definition of all
# session edges; every consumer imports from here.
# ---------------------------------------------------------------------------

#: Minute-of-day (ET) boundaries.
PRE_OPEN_MIN: int = 4 * 60          # 240  (04:00 ET — legacy pre-market window)
RTH_OPEN_MIN: int = 9 * 60 + 30     # 570  (09:30 ET)
RTH_CLOSE_MIN: int = 16 * 60        # 960  (16:00 ET)
POST_CLOSE_MIN: int = 20 * 60       # 1200 (20:00 ET — daily pause start)
OVERNIGHT_OPEN_MIN: int = 21 * 60   # 1260 (21:00 ET — daily pause end & trade-date roll)

#: Session spans in minutes.
RTH_SPAN_MIN: int = RTH_CLOSE_MIN - RTH_OPEN_MIN  # 390
EXTENDED_SPAN_MIN: int = 23 * 60                  # 1380 (21:00–20:00)

#: Second-of-day (ET) boundaries — consumed by vectorized kernels.
RTH_OPEN_SEC: int = RTH_OPEN_MIN * 60            # 34200
RTH_CLOSE_SEC: int = RTH_CLOSE_MIN * 60          # 57600
POST_CLOSE_SEC: int = POST_CLOSE_MIN * 60        # 72000
OVERNIGHT_OPEN_SEC: int = OVERNIGHT_OPEN_MIN * 60  # 75600

#: :class:`datetime.time` forms — consumed by wall-clock schedulers.
PRE_OPEN_TIME: time = time(4, 0)
RTH_OPEN_TIME: time = time(9, 30)
RTH_CLOSE_TIME: time = time(16, 0)
POST_CLOSE_TIME: time = time(20, 0)
OVERNIGHT_OPEN_TIME: time = time(21, 0)

SESSION_LABELS: tuple[str, str] = ("extended", "regular")
MARKET_STATES: tuple[str, str, str] = ("regular", "extended", "closed")
MarketState = Literal["regular", "extended", "closed"]

_SECONDS_PER_DAY: int = 86_400
# 1970-01-01 was a Thursday (Python weekday == 3).
_EPOCH_WEEKDAY_OFFSET: int = 3
_EARLY_EXTENDED_AFTER_CLOSE_HOURS: int = 4


# ---------------------------------------------------------------------------
# Internal ET conversion & holiday lookup helpers
# ---------------------------------------------------------------------------
def _to_et_wall(dt: datetime) -> datetime:
    """Convert tz-aware ``dt`` to US Eastern; leave naive ``dt`` as ET wall clock."""
    if dt.tzinfo is None:
        return dt
    from .timezones import get_et

    et = get_et()
    if et is not None:
        return dt.astimezone(et)
    # Conservative tzdata-less fallback (EST = UTC-5).
    return (dt.astimezone(timezone.utc) - timedelta(hours=5)).replace(tzinfo=None)


def _resolve_holidays(holidays: HolidayCalendar | None) -> HolidayCalendar:
    if holidays is not None:
        return holidays
    from .market_holidays import get_holiday_calendar

    return get_holiday_calendar()


# ---------------------------------------------------------------------------
# Bar-tagging classifier (half-open, binary) — regular / extended
# ---------------------------------------------------------------------------
def classify_session(hour: int, minute: int) -> str:
    """Classify an ET wall-clock time into binary ``"regular"`` or ``"extended"``.

    Half-open interval: regular is ``[09:30, 16:00)``; all other wall-clock
    times (overnight 21:00–04:00, pre-open 04:00–09:30, post-close
    16:00–20:00, pause) return ``"extended"``. Contrast
    :func:`is_regular_session`, which is closed at 16:00.
    """
    minutes = hour * 60 + minute
    if RTH_OPEN_MIN <= minutes < RTH_CLOSE_MIN:
        return "regular"
    return "extended"


def classify_session_arr(hours, minutes) -> list[str]:
    """Vectorized :func:`classify_session` over numpy hour + minute arrays.

    Returns a ``list[str]`` **bit-for-bit identical** to calling
    :func:`classify_session` element-by-element, reusing two shared Python
    ``str`` objects (``"extended"`` and ``"regular"``).
    """
    import numpy as np

    total = np.asarray(hours, dtype=np.int32) * 60 + np.asarray(minutes, dtype=np.int32)
    codes = ((total >= RTH_OPEN_MIN) & (total < RTH_CLOSE_MIN)).astype(np.int8)
    return [SESSION_LABELS[c] for c in codes.tolist()]


# ---------------------------------------------------------------------------
# Clock-window predicates (derived from ET time, not Candle.session)
# ---------------------------------------------------------------------------
def is_pre_open_window(hour: int, minute: int) -> bool:
    """True for ET wall times in the 23/5 pre-open window ``[21:00, 09:30)``."""
    minutes = hour * 60 + minute
    return minutes >= OVERNIGHT_OPEN_MIN or minutes < RTH_OPEN_MIN


def is_post_close_window(hour: int, minute: int) -> bool:
    """True for ET wall times in the post-close window ``[16:00, 20:00)``."""
    minutes = hour * 60 + minute
    return RTH_CLOSE_MIN <= minutes < POST_CLOSE_MIN


def is_daily_pause(hour: int, minute: int) -> bool:
    """True for ET wall times in the 1-hour daily pause ``[20:00, 21:00)``."""
    minutes = hour * 60 + minute
    return POST_CLOSE_MIN <= minutes < OVERNIGHT_OPEN_MIN


def is_legacy_premarket_window(hour: int, minute: int) -> bool:
    """True for ET wall times in ``[04:00, 09:30)`` (RVOL/ATR ``regular_plus_premarket``)."""
    minutes = hour * 60 + minute
    return PRE_OPEN_MIN <= minutes < RTH_OPEN_MIN


# ---------------------------------------------------------------------------
# Canonical trade_date (21:00 ET roll) — scalar & vectorized
# ---------------------------------------------------------------------------
def is_trading_day(
    day: date,
    *,
    holidays: HolidayCalendar | None = None,
) -> bool:
    """True iff ``day`` is a Mon–Fri non-holiday U.S. equity trading day."""
    if day.weekday() >= 5:
        return False
    cal = _resolve_holidays(holidays)
    return not cal.is_holiday(day)


def next_trading_day(
    day: date,
    *,
    holidays: HolidayCalendar | None = None,
) -> date:
    """Return the first U.S. equity trading day strictly after ``day``."""
    cal = _resolve_holidays(holidays)
    cur = day + timedelta(days=1)
    while cur.weekday() >= 5 or cal.is_holiday(cur):
        cur += timedelta(days=1)
    return cur


def trade_date(dt: datetime | date) -> date:
    """Return the canonical Exchange/SIP trade date for ``dt`` (21:00 ET roll).

    * Plain :class:`datetime.date` (not ``datetime``) is returned unchanged.
    * Tz-aware ``datetime`` is converted to US Eastern first; naive
      ``datetime`` is treated as ET wall clock.
    * Wall times at or after ``21:00 ET`` belong to the next calendar day's
      trade date (e.g., Sunday 21:00 ET → Monday; Mon 21:00 ET → Tuesday).
    """
    if isinstance(dt, date) and not isinstance(dt, datetime):
        return dt
    et_dt = _to_et_wall(dt)
    if et_dt.time() >= OVERNIGHT_OPEN_TIME:
        return et_dt.date() + timedelta(days=1)
    return et_dt.date()


@dataclass(frozen=True)
class EtBarArrays:
    """Vectorized ET bar projections for epoch-second timestamps."""

    trade_date_ints: np.ndarray
    rth_mask: np.ndarray
    active_23_5_mask: np.ndarray
    et_offsets_sec: np.ndarray
    et_tod_sec: np.ndarray


def compute_et_bar_arrays(timestamps_s) -> EtBarArrays:
    """Compute DST-safe vectorized ET ``trade_date``, RTH, and 23/5 masks.

    Probes ``America/New_York`` once per unique UTC day (at 00:00 and
    23:59:59 UTC), falling back to per-bar resolution only on the ~2 DST
    transition days per year. Matches scalar :func:`trade_date`,
    :func:`is_regular_session`, and :func:`is_active_23_5_bar` bit-for-bit.
    """
    import numpy as np

    from .timezones import get_et

    ts = np.asarray(timestamps_s, dtype=np.int64)
    n = int(ts.shape[0])
    if n == 0:
        empty_i = np.empty(0, dtype=np.int64)
        empty_b = np.empty(0, dtype=bool)
        return EtBarArrays(empty_i, empty_b, empty_b, empty_i, empty_i)

    utc_day = ts // _SECONDS_PER_DAY
    unique_days, inverse = np.unique(utc_day, return_inverse=True)
    et = get_et()

    if et is not None:
        n_days = int(unique_days.shape[0])
        offsets_start = np.fromiter(
            (
                int(
                    datetime.fromtimestamp(
                        int(d) * _SECONDS_PER_DAY, tz=et,
                    ).utcoffset().total_seconds()
                )
                for d in unique_days
            ),
            dtype=np.int64,
            count=n_days,
        )
        offsets_end = np.fromiter(
            (
                int(
                    datetime.fromtimestamp(
                        int(d) * _SECONDS_PER_DAY + _SECONDS_PER_DAY - 1, tz=et,
                    ).utcoffset().total_seconds()
                )
                for d in unique_days
            ),
            dtype=np.int64,
            count=n_days,
        )
        et_offsets = offsets_start[inverse]
        transition_day_mask = offsets_start != offsets_end
        if bool(transition_day_mask.any()):
            bar_on_transition = transition_day_mask[inverse]
            for i in np.flatnonzero(bar_on_transition).tolist():
                et_offsets[i] = int(
                    datetime.fromtimestamp(int(ts[i]), tz=et).utcoffset().total_seconds()
                )
    else:  # pragma: no cover - tzdata unavailable
        et_offsets = np.full(ts.shape, -5 * 3600, dtype=np.int64)

    et_seconds = ts + et_offsets
    et_cal_day_ints = et_seconds // _SECONDS_PER_DAY
    et_tod_sec = et_seconds - et_cal_day_ints * _SECONDS_PER_DAY
    rolled = et_tod_sec >= OVERNIGHT_OPEN_SEC
    trade_date_ints = et_cal_day_ints + rolled.astype(np.int64)

    cal_weekday = (et_cal_day_ints + _EPOCH_WEEKDAY_OFFSET) % 7
    trade_weekday = (trade_date_ints + _EPOCH_WEEKDAY_OFFSET) % 7

    rth_mask = (
        (cal_weekday < 5)
        & (et_tod_sec >= RTH_OPEN_SEC)
        & (et_tod_sec <= RTH_CLOSE_SEC)
    )
    in_pause = (et_tod_sec > POST_CLOSE_SEC) & (et_tod_sec < OVERNIGHT_OPEN_SEC)
    active_23_5_mask = (trade_weekday < 5) & (~in_pause)

    return EtBarArrays(
        trade_date_ints=trade_date_ints,
        rth_mask=rth_mask,
        active_23_5_mask=active_23_5_mask,
        et_offsets_sec=et_offsets,
        et_tod_sec=et_tod_sec,
    )


def trade_date_ints_from_epoch_s(timestamps_s) -> np.ndarray:
    """Return ET ``trade_date`` days-since-1970-01-01 for epoch-second arrays."""
    return compute_et_bar_arrays(timestamps_s).trade_date_ints


def trade_date_ints_from_epoch_ns(timestamps_ns) -> np.ndarray:
    """Return ET ``trade_date`` days-since-1970-01-01 for ``datetime64[ns]`` / ns arrays."""
    import numpy as np

    ns = np.asarray(timestamps_ns, dtype=np.int64)
    return compute_et_bar_arrays(ns // 1_000_000_000).trade_date_ints


# ---------------------------------------------------------------------------
# Trading-engine bar membership predicates (closed endpoints)
# ---------------------------------------------------------------------------
def is_regular_session(dt: datetime) -> bool:
    """True iff ``dt`` is Mon–Fri AND ``09:30 <= time <= 16:00`` ET.

    **Closed** at 16:00 (the 16:00 bar counts as regular). Tz-aware
    datetimes are converted to ET; naive datetimes are treated as ET.
    Holidays are not enforced (historical data layer owns that).
    """
    et_dt = _to_et_wall(dt)
    if et_dt.weekday() >= 5:
        return False
    local_t = et_dt.time()
    return RTH_OPEN_TIME <= local_t <= RTH_CLOSE_TIME


def is_active_23_5_bar(
    dt: datetime,
    *,
    holidays: HolidayCalendar | None = None,
) -> bool:
    """True iff ``dt`` falls inside an active 23/5 trading session.

    Accepts Sunday 21:00 ET through Friday 20:00 ET (closed endpoint at
    20:00), excluding the daily maintenance pause ``(20:00, 21:00)`` ET and
    weekends. When an explicit ``holidays`` calendar is passed, bars whose
    ``trade_date`` is a full-day holiday are also excluded.
    """
    et_dt = _to_et_wall(dt)
    local_t = et_dt.time()
    if POST_CLOSE_TIME < local_t < OVERNIGHT_OPEN_TIME:
        return False
    session_day = trade_date(et_dt)
    if session_day.weekday() >= 5:
        return False
    if holidays is not None and holidays.is_holiday(session_day):
        return False
    return True


# ---------------------------------------------------------------------------
# Live wall-clock market state & next-open scheduling (half-open, holiday-aware)
# ---------------------------------------------------------------------------
def market_state_now(
    now: datetime | None = None,
    *,
    holidays: HolidayCalendar | None = None,
) -> MarketState:
    """Return the live U.S. equity market state: ``regular``, ``extended``, or ``closed``.

    Half-open intervals in US Eastern:
    * ``[20:00, 21:00)`` daily maintenance pause → ``"closed"``.
    * Non-trading ``trade_date`` (Sat/Sun or holiday, including the prior
      evening 21:00–23:59 before a holiday) → ``"closed"``.
    * ``[09:30, rth_close)`` → ``"regular"`` (``13:00`` on early-close days,
      else ``16:00``).
    * Remaining active hours (``[21:00, 09:30)`` and ``[rth_close, ext_close)``,
      where ``ext_close`` is ``rth_close + 4h`` capped at ``20:00``) →
      ``"extended"``.

    When ``now is None`` and ``tzdata`` is missing, returns ``"regular"``
    conservatively so live pollers keep running.
    """
    from datetime import datetime as _datetime

    from .timezones import ET

    if now is None:
        if ET is None:
            return "regular"
        et_now = _datetime.now(ET)
    else:
        et_now = _to_et_wall(now)

    local_t = et_now.time()
    if POST_CLOSE_TIME <= local_t < OVERNIGHT_OPEN_TIME:
        return "closed"

    cal = _resolve_holidays(holidays)
    session_day = trade_date(et_now)
    if session_day.weekday() >= 5 or cal.is_holiday(session_day):
        return "closed"

    if local_t >= OVERNIGHT_OPEN_TIME:
        return "extended"

    early_rth = cal.early_close_time(session_day)
    rth_close = early_rth if early_rth is not None else RTH_CLOSE_TIME
    if RTH_OPEN_TIME <= local_t < rth_close:
        return "regular"

    if early_rth is not None:
        ext_hour = min(POST_CLOSE_TIME.hour, early_rth.hour + _EARLY_EXTENDED_AFTER_CLOSE_HOURS)
        ext_close = time(ext_hour, early_rth.minute) if ext_hour < POST_CLOSE_TIME.hour else POST_CLOSE_TIME
    else:
        ext_close = POST_CLOSE_TIME

    if local_t < RTH_OPEN_TIME or local_t < ext_close:
        return "extended"
    return "closed"


def is_market_open_now(
    include_extended: bool,
    now: datetime | None = None,
    *,
    holidays: HolidayCalendar | None = None,
) -> bool:
    """True iff the market is currently open for the chosen session scope."""
    state = market_state_now(now=now, holidays=holidays)
    if include_extended:
        return state in ("regular", "extended")
    return state == "regular"


def is_rth_now(
    now: datetime | None = None,
    *,
    holidays: HolidayCalendar | None = None,
) -> bool:
    """True iff the wall clock is inside US RTH (half-open, holiday-aware).

    When ``now`` is omitted and ``tzdata`` is unavailable, conservatively
    returns ``True`` so pollers keep live cadence.
    """
    return market_state_now(now=now, holidays=holidays) == "regular"


def next_market_open(
    after_dt: datetime,
    *,
    include_extended: bool,
    holidays: HolidayCalendar | None = None,
) -> datetime:
    """Return the earliest session open strictly after ``after_dt`` (ET-aware).

    * ``include_extended=False``: earliest ``09:30 ET`` on a trading day
      strictly after ``after_dt``.
    * ``include_extended=True``: earliest ``21:00 ET`` on ``day - 1`` for a
      trading day ``day`` strictly after ``after_dt`` (naturally handles the
      20:00–21:00 pause, Fri 20:00 → Sun 21:00, and holiday eves).
    """
    from .timezones import ET

    cal = _resolve_holidays(holidays)
    tz = ET if ET is not None else after_dt.tzinfo
    et_after = _to_et_wall(after_dt)
    if tz is not None and et_after.tzinfo is None:
        et_after = et_after.replace(tzinfo=tz)

    # Start scanning from the calendar day of ``et_after`` (for RTH) or the
    # calendar day itself (for extended, whose open is ``day - 1`` at 21:00).
    cur = et_after.date()
    for _ in range(32):  # defensive bound far longer than any holiday run
        if cur.weekday() < 5 and not cal.is_holiday(cur):
            if include_extended:
                open_dt = datetime.combine(
                    cur - timedelta(days=1), OVERNIGHT_OPEN_TIME, tzinfo=tz,
                )
            else:
                open_dt = datetime.combine(cur, RTH_OPEN_TIME, tzinfo=tz)
            if open_dt > et_after:
                return open_dt
        cur += timedelta(days=1)
    raise RuntimeError("No upcoming trading day found within 32 calendar days")


# ---------------------------------------------------------------------------
# Scheduler open/close window pair
# ---------------------------------------------------------------------------
def market_window(include_extended: bool) -> tuple[time, time]:
    """Return the ``(open, close)`` ET time pair for a trading session.

    Regular hours run ``09:30–16:00 ET``; 23/5 extended hours run
    ``21:00–20:00 ET`` (spanning midnight from the prior evening).
    """
    if include_extended:
        return OVERNIGHT_OPEN_TIME, POST_CLOSE_TIME
    return RTH_OPEN_TIME, RTH_CLOSE_TIME

