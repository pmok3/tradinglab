"""Session-boundary helpers for the within-last-N-bars look-back walk.

Provides :func:`find_session_open_index` — given a bar series (any
interval) and an index, return the lowest index that shares the same
canonical 21:00 ET ``trade_date`` as the bar at ``current_index``. The
within-last walk uses this to clamp its lower bound when any FieldRef in
the condition is daily-resetting (VWAP, HOD/LOD, time-of-day RVOL, ...)
so a 9:35 AM "VWAP reclaim within last 5 bars" doesn't peek at
yesterday's close while 23/5 overnight sessions (Sun 21:00 – Mon 19:59
ET) stay intact across ET and UTC midnight.

Notes
-----
* Session days use the canonical 21:00 ET ``trade_date`` rollover via
  :func:`tradinglab.scanner.fields._days_for` (cached per ``Bars``
  instance), honouring ``bars.tz_aware`` so both tz-aware and naive
  bar buffers project cleanly.

* For daily-and-above intervals, each bar lands on its own unique day,
  so this function naturally returns ``current_index`` (no clamp).

* Out-of-range / empty inputs degrade gracefully:
    - ``current_index`` < 0 → returns ``current_index`` unchanged.
    - ``current_index`` ≥ len(bars) → returns ``current_index`` unchanged.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..indicators.sessions import trade_date_ints_np

if TYPE_CHECKING:  # pragma: no cover — typing only
    from .fields import BarsNp


def find_session_open_index(bars: BarsNp, current_index: int) -> int:
    """Return the lowest index sharing the same 21:00 ET ``trade_date`` as bar ``current_index``.

    For intraday bars: walks back through the active 23/5 ``trade_date``
    and returns the index of the session's first bar in the buffer.

    For daily-and-above bars: each bar lives on its own date, so the
    return value equals ``current_index`` (i.e. no clamping happens).

    Out-of-range inputs return ``current_index`` unchanged so the caller
    can pass the result straight into ``max(walk_low, returned_index)``
    without special-casing.
    """
    n = int(bars.timestamps.size)
    if n == 0 or current_index < 0 or current_index >= n:
        return current_index
    days = trade_date_ints_np(bars)
    today = days[current_index]
    # Walk backwards from current_index until the trade_date changes.
    j = current_index
    while j > 0:
        if days[j - 1] != today:
            return j
        j -= 1
    return 0


__all__ = ["find_session_open_index"]
