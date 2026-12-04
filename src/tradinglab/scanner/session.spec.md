# scanner/session.py — Spec

Last updated: 2026-12-04

## Purpose

Session-boundary helper for the within-last-N-bars look-back walk
(`Condition.within_last_*`). Given a bar series and an index, returns
the lowest index that shares the same canonical 21:00 ET `trade_date`
as the bar at `current_index`. The walk uses this to clamp its lower
bound when any `FieldRef` in the condition is daily-resetting (VWAP,
HOD/LOD, time-of-day RVOL, …) so a 9:35 AM "VWAP reclaim within last
5 bars" doesn't peek at yesterday's close while 23/5 overnight sessions
(Sun 21:00 – Mon 19:59 ET) stay contiguous across ET and UTC midnight.

## Public API

- `find_session_open_index(bars: BarsNp, current_index: int) -> int`
  — pure, no I/O. Returns:
  - the lowest index `j` such that
    `bars[j..current_index]` share one 21:00 ET `trade_date`,
  - `current_index` unchanged on out-of-range / empty inputs,
  - `current_index` unchanged for daily-and-above intervals (each bar
    lives on its own unique date → no clamp).

## Dependencies

- `indicators.sessions.trade_date_ints_np` (canonical vectorized 21:00
  ET `trade_date` projection respecting `bars.tz_aware`).
- `scanner.fields.BarsNp` (TYPE_CHECKING only; structural duck typing).

## Design Decisions

- **Canonical 21:00 ET `trade_date` rollover.** Under 23/5 trading,
  bars in `[19:00, 19:59]` EST (`[20:00, 20:59]` EDT) cross UTC
  midnight (`00:00 UTC`), so truncating UTC timestamps to
  `datetime64[D]` falsely split the evening session. Delegating to
  `trade_date_ints_np` aligns `find_session_open_index` with `hod`,
  `lod`, `VWAP`, and `Prior Day H/L/C`.
- **Out-of-range degrades gracefully.** `current_index < 0` or
  `≥ len(bars)` returns `current_index` unchanged so callers can chain
  `max(walk_low, returned_index)` without special-casing.

## Invariants

- Return value `j` satisfies `0 ≤ j ≤ current_index` whenever
  `0 ≤ current_index < len(bars)`.
- For daily-and-above bars, return `== current_index`.
- Never raises for in-range inputs.

## Testing

`tests/scanner/test_session.py` covers intraday clamping, 23/5 21:00 ET
session rollover across ET/UTC midnight, daily no-clamp, out-of-range
fallback, and empty input.

