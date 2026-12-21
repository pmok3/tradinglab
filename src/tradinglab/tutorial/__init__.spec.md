# `tutorial/__init__.py` — Tutorial package surface

Last updated: 2026-12-18

## Purpose

Exports the declarative lesson/reference catalog, versioned progress store, and
isolated Tutorial Mode launcher without importing Tk.

## Public API

- `LESSONS`, `REFERENCE_ENTRIES`, `Lesson`, `Step`, `ReferenceEntry`
- `TutorialProgress`, `ProgressStore`
- `is_tutorial_mode()`, `launch_tutorial(lesson_id="")`

## Invariants

- Importing this package does not construct a GUI or launch a process.
- Tutorial progress is separate from the explicit TradingLab configuration store.
