"""Session-grouping helpers shared across session-aware indicators.

Indicators that depend on knowing where one regular-trading-session
ends and the next begins — VWAP, Anchored VWAP, the Relative-Volume
family — all need the same primitives:

* group bars into per-day buckets,
* tell whether a series is intraday or daily-or-higher,
* key bars by wall-clock time-of-day for cross-session comparison.

Centralising them here keeps the rules consistent and gives any
future "session-anchored" indicator one place to depend on.

All helpers are pure, accept ordered candle lists, and never mutate
their inputs.

Timezone convention
-------------------
Candle ``date`` fields are assumed to already be in exchange-local
wall-clock time (US/Eastern for the equities the app supports). This
matches every existing data source the app fetches from. Timezone-aware
``datetime`` instances are accepted; their tzinfo is stripped before
comparison so naive and aware datasets group identically.

NumPy-native variants
---------------------
The ``*_np`` variants below operate directly on a :class:`Bars` view
(column-major NumPy arrays, populated via ``Bars.from_candles``). They
return values byte-for-byte equivalent to the candle versions but skip
per-bar Python attribute access.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from ..core.bars import Bars
from ..core.session_calendar import (
    OVERNIGHT_OPEN_SEC,
    PRE_OPEN_MIN,
    RTH_OPEN_MIN,
    _to_et_wall,
    compute_et_bar_arrays,
    is_legacy_premarket_window,
    trade_date,
)
from ..models import Candle

# --- Time-of-day keying -----------------------------------------------------

#: Wall-clock key for cross-session bucketing. ``(hour, minute)``.
TodKey = tuple[int, int]


def _et_trade_days_and_tod_min(bars: Bars) -> tuple[np.ndarray, np.ndarray]:
    """Return ``(trade_date_ints, et_tod_min)`` for ``bars``.

    Honours ``bars.tz_aware``:
    * ``True`` (real UTC timestamps from tz-aware candles) → converts UTC to
      US Eastern via DST-safe :func:`compute_et_bar_arrays`.
    * ``False`` (naive ET wall-clock timestamps stored verbatim as epoch ns) →
      computes the 21:00 roll and minute-of-day directly without an extra
      UTC→ET shift.
    """
    ts = bars.timestamps
    if ts.size == 0:
        return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.int32)
    ts_s = ts.astype(np.int64) // 1_000_000_000
    if getattr(bars, "tz_aware", True):
        arr = compute_et_bar_arrays(ts_s)
        return arr.trade_date_ints, (arr.et_tod_sec // 60).astype(np.int32, copy=False)
    cal_day = ts_s // 86_400
    tod_sec = ts_s - cal_day * 86_400
    td_ints = cal_day + (tod_sec >= OVERNIGHT_OPEN_SEC).astype(np.int64)
    return td_ints, (tod_sec // 60).astype(np.int32, copy=False)


def trade_date_ints_np(bars: Bars) -> np.ndarray:
    """Return canonical 21:00 ET ``trade_date`` ints (days since 1970-01-01)."""
    return _et_trade_days_and_tod_min(bars)[0]


def tod_key(c: Candle) -> TodKey | None:
    """Return ET wall-clock ``(hour, minute)`` for ``c`` or ``None`` if unparsable."""
    try:
        et_dt = _to_et_wall(c.date)
        return (int(et_dt.hour), int(et_dt.minute))
    except Exception:  # noqa: BLE001
        return None


def tod_key_np(bars: Bars) -> np.ndarray:
    """Vectorised ET ``hour * 60 + minute`` in ``[0, 1440)``.

    Matches :func:`tod_key` bit-for-bit for both tz-aware and naive candles.
    """
    return _et_trade_days_and_tod_min(bars)[1]


# --- Session grouping -------------------------------------------------------


def session_groups(
    candles: Sequence[Candle], *, regular_only: bool = True,
) -> list[list[int]]:
    """Group candle indices by canonical ET ``trade_date`` (21:00 ET roll).

    Returns a list of per-session lists of indices preserving input order.
    ``regular_only=True`` (default) skips bars whose ``session`` attribute
    is not ``"regular"`` and gap fillers entirely.
    """
    out: list[list[int]] = []
    cur_day = None
    cur_bucket: list[int] | None = None
    for i, c in enumerate(candles):
        if getattr(c, "is_gap", False):
            continue
        if regular_only and getattr(c, "session", "regular") != "regular":
            continue
        try:
            day = trade_date(c.date)
        except Exception:  # noqa: BLE001
            continue
        if day != cur_day:
            cur_day = day
            cur_bucket = []
            out.append(cur_bucket)
        cur_bucket.append(i)  # type: ignore[union-attr]
    return out


def session_groups_np(
    bars: Bars, *, regular_only: bool = True,
) -> list[np.ndarray]:
    """Vectorised :func:`session_groups` using canonical 21:00 ET ``trade_date``."""
    n = len(bars)
    if n == 0:
        return []
    sess = bars.session
    if regular_only:
        admit = (sess == "regular")
    else:
        admit = (sess != "gap")
    if not admit.any():
        return []
    days = trade_date_ints_np(bars)
    idx_all = np.arange(n, dtype=np.int64)
    keep_idx = idx_all[admit]
    keep_days = days[admit]
    if keep_idx.size == 0:
        return []
    boundaries = np.flatnonzero(np.diff(keep_days)) + 1
    return np.split(keep_idx, boundaries)


# --- Interval detection -----------------------------------------------------


def is_intraday(candles: Sequence[Candle]) -> bool:
    """True iff the median spacing between non-gap candles is < 23 hours.

    Mirrors :func:`vwap._is_daily_or_higher`; by deferring to a single
    helper, both VWAP and the RVOL family stay in lock-step on the
    intraday/daily boundary.
    """
    deltas: list[float] = []
    prev_dt = None
    for c in candles:
        if getattr(c, "is_gap", False):
            continue
        if prev_dt is not None:
            try:
                dt = (c.date - prev_dt).total_seconds()
            except Exception:  # noqa: BLE001
                dt = 0.0
            if dt > 0:
                deltas.append(dt)
            if len(deltas) >= 30:
                break
        prev_dt = c.date
    if not deltas:
        return False
    deltas.sort()
    median = deltas[len(deltas) // 2]
    return median < 23 * 3600


def is_intraday_np(bars: Bars) -> bool:
    """Vectorised :func:`is_intraday` over a Bars view.

    Same heuristic: median of the first up-to-30 positive inter-bar
    deltas (excluding gap bars) is < 23h.
    """
    n = len(bars)
    if n < 2:
        return False
    keep = bars.session != "gap"
    ts = bars.timestamps[keep]
    if ts.size < 2:
        return False
    diffs = np.diff(ts.astype("int64"))
    pos = diffs[diffs > 0]
    if pos.size == 0:
        return False
    sample = pos[:30]
    median_ns = float(np.median(sample))
    return median_ns < 23 * 3600 * 1_000_000_000


# --- Premarket / extended-hours filter --------------------------------------


def session_filter_predicate(filter_mode: str):
    """Return a callable ``(candle) -> bool`` admitting bars that
    pass ``filter_mode``.

    - ``"regular_only"``: only ``session == "regular"``.
    - ``"regular_plus_premarket"``: ``"regular"`` OR (``"extended"`` AND ET
      wall clock in ``[04:00, 09:30)``).
    - ``"extended"``: ``"regular"`` OR ``"extended"``.

    Gap fillers (``is_gap=True``) are always rejected.
    Unknown filter values fall back to ``regular_only`` (safe default).
    """
    if filter_mode == "extended":
        def _pred_ext(c: Candle) -> bool:
            if getattr(c, "is_gap", False):
                return False
            return getattr(c, "session", "regular") in ("regular", "extended")
        return _pred_ext

    if filter_mode == "regular_plus_premarket":
        def _pred_reg_pre(c: Candle) -> bool:
            if getattr(c, "is_gap", False):
                return False
            sess = getattr(c, "session", "regular")
            if sess == "regular":
                return True
            if sess != "extended":
                return False
            try:
                et_dt = _to_et_wall(c.date)
                return is_legacy_premarket_window(et_dt.hour, et_dt.minute)
            except Exception:  # noqa: BLE001
                return False
        return _pred_reg_pre

    def _pred_reg(c: Candle) -> bool:
        if getattr(c, "is_gap", False):
            return False
        return getattr(c, "session", "regular") == "regular"
    return _pred_reg


def session_filter_mask_np(bars: Bars, filter_mode: str) -> np.ndarray:
    """Vectorised :func:`session_filter_predicate` over a Bars view.

    Returns a boolean ``(n,)`` mask: ``True`` for bars that pass the
    filter (gap fillers always reject).
    """
    sess = bars.session
    if sess.size == 0:
        return np.zeros(0, dtype=bool)
    if filter_mode == "extended":
        return (sess == "regular") | (sess == "extended")
    if filter_mode == "regular_plus_premarket":
        tod_min = tod_key_np(bars)
        pre_window = (tod_min >= PRE_OPEN_MIN) & (tod_min < RTH_OPEN_MIN)
        return (sess == "regular") | ((sess == "extended") & pre_window)
    return (sess == "regular")
