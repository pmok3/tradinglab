# DrilldownMixin

Last updated: 2026-09-07

Mixin extracted from `ChartApp` (Phase 3 of god-class decomposition). Owns the
dbl-click → 5-minute drilldown flow.

## Public API (used by ChartApp)
- `_do_drilldown(day)` — entry point bound to chart double-click. Single positional `day` argument (a `datetime.date`).
- `_zoom_primary_to_date(day)` — dispatcher: tries cache, else schedules
  fetch, else falls back to daily zoom.
- `_zoom_5m_for_date(day)` — primary worker; pans 5m view to the
  requested session. Returns `bool` indicating success.
- `_reload_preserving_drilldown(load_fn)` — reload that re-applies the active drilldown
  pin afterward. `load_fn` is the loader callable (e.g. `self._load_data` or `self._load_data_async`) the caller wants invoked between the drilldown clear and the post-load zoom.
- Internal completion path: `_drilldown_sync_fetch`, `_on_drilldown_sync_ui_timeout`,
  `_on_drilldown_fetch_done`, `_finish_drilldown_request`,
  `_retry_drilldown_after_prefetch`, `_drilldown_request_is_valid`.

## Module exports
- `_DrilldownRequest` dataclass — moved here from `app.py`. Re-exported via
  `from .gui.drilldown import _DrilldownRequest, DrilldownMixin` in `app.py` so the
  existing `Optional[_DrilldownRequest]` annotation in `ChartApp.__init__` resolves.

## Required ChartApp state (initialised in `ChartApp.__init__`)
- `self._drilldown_request_seq: int`
- `self._drilldown_request: Optional[_DrilldownRequest]`
- `self._drilldown_day: Optional[date]`
- `self._full_cache`, `self._panel_state`, `self._render`, `self.after`,
  `self._executor`, plus standard chart state.

## MRO position
`ChartApp(PollingMixin, InteractionMixin, WatchlistTabMixin, WorkerPoolMixin, IndicatorMenuMixin, SandboxMenuMixin, ConfigMenuMixin, DrilldownMixin, EntriesAppMixin, ExitsAppMixin, HelpMenuMixin, AnchorPickAppMixin, DrawingsAppMixin, EventsAppMixin, LivePriceOverlayAppMixin, PrefetchAppMixin, QuantAppMixin, RecentMenusMixin, SandboxAliasMixin, SandboxAppMixin, ScannerAppMixin, SnapshotMixin, SourceRegistryAppMixin, TutorialAppMixin, UpdateCheckMixin, ViewMenuMixin, tk.Tk)`

## Validation
- `tests/smoke/test_smoke_drilldown.py`: 7 checks (d17/d20/d30/d34/d38/d45/d53).
- Full smoke (`test_smoke_full.py`): 1 pass / 91s.
- Cross-suite: 332 pass / 14 skipped.

## Notes on request validity
``_drilldown_request_is_valid`` checks **only** that the request is the
current ``_drilldown_request`` slot AND its ``(src, ticker)`` still match
the active selection. It deliberately does **not** compare
``req.fetch_token`` to ``ChartApp._fetch_token`` even though the field is
captured at request creation. The token bumps on every ``_load_data`` /
``_load_data_async`` / periodic ``_next_bar_fetch_tick`` — including
internal loads that don't change context — and was previously silently
invalidating legitimate pending drilldowns whenever such a load
completed inside the grace window after a double-click. The ``(src,
ticker)`` invariant is sufficient: a ticker/source switch still
short-circuits, but a same-context async-load completion no longer
discards the user's drill intent. See d38 sub-test C (latest-click-wins,
retarget pending day).

Retargeting during the prefetch grace period advances `request_id` and
replaces the grace timer, invalidating an already-queued old timer. Once a
fetch future is attached, retargeting changes only `day`: the request ID
must stay stable because both its UI timeout and completion callback
captured that ID. Repeated in-flight clicks therefore preserve cursor
cleanup and land on the latest requested day, including after the UI
timeout. A genuinely superseded request still cannot finish a newer one.
Pinned by `tests/unit/gui/test_drilldown_lifecycle.py` and smoke d38.

