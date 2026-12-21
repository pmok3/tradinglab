# `tutorial/progress.py` — Persistent tutorial progress

Last updated: 2026-12-18

## Purpose

Persists first-run-offer state, selected track, per-lesson status, resume step,
and skipped-step ids in `tutorial_progress.json`.

## Storage

- Default: `paths.app_data_dir() / "tutorial_progress.json"`.
- Tutorial child processes receive the normal installation's explicit path via
  `TRADINGLAB_TUTORIAL_PROGRESS_PATH`; all other tutorial data remains isolated.
- Writes use `core.io_helpers.atomic_write_json`.
- Tutorial progress is never placed in `settings` and is therefore excluded from
  configuration import/export.

## Behavior

- Offer version `1` is handled only by Start or Do not show again. Later leaves
  the offer pending for the next launch.
- Tracks validate against the catalog's two supported values.
- Resume stores the index of the current step. Re-entering a lesson reruns that
  step's setup, implementing restart-at-current-step semantics.
- Steps and whole lessons may be skipped. A lesson with any skipped step finishes
  with status `skipped`, not `completed`.
- Catalog lesson-version changes reset only the changed lesson. Removed lessons
  are discarded; unknown/corrupt fields fail safely to defaults.
