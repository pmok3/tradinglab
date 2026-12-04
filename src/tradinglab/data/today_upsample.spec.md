# `data/today_upsample.py` — Spec

Last updated: 2026-12-04

## Purpose

Synthesise today's running daily bar from cached intraday data so the
1d chart shows the in-progress session instead of "everything up to
yesterday" mid-day. Audit tag `daily-today-upsample`.

## Public API

- `SUPPORTED_INTERVALS: frozenset[str]` — `{"1d"}`. Daily-class
  intervals that get synthesised. 1wk / 1mo not supported yet (would
  need week-to-date / month-to-date aggregation over a mix of cached
  daily bars + intraday).
- `synthesize_today_daily_candle(intraday_candles, *, today_et=None, sessions=frozenset({"regular"}))`
  — `Candle | None`. OHLCV aggregation: O = first match's open;
  H = max(highs); L = min(lows); C = last match's close; V = sum(vols).
  Preserves first match's timestamp as the synth bar's `date` so
  event/hover lookups still resolve a real bar. Returns `None` when
  no intraday bars match today's ET date for the requested sessions.
- `find_best_intraday_source(full_cache, *, source, symbol)` —
  `list[Candle] | None`. Iterates `("1m","2m","5m","15m","30m","1h")`
  finest-first; returns the first non-empty cache entry. `None` when
  no intraday cache exists for the symbol — caller should schedule a
  5m prefetch and re-render on arrival.
- `daily_last_bar_is_today(daily, *, today_et=None)` — `bool`. True when
  the series' last bar's ET date is `>= today_et` (the provider already
  emitted today's daily bar, so no synth / intraday prefetch is needed).
  Empty series → `False`. Used by `ChartApp._maybe_upsample_today_daily`
  to gate the self-heal prefetch (audit `daily-today-upsample`).
- `upsample_daily_with_today(daily_candles, *, intraday_candles, today_et=None)`
  — `list[Candle]`. Append-or-overwrite: when the daily series' last
  bar's ET date matches today's, overwrites with the freshly
  synthesised bar; otherwise appends. Always returns a fresh list (no
  mutation of inputs).

## Dependencies

- Internal: `..models.Candle`, `..core.session_calendar.trade_date`, `..core.timezones.get_et`.
- External: stdlib `datetime`; `zoneinfo` is reached only through the shared timezone helper, with a fixed -5h UTC fallback when tzdata is missing.

## Design decisions

### Resolution preference (1m > 2m > 5m > … > 1h)

Always pick the finest cached intraday interval. The user's preferred
intraday view is the one they polled most recently; falling back to a
coarser interval is acceptable when the finer one isn't warm.

### ET `trade_date` assignment

Timestamps map to their canonical Exchange/SIP `trade_date` via
`core.session_calendar.trade_date` (21:00 ET rollover). Sunday 21:00+ ET
bars carry Monday's `trade_date`, and `_today_et()` also rolls at 21:00 ET.

### Strictly RTH OHLCV

The default `sessions=frozenset({"regular"})` matches U.S. equity daily-bar
semantics: no synthetic daily bar is emitted before 09:30 ET (including
during Sunday 21:00+ overnight or pre-open extended hours), and O/H/L/C/V
come strictly from `session == "regular"` bars of the current `trade_date`.

### Append vs overwrite

- The provider's lagged daily series ends at yesterday → append.
- A provider that DOES emit a partial today bar → overwrite, because
  our intraday-derived OHLCV is fresher than whatever the provider's
  partial-day rollup reports.

### Cache hygiene

Always returns a fresh `list[Candle]`. Callers wire the upsampled list
into the data controller's `primary_raw` / `compare_raw`; the original
`_full_cache` entries stay truthful so a subsequent provider fetch
that finally includes today simply lands on top of stale state and
the synth round-trips cleanly.

## Invariants

- `synthesize_today_daily_candle([])` → `None`.
- The synth bar's `session` is always `"regular"`.
- The synth bar's `date` equals the first matched intraday bar's date
  (never fabricated).
- `upsample_daily_with_today(daily, intraday=None)` returns a copy of
  `daily` (never mutates input).

## Out of scope

- 1wk / 1mo synthesis (week / month-to-date roll-up over mixed daily
  + intraday cache).
- Holiday calendar (a market-closed weekday won't have intraday bars,
  so the synth path naturally returns `None`).
- Source-aware filtering (the cache key already includes `source`;
  same symbol on different sources upsamples independently).
