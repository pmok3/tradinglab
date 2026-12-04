# session_calendar.py — Spec

Last updated: 2026-12-04

## Purpose
Single source of truth for US-equity **23/5 trading-session boundaries**,
binary `"regular"` / `"extended"` bar classification, canonical 21:00 ET
`trade_date` rollover (scalar and DST-safe vectorized), holiday-aware live
market state, and next-open scheduling.

## Public API
### Boundary constants (Eastern Time)
- Minute-of-day: `PRE_OPEN_MIN=240`, `RTH_OPEN_MIN=570`,
  `RTH_CLOSE_MIN=960`, `POST_CLOSE_MIN=1200`, `OVERNIGHT_OPEN_MIN=1260`,
  `RTH_SPAN_MIN=390`, `EXTENDED_SPAN_MIN=1380`.
- Second-of-day: `RTH_OPEN_SEC=34200`, `RTH_CLOSE_SEC=57600`,
  `POST_CLOSE_SEC=72000`, `OVERNIGHT_OPEN_SEC=75600`.
- `datetime.time` forms: `PRE_OPEN_TIME=04:00`, `RTH_OPEN_TIME=09:30`,
  `RTH_CLOSE_TIME=16:00`, `POST_CLOSE_TIME=20:00`,
  `OVERNIGHT_OPEN_TIME=21:00`.
- Label tuples: `SESSION_LABELS = ("extended", "regular")`,
  `MARKET_STATES = ("regular", "extended", "closed")`.

### Bar classification & clock-window predicates
- `classify_session(hour, minute) -> str` — half-open binary tagging:
  `[09:30, 16:00)` → `"regular"`, everything else → `"extended"`.
- `classify_session_arr(hours, minutes) -> list[str]` — vectorized exact
  twin returning shared `"extended"` / `"regular"` Python `str` objects.
- `is_pre_open_window(hour, minute) -> bool` — `t >= 21:00 or t < 09:30`.
- `is_post_close_window(hour, minute) -> bool` — `16:00 <= t < 20:00`.
- `is_daily_pause(hour, minute) -> bool` — `20:00 <= t < 21:00`.
- `is_legacy_premarket_window(hour, minute) -> bool` — `04:00 <= t < 09:30`
  (used by RVOL/RRVOL/ATR `regular_plus_premarket`).

### Canonical `trade_date` & vectorized ET projection
- `trade_date(dt) -> date` — Exchange/SIP 21:00 ET rollover: wall times
  `>= 21:00 ET` map to `et_date + 1 day` (e.g. Sun 21:00 ET → Monday);
  plain `date` passes through unchanged.
- `is_trading_day(day, *, holidays=None) -> bool` /
  `next_trading_day(day, *, holidays=None) -> date` — Mon–Fri non-holiday
  helpers backed by `core.market_holidays.get_holiday_calendar()`.
- `EtBarArrays` / `compute_et_bar_arrays(timestamps_s) -> EtBarArrays` —
  DST-safe vectorized `(trade_date_ints, rth_mask, active_23_5_mask,
  et_offsets_sec, et_tod_sec)`.
- `trade_date_ints_from_epoch_s(timestamps_s)` /
  `trade_date_ints_from_epoch_ns(timestamps_ns)`.

### Trading-engine & live-scheduling predicates
- `is_regular_session(dt) -> bool` — closed `[09:30, 16:00]` ET Mon–Fri
  bar membership (16:00 bar counts).
- `is_active_23_5_bar(dt, *, holidays=None) -> bool` — 23/5 bar membership
  (Sun 21:00 – Fri 20:00 ET inclusive at 20:00, excluding `(20:00, 21:00)`
  pause and weekends; checks `holidays` when explicitly provided).
- `market_state_now(now=None, *, holidays=None) -> MarketState` —
  half-open live state `"regular" | "extended" | "closed"`, respecting the
  20:00–21:00 daily pause, weekends, full-day holidays (including holiday
  eves at 21:00 ET), and early-close RTH/extended cutoffs (`13:00`/`17:00`).
- `is_market_open_now(include_extended, now=None, *, holidays=None) -> bool`.
- `is_rth_now(now=None, *, holidays=None) -> bool` — wrapper over
  `market_state_now == "regular"`. Missing tzdata (with `now=None`) ⇒
  conservative `True`.
- `next_market_open(after_dt, *, include_extended, holidays=None) -> datetime` —
  earliest future session open (09:30 ET for RTH; `day - 1` 21:00 ET for
  extended, skipping pauses, weekends, and holidays).
- `market_window(include_extended) -> (time, time)` — `(21:00, 20:00)` when
  extended, else `(09:30, 16:00)`.

## Dependencies
- Internal: `core.timezones` (`ET`, `get_et`), `core.market_holidays`
  (lazy import for default holiday calendar).
- External: `datetime` (stdlib); `numpy` (lazy, inside vectorized functions).

## Design Decisions
- **Binary session tags, clock-derived sub-windows.** `Candle.session` holds
  only `"regular"`, `"extended"`, or `"gap"`. Features that still distinguish
  pre-open vs. post-close tints or legacy `04:00–09:30` pre-market call the
  clock predicates here instead of adding string labels.
- **Deterministic `trade_date` + holiday-aware `market_state_now`.** Rolling
  `>= 21:00 ET` strictly by `+1 calendar day` keeps scalar and vectorized
  `trade_date` bit-for-bit identical without threading a holiday calendar
  into hot NumPy loops, while letting `market_state_now` reject holiday eves
  (e.g. Sun 21:00 before MLK Monday) in a single `is_holiday(session_day)`
  check.
- **Function-local `datetime` + `ET` imports in `market_state_now`.**
  Preserves unit tests that patch `datetime.datetime` or `core.timezones.ET`
  at call time.

## Invariants
- `classify_session_arr` is bit-for-bit identical to `classify_session`
  across all 1,440 minutes of a day and returns only 2 shared `str` objects.
- `compute_et_bar_arrays` matches scalar `trade_date`, `is_regular_session`,
  and `is_active_23_5_bar` across DST spring-forward and fall-back Sundays.
- `classify_session == "regular"` and `is_regular_session` disagree ONLY at
  exactly 16:00 ET.
- RTH-open boundary literals (`9*60+30`, `9*3600+30*60`) live solely here.

## Testing
- `tests/core/test_session_calendar.py` — constants, binary classification,
  clock predicates, 21:00 ET `trade_date` & DST vectorized parity,
  `is_regular_session`, `is_active_23_5_bar`, 23/5 + holiday/early-close
  `market_state_now`, `is_market_open_now`, `is_rth_now`, `next_market_open`,
  `market_window`, 16:00 half-open vs. closed contract, and adoption guard.
- `tests/unit/data/test_classify_session_arr.py` and
  `tests/unit/test_constants_pure.py`.