## Coverage check & the intraday fetch window

When the 5m cache is present but the clicked day isn't in it
(`has_day` is False in `_zoom_5m_for_date` and
`_retry_drilldown_after_prefetch`), the day is NOT assumed unavailable.
The cache can be stale or only partially companion-prefetched while the
user sits on the 1d chart, so a recent day — including **today** — may
be missing even though a manual 5m toggle would load it. The fix:

- `_day_within_intraday_fetch_window(day, interval="5m")` returns True
  when `day` is reachable for the active source. **Two regimes**, judged by
  the **resolved** provider (see the `"Auto"` note below):
  - **Range-capable providers** (Alpaca — `data.source_supports_range`)
    fetch any historical day on demand, so reachability is gated on the
    learned coverage `data_start` watermark
    (`data.coverage.data_start`): unknown → always reachable; known →
    `day >= data_start − 7d`. No trailing-window cap applies.
  - **Trailing-window providers** (yfinance) use the provider-aware
    intraday window `constants.provider_lookback_days(fetch_src,
    interval)` (yfinance capped at ~60d for 5m), measured against
    `date.today()` with a generous 7-day buffer. Called with `self=None`
    the `source_var` read is caught → `src=""` → the yfinance windows.
- **`"Auto"` resolves to its concrete provider.** `"Auto"` is a
  period-style *delegating* pseudo-source (`data.auto_source`) that
  dispatches to the globally best real source at fetch time, so its
  range-fetch **capability** and intraday reach are those of the resolved
  provider — NOT the literal `"Auto"` registry entry (registered
  period-style, which would wrongly apply the yfinance ~60d trailing cap).
  The module-level helper `_effective_fetch_source(src)` maps
  `"Auto" → resolve_auto_source()` (else returns `src` unchanged, falling
  back to the raw name on error) and is applied at **exactly three
  capability/fetch points**: `source_supports_range` + `provider_lookback_days`
  in this gate, the `range_capable` decision in `_maybe_deferred_drilldown`,
  and the `fetch_range` network call in `_targeted_range_fetch`. **Every
  cache / coverage / stash key stays under the raw `src` (`"Auto"`)** — the
  app-wide convention — so the chart still finds the drilled bars. Mirrors
  `gui/polling.py`'s Auto resolution for live-capability.
- **Day inside the window** → fall through to the fetch path (branch 3 /
  `_drilldown_sync_fetch`), identical to a cold cache miss. The fetch
  uses the same `DATA_SOURCES` fetcher a manual toggle uses;
  `_on_drilldown_fetch_done` re-checks coverage and drills, or warns
  `"5m data fetched but does not cover …"` if the provider genuinely
  lacks it.
- **Day predates the window** → the synchronous WARN `"… no-op: 5m
  data only available from … onward"` and no fetch (the only
  case that warning now fires).

