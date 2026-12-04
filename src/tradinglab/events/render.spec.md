# events/render.py — Spec

Last updated: 2026-12-04

## Purpose
Pure renderer-helper that projects an `EventsView` onto a visible-candle window, producing `EventGlyph` descriptors that the GUI overlay layer turns into matplotlib artists. Keeping descriptor build pure makes placement testable without X and lets Compare panes, the primary chart, and any future thumbnail share one code path.

## Public API
- Glyph-kind constants: `GLYPH_EARNINGS_PAST`, `GLYPH_EARNINGS_FORWARD`, `GLYPH_DIVIDEND`, `GLYPH_SPECIAL_DIVIDEND`, `GLYPH_SPLIT`.
- `EVENT_MARKER_GLYPH = {"earnings_amc": "A", "earnings_bmo": "B", "dividend": "D"}`.
- `@dataclass(frozen=True) class EventGlyph(bar_index, glyph_kind, tooltip, ts_ms, marker_glyph="")`.
- `build_event_glyphs(view, candles, *, blind=False) -> List[EventGlyph]`.

## Dependencies
Internal: `core.session_calendar.trade_date`, `core.timezones.{get_et, to_et}` (record/view inputs remain duck-typed with `getattr` lookups for shape tolerance). External: `datetime`, `math`, `dataclasses`, `typing`, `collections.abc`.

## Design Decisions
- **Descriptor list, not artists.** Matplotlib artists built by `gui/sandbox_*` overlay modules; this stays headless.
- **Bar-index, not x-coord.** Visible-candle lists are append-only with stable identity; integer index more robust than `transData` x (zoom/pan warps data coords).
- **`bar_index = -1` means right-edge badge.** In blind mode, forward badges become a single right-edge "next earnings in T-N days" descriptor. Non-blind forward records suppress the right-edge badge even if their date is outside the visible window.
- **Tooltip pre-built here.** Blind-mode redaction stays inside the events module — GUI never sees an absolute forward date when blind.
- **Marker letters are centralized.** `EVENT_MARKER_GLYPH` maps AMC earnings to `A`, BMO earnings to `B`, and dividend ex-dates to `D`; unsupported earnings slots fall back to `E` while splits remain `S`.
- **Time-aware 23/5 ET `trade_date` anchoring.** Under 23/5 trading, the first bar of Monday's `trade_date` can be Sunday `21:00 ET` overnight rather than Monday `09:30 ET`. Anchoring every event to the first bar on the day would misplace BMO/dividend/split/AMC glyphs onto Sunday night. Instead, `_build_day_anchors` records per-`trade_date` slots (`first_idx`, `rth_open_idx`, `amc_idx`, `last_rth_idx`):
  - `BMO` earnings, dividends, splits, and untimed earnings anchor to `rth_open_idx` (first `"regular"` bar, `09:30 ET`), falling back to `first_idx` if only overnight bars are present.
  - `AMC` earnings anchor to `amc_idx` (first bar in `[16:00, 21:00)` ET), falling back to `last_rth_idx` (when Extended Hours is off) and then `first_idx`.
  - Daily candles stamped at exact `00:00:00 UTC` keep their calendar date (no 1-day backward shift from UTC→ET conversion) and serve as both `rth_open_idx` and `last_rth_idx`.
  - Day-resolution event timestamps (`ts_ms % MS_PER_DAY == 0`) preserve their UTC date; intraday event timestamps resolve to their ET wall date. Uses epoch-delta arithmetic (`datetime(1970, 1, 1, UTC) + timedelta(milliseconds=ts_ms)`) so pre-1970 negative timestamps work safely on Windows and out-of-range overflows degrade cleanly to `-1`.

## Invariants
- Order: past dividends, past earnings, forward earnings, then right-edge badge. Stable.
- A glyph with `bar_index >= 0` satisfies `0 <= bar_index < len(candles)`.
- Earnings AMC/BMO in-pane glyphs carry marker letters `A` / `B`; dividend and special-dividend in-pane glyphs carry `D`.
- A blind-mode call never produces a tooltip containing the absolute year of a forward event.

## Algorithm
1. Precompute an ET `trade_date → _DayAnchors` map ONCE per call (`_build_day_anchors`), then resolve each event's `bar_index` in O(1) via `_resolve_anchor_idx`. Projection remains **O(bars + events)**. `_build_day_index_map` and `_bar_index_for_ts` are retained for back-compat callers/tests.
2. Build tooltip and marker letter per record (`_earnings_tooltip` / `_dividend_tooltip`, `EVENT_MARKER_GLYPH`).
3. Forward earnings: emit in-pane glyph if date inside window; outside-window records emit nothing.
4. If forward badges exist and `forward_earnings` is empty, emit one right-edge badge using the nearest badge.

## Known limitations
- One glyph per bar maximum per kind. Stacked glyphs (earnings AND ex-div same day) would overlap; future: y-stagger via a per-bar slot counter.
- Tooltip formatting fixed (no user customisation).
