# `tutorial/catalog.py` — Declarative tutorial and reference catalog

Last updated: 2026-12-20

## Purpose

Defines the ordered micro-lessons, strict-validation step identifiers, English
copy, learning-track variants, and searchable feature-reference entries used by
the tutorial UI.

## Contracts

- Tracks are `beginner` and `experienced`; both execute identical actions and
  share completion progress. Every step supplies a condensed
  `<body_key>.experienced` override with one app/trading rationale.
- Every lesson and step id is globally unique.
- Every lesson has a positive integer `version`. Increasing it reopens only that
  lesson through `ProgressStore` reconciliation.
- Steps name setup, target, and validator ids; the catalog never imports Tk or
  application objects.
- Multi-control workflows are split into one visible action per step (provider
  key/test/save, indicator add/configure, watchlist create/add/save, Strategy
  Tester entry/exit/symbol/interval/run/results, Sandbox date/start/next/end).
- Dependent steps declare reconstruction setup ids so resume can recreate prior
  state in a fresh isolated process.
- `REFERENCE_ENTRIES` covers guided feature families plus compare/ratio charts,
  events, heatmaps/Quant, diagnostics, exports, and other reference-only areas.
- Chart/data copy explains that `TUT-*` display bars are locally derived from
  AMD/NVDA through yfinance when online, retain deterministic offline fallback,
  and do not bundle source bars. The chart lesson itself carries the complete
  disclosure rather than requiring a Feature Reference search.
- The symbol-entry copy identifies the large candle chart as the keyboard input
  target and warns that the toolbar Ticker value is display-only.
- `reference_matches(query)` is case-insensitive and searches titles, bodies,
  menu paths, ids, and keywords.
- `validate_catalog()` returns all structural errors rather than raising on the
  first one.

## Localization

User-facing lesson chrome and copy are addressed by keys in the English table.
Adding a locale can preserve the catalog structure and supply another key table.
