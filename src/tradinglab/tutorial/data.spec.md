# `tutorial/data.py` — Tutorial display and deterministic strategy data

Last updated: 2026-12-20

## Purpose

Supplies locally derived display bars, offline repeatable OHLCV fallback
history, and four tutorial-only strategy records:

- one-share long entry on EMA(3) crossing above EMA(8), evaluated at `5m`;
- 100% exit on the opposite EMA cross;
- one-share long entry on SMA(20) crossing above SMA(50), evaluated at `1d`;
- 100% exit on the opposite SMA cross.

## Data contracts

- `make_tutorial_display_fetcher(upstream)` fetches AMD and NVDA through the
  captured yfinance source, inner-joins timestamps, normalizes both legs to
  remove nominal-price scale, and geometrically blends OHLC using a stable
  tutorial-symbol weight. Every interval is anchored to its newest overlapping
  close, so one `TUT-*` symbol has the same current nominal price on daily and
  intraday charts. Volume is the geometric mean of both legs.
- Only the derived `TUT-*` bars enter TradingLab's temporary tutorial cache;
  source bars are neither bundled nor written by this module.
- A fetch error, empty leg, fewer than 50 overlapping bars, or invalid
  non-positive prices falls back to `fetch_tutorial_data()` without surfacing
  a learner-facing failure.
- `TUT-EMA` intraday history contains regular and extended-session bars and
  enough history/cycles for Strategy Tester trades.
- `TUT-SMA` daily history contains enough sessions/cycles for 20/50 SMA crosses.
- Deterministic strategy/replay history uses no network, random process seed,
  wall-clock price input, or credential. Dates roll with the current date,
  while price/volume values remain deterministic by bar index.
- `seed_tutorial_strategies()` writes only into the active data root, which
  Tutorial Mode redirects to a temporary directory.
