# indicators/sessions.py — Spec

Last updated: 2026-12-04

Shared helpers for session-aware indicators (VWAP, Anchored VWAP,
Relative Volume). One place for DST / half-days / missing-bars / gap
edge cases.

## Public API

```python
from tradinglab.indicators.sessions import (
    # Candle-list API (list-of-Candle inputs)
    session_groups, tod_key, is_intraday,
    session_filter_predicate, TodKey,
    # NumPy / Bars API (scanner + vectorized indicators)
    session_groups_np, tod_key_np, is_intraday_np,
    session_filter_mask_np,
)
```

### NumPy / `Bars` API

`*_np` variants take a `Bars` snapshot (columnar NumPy arrays) and
return NumPy arrays. Semantics match the list-based helpers for the
app's normal exchange-local naive candle timestamps; `Bars` converts
tz-aware datetimes to naive UTC before these helpers see them.

- `trade_date_ints_np(bars) -> np.ndarray[int64]` — canonical 21:00 ET
  `trade_date` day ints (days since 1970-01-01), honouring `bars.tz_aware`
  (DST-safe UTC→ET projection for tz-aware candles; direct 21:00 roll for
  naive ET wall-clock candles).
- `tod_key_np(bars) -> np.ndarray[int32]` — per-bar ET `hour*60 + minute`
  in `[0, 1440)`, matching `tod_key(c)` for both tz-aware and naive bars.
- `session_groups_np(bars, *, regular_only=True) -> List[np.ndarray]`
  — per-`trade_date` index groupings of `bars` (21:00 ET rollover).
- `is_intraday_np(bars) -> bool` — median-delta heuristic over the
  first ~30 non-gap timestamps; `< 23h` ⇒ intraday.
- `session_filter_mask_np(bars, filter_mode) -> np.ndarray[bool]` —
  per-bar admission mask for `"regular_only"` /
  `"regular_plus_premarket"` / `"extended"`. Gap rows always rejected.

### `session_groups(candles, *, regular_only=True) -> List[List[int]]`

Group candle indices by canonical ET `trade_date` (21:00 ET rollover), in
original order.

* `regular_only=True` (default) skips bars whose `session` is not
  `"regular"` and any bar with `is_gap=True`. Skipped bars do NOT
  start a new session — only the `trade_date` boundary does.
* Indices into the original `candles` sequence are preserved.

### `tod_key(c) -> Optional[TodKey]`

ET `(hour, minute)` for a candle's timestamp (converts tz-aware to ET via
`core.session_calendar._to_et_wall`). Used to compare bars across sessions
by time-of-day rather than positional ordinal. Returns `None` for unparsable
`date`.

### `is_intraday(candles) -> bool`

Median-delta heuristic over the first ~30 non-gap candles. `True`
when median spacing `< 23h`.

### `session_filter_predicate(filter_mode) -> Callable[[Candle], bool]`

Predicate that admits (binary `"regular"` / `"extended"` session model):

* `"regular_only"` — only `session == "regular"`
* `"regular_plus_premarket"` — `"regular"` OR (`"extended"` AND ET wall
  clock in `[04:00, 09:30)`, derived from timestamp)
* `"extended"` — `"regular"` OR `"extended"`

Gap fillers (`is_gap=True`) and retired legacy tags are rejected. Unknown
filter values fall back to `"regular_only"`.

## Timezone convention

Candle `date` fields are assumed to already be in exchange-local
wall-clock time (US/Eastern for the equities the app supports). The
candle-list helpers inspect `date.hour` / `date.minute` directly, so
timezone-aware datetimes keep their stored wall-clock fields there.
The NumPy helpers inspect `Bars.timestamps`, which follows
`core/bars.py`'s naive-UTC convention for tz-aware inputs.
