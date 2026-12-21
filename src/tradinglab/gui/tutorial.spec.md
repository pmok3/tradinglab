# `gui/tutorial.py` — Interactive Tutorial Mode UI

Last updated: 2026-12-20

## Purpose

Provides the first-run modal offer, tutorial hub, credential simulation,
spotlight/callout runner, strict validators, and `TutorialAppMixin` integration.

## First-run offer

- Normal launches show a modal offer once per offer version after the main window
  paints.
- Actions are Start tutorial, Later, and Do not show again.
- Start launches the isolated process and marks the offer handled; Later writes
  nothing; Do not show again marks the offer handled without launching.
- Tutorial Mode never shows the offer.
- Automatic normal-mode prompting is skipped under pytest; tests invoke the
  offer explicitly so unrelated GUI suites never acquire an unexpected modal
  grab.

## Tutorial hub

- Modeless singleton with Beginner/Experienced track radio buttons.
- A persistent `TUTORIAL MODE - ISOLATED` banner states that display data is
  derived from AMD/NVDA through yfinance when online, source bars are not
  bundled, an offline fallback exists, orders are not real, and the normal
  workspace is unchanged. The disclosure wraps within the hub's supported
  minimum width rather than forcing horizontal clipping.
- Lessons list uses a compact Lesson/Status table plus a wrapped selected-lesson
  description, so supported scaling never clips the action buttons.
- It shows shared persistent status and supports start, resume,
  per-lesson reset, all-progress reset, and whole-lesson skip.
- Starting an already completed/skipped lesson is replay-only: step setup and
  validation run normally, but exit, skip, and completion preserve the durable
  status. Returning from a lesson briefly disables Start/Resume to prevent a
  double-click or click-through from immediately reopening step one.
- Refocusing an existing normal-process hub reloads progress from disk so work
  completed or reset in the isolated child is visible without restarting.
- Reference tab visibly presents a categorized feature-family index, searches
  the declarative catalog, and shows purpose, menu paths, and related lessons.
- Starting from a normal process launches Tutorial Mode; starting inside Tutorial
  Mode runs the lesson in that process.

## Lesson runner

- A declarative step resolves one real widget target, runs optional lesson setup,
  draws a high-contrast border without obscuring surrounding labels/context, and
  opens a separate friendly callout Toplevel beside it.
- The chart-symbol step restores keyboard focus to the candle canvas after its
  callout is created, so the first run and hub-launched replays both accept
  ticker typing; copy explicitly distinguishes the chart from the display-only
  toolbar Ticker label.
- Starting chart navigation closes any still-open Strategy Tester popup and
  raises the main chart, ensuring the highlighted typing target is visible.
- The target and all surrounding controls remain visible and clickable. Candidate callout positions are
  tried right/left/below/above and at screen corners; the first non-overlapping,
  screen-bounded position wins.
- The callout repeats the isolation/no-real-orders status on every step. When a
  target host is destroyed after a successful action, the callout is recreated
  against the application and retains the latched success state.
- Continue is disabled until the strict validator succeeds; success never
  auto-advances.
- Moving-average validation follows the visible unified indicator model:
  `kind_id="ma"` with `ma_type="EMA"` (legacy `kind_id="ema"` remains accepted).
- Strategy-result lessons use an explicit `I reviewed these results` button
  rather than relying on raw Label click delivery.
- Credential simulation is modeless so the learner can open the real Configure
  Credentials window for context. While the credential lesson is active, its
  controller releases that real dialog's modal grab, raises the safe simulation,
  and recreates an accidentally cancelled simulation until it is saved. Native
  ttk Combobox popdown grabs are ignored when Tkinter cannot map their internal
  Tcl window name back to a Python widget.
- Skip step and exit lesson remain available. Resume reruns setup for the stored
  current step. Every dependent step has a prerequisite-reconstruction setup so
  a fresh Tutorial Mode process recreates rows, selections, paper positions,
  replay state, and Strategy Tester evidence before resuming.
- Resume reconstruction trims accidental duplicate indicator rows to the
  lesson's expected one- or two-row shape. Strategy result reconstruction
  recognizes a completed run from its selected symbol/status and never creates
  a duplicate merely because the optional run label was blank.
- Strategy Run validation reads the aggregate's actual `per_symbol` results,
  never the newly selected universe field, so an EMA aggregate cannot
  false-complete the subsequent SMA Run step.
- The watchlist lesson preassigns `tutorial-watchlists.json` inside the isolated
  data root, so its highlighted Save and Close action never opens an export
  file picker.
- Settings reconstruction invokes the dialog's live theme callback and strict
  validation requires both the dialog variable and application theme to differ
  from the lesson baseline before Save and Close can complete.
- The runner covers chart navigation, sessions, credential simulation,
  indicators, drawings, watchlists, scanner, entry/exit rules, one-share paper
  positions, Sandbox replay, both crossover Strategy Tester workflows, report
  interpretation, an isolated written journal reflection, and isolated settings.
- The paper-position lesson opens a temporary `TutorialPositionDialog`. It
  mirrors the real Exits row's strategy variable and invokes the real row's
  Attach callback, keeping symbol/side/quantity/selector/action visible together
  while all state changes still flow through the live position/evaluator stack.
- Entries/Exits and Sandbox use temporary `TutorialActionDialog` surfaces for
  controls that otherwise wrap or fall below narrow side-panel viewports. Their
  labeled buttons delegate directly to the real Arm, Edit Exit Strategies,
  Next-bar, and End-session callbacks.

## Platform/accessibility

- Toplevel transience is skipped on macOS to avoid the documented headless Tk
  `transient()` deadlock.
- Every tutorial Toplevel applies `native_theme.apply_toplevel_theme`; the
  reflection Text widget also uses `apply_text_theme`, so light/dark/high-contrast
  modes never expose a system-default light gutter.
- Layout uses Tk geometry and named fonts, repositions on every validation poll,
  and clamps callouts inside the current screen at resized/scaled geometries.
- Spotlight border and callout do not depend on app theme colors for contrast.
- Copy lives behind catalog keys for future localization.

## Credential simulation

The simulation accepts only the literal placeholder `DEMO-KEY`, performs no
network call, and persists nothing. It exists solely to teach the real workflow
shape safely.

## Journal reflection

`TutorialReflectionDialog` captures one process-focused note and writes it only
to `tutorial_reflection.txt` under the temporary Tutorial Mode data root. The
runtime deletes that root on exit, so the lesson teaches journaling without
altering the normal journal. Save is disabled during the writing step and
enabled only on the Save step; the dialog retains `saved_text` after destruction
so Continue cannot dereference a dead Tk Text widget.
