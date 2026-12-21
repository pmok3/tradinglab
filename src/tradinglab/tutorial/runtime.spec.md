# `tutorial/runtime.py` — Isolated Tutorial Mode runtime

Last updated: 2026-12-20

## Purpose

Launches and configures a separate TradingLab process so tutorial actions can use
real application controls without touching normal watchlists, drawings,
positions, credentials, settings, caches, or journals.

## Launch contract

- `launch_tutorial(lesson_id="")` creates a uniquely named
  `TradingLab-Tutorial-*` temporary directory.
- Child environment redirects `TRADINGLAB_DATA_DIR` and the legacy cache root to
  that directory, disables splash/prefetch, selects the visible `tutorial` data
  source, and passes only the normal progress-file path across the boundary.
- Source runs use `python -m tradinglab`; frozen runs execute the current bundle.
- Launch failure removes the temporary directory and re-raises.
- A normal process retains the launched child handle and reuses it while it is
  still running, so repeated Start input cannot create overlapping Tutorial
  Mode processes. A completed child permits a fresh isolated launch.

## Child configuration

- `configure_tutorial_process()` is idempotent and active only when
  `TRADINGLAB_TUTORIAL_MODE` is true.
- Captures the real yfinance fetcher before registration changes, then registers
  a `tutorial` display source that locally derives normalized AMD/NVDA composite
  bars when online and falls back to deterministic tutorial bars. Under pytest,
  display data remains deterministic and network-free.
- Replaces the child process's `yfinance` registry entry with the deterministic
  fetcher so Strategy Tester, replay, and strict lesson validation remain
  repeatable. Tutorial and yfinance event lookups are redirected to deterministic
  synthetic events, so event lessons never make a network request.
- Tutorial runtime does not write the application settings store. Replay lessons
  pass their tutorial reference symbol and journal posture directly, keeping
  configuration round-trip inventories untouched.
- Seeds the one-share crossover strategies before `ChartApp` constructs its
  tabs. It also seeds the bundled scanner/entry/exit starter templates before
  UI construction, so Scanner's Load flow is populated on the first tutorial
  process rather than only after a restart.
- `cleanup_tutorial_root()` deletes only a resolved directory whose basename
  starts with `TradingLab-Tutorial-`.