This fixed the reported bug where drilling into today / a recent day (or
any gap in a stale cache) errored "only available from … onward" even
though the day was well within yfinance's reach. A second, related bug is
also fixed: in **Auto** mode a drill into an older day (e.g. ~6 months back,
well within Alpaca's reach) wrongly no-opped with the same warning, because
the literal `"Auto"` registry entry is period-style — the
`_effective_fetch_source` resolution above judges reachability by the
provider Auto actually delegates to. Pinned by
`tests/unit/gui/test_drilldown_fetch_window.py` (window logic, incl.
`test_auto_resolving_to_alpaca_reaches_old_days`,
`test_auto_coverage_stays_keyed_under_raw_auto`,
`test_auto_resolving_to_yfinance_keeps_trailing_cap`) and
`test_smoke_full.py::check_d38…` sub-tests B (out-of-window → WARN) and
B2 (in-window-but-uncovered → fetch).

## Targeted intraday fetch (range-capable providers)

For providers where `data.source_supports_range(_effective_fetch_source(src))`
is True (Alpaca — including `"Auto"` when it resolves to Alpaca),
`_drilldown_sync_fetch` no longer bulk-loads a trailing window. Instead it
pulls **just the clicked day's ~1-API-page window** on demand, so drilling
into an arbitrarily old day is fast and stays within the sync-UI deadline.
See `docs/TARGETED_FETCH.md` for the locked design.

Flow (all worker steps run on `self._executor`, never touching Tk):

1. **Skip prefetch reuse.** A trailing companion-prefetch cannot contain an
   old day, so `existing_fut` is forced to `None` for range-capable sources;
   a fresh targeted `_work` is always submitted.
2. **Capture compare on the Tk thread.** The active compare symbol
   (`compare_var` on + `compare_ticker_var`) is read in
   `_drilldown_sync_fetch` (Tk thread) and stored on `req.compare_ticker`;
   the worker must never read a Tk variable.
3. **Worker: `_targeted_range_fetch(src, sym, interval, day, now_ts, *,
   merge_to_disk)`** —
   - loads/bootstraps the `coverage` sidecar under the raw `src` (so `"Auto"`
     coverage/disk stay keyed under `"Auto"`), reads `data_start`, and
     computes `constants.targeted_window(interval, day_ts, now_ts=…,
     data_start_ts=…)` centered on the clicked day (clamped to now / the
     provider data-start);
   - if the window is already `coverage.covered(…)`, returns the on-disk
     series (no network) so the caller's merge still finds the day;
   - else `data.fetch_range(_effective_fetch_source(src), …)` (resolving
     `"Auto"` → the concrete provider for the network call **only**) → on
     `ok` records coverage (`record_fetch`, under the raw `src`, learning
     `data_start` when bars start materially later than requested) and
     returns the bars; on `empty` records the attempt and returns `[]`; on
     `unsupported`/`error` degrades to the plain trailing-window
     `_trailing_fetch`.
   - `merge_to_disk=False` for the **primary** (whose result
     `_on_drilldown_fetch_done` merges into `_full_cache` + disk itself);
     `merge_to_disk=True` for the **compare** symbol (persisted here since
     the primary-only done-handler won't).
   - **Primary + compare fetch in parallel.** When a compare symbol is
     active, `_work` submits both `_targeted_range_fetch` calls to a local
     `ThreadPoolExecutor(max_workers=2)` and joins — they are network-bound
     (the HTTP call releases the GIL), so this roughly halves the fetch vs.
     the old sequential form (measured: 1.20s → 0.60s on Alpaca). A LOCAL
     pool is used (not `self._executor`) so the two fetches can't contend
     with / deadlock against the shared fetch workers. A compare failure is
     swallowed; the primary result still drives the drill.
4. **Tk: `_on_drilldown_fetch_done`** merges the primary result as before,
   then — when `req.compare_ticker` is set — reloads the compare symbol's
   `_full_cache` entry from disk (the worker extended it) so the drill's
   re-render draws an aligned RS/compare line over the same window, and
   drills.

**Window size / round-trip cost.** The window fills ~1 API page
(`constants.DEFAULT_BARS_PER_PAGE`, empirically **2,000** for the free
Alpaca IEX feed; paid SIP accounts are rate-unlimited but still use this
page-sized targeted window). Round-trip time is dominated by the page COUNT
(~0.6s/page), not bar count, so a 1-page window keeps a drilldown to
~0.6s/symbol. Sizing the 5m window much larger made it ~179 days = 5 pages
and, fetched for primary + compare sequentially, produced the ~10s hang this
design + the parallel fetch above replaced. See
`constants.spec.md` / `docs/TARGETED_FETCH.md`.

Non-range providers (yfinance) keep the original single-fetcher path
unchanged. `_targeted_range_fetch` / `_trailing_fetch` never raise.

Pinned by `tests/unit/gui/test_drilldown_fetch_window.py` (range-source
reachability + `data_start` gating) and
`tests/smoke/test_smoke_full.py::check_d84…` (targeted drilldown end-to-end
with a stubbed range-capable source).

## app.py impact
7516 → 6193 lines (−1323 / −17.6%) across all three Phase 2-3 extractions.
