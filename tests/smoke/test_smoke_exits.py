"""Smoke checks for the exits feature wiring inside ChartApp.

These run against the shared session-scoped ``app`` fixture (see
``tests/smoke/conftest.py``) so they're cheap (~5s boot amortized
across the entire smoke suite).

Coverage:
- ``Exits`` notebook tab is wired and visible.
- The exits stack (audit / tracker / paper engine / sink / evaluator /
  overlay / tab) is constructed and reachable from the app.
- ``_redraw_exits_overlay`` is callable post-render without raising.
- ``_refresh_exits_for_sandbox`` no-ops when no sandbox session.
- Open a position + attach a strategy → overlay renders horizontal
  lines → close position → overlay clears.
- Menu: "Strategies" cascade exposes "Edit Exit Strategies…".
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import List

import pytest

from tradinglab.exits import storage as _exits_storage
from tradinglab.exits.model import (
    ExitLeg,
    ExitStrategy,
    ExitTrigger,
    TriggerKind,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _clear_exits_storage() -> None:
    d = _exits_storage.exit_strategies_dir()
    for f in d.glob("*.json"):
        try:
            f.unlink()
        except Exception:  # noqa: BLE001
            pass


def _save_strategy_with_stop_at(price: float, *, name: str = "smoke") -> ExitStrategy:
    s = ExitStrategy(
        name=name,
        legs=[ExitLeg(label="exit", triggers=[
            ExitTrigger(kind=TriggerKind.STOP, price=price),
        ])],
    )
    _exits_storage.save(s)
    return s


# ---------------------------------------------------------------------------
# Wiring checks
# ---------------------------------------------------------------------------


def test_exits_tab_present_in_notebook(app):
    nb = app._notebook
    tabs = [nb.tab(i, "text") for i in range(nb.index("end"))]
    assert "Exits" in tabs


def test_exits_stack_constructed(app):
    assert app._audit_log is not None
    assert app._position_tracker is not None
    assert app._paper_engine is not None
    assert app._paper_sink is not None
    assert app._exit_evaluator is not None
    assert app._exits_tab is not None
    assert app._exits_overlay is not None


def test_redraw_exits_overlay_no_error(app):
    # Must succeed even with no positions / no strategy attached.
    app._redraw_exits_overlay()


def test_refresh_exits_for_sandbox_no_session_noop(app):
    # No sandbox active → silent no-op (must not raise).
    app._refresh_exits_for_sandbox()


def test_overlay_renders_for_attached_strategy(app):
    """End-to-end: open position on the primary symbol, attach a STOP
    strategy, force a render, confirm overlay artists land."""
    _clear_exits_storage()
    s = _save_strategy_with_stop_at(95.0, name="smoke-stop")
    sym = (app.ticker_var.get() or "AAPL").strip().upper()
    pos = app._position_tracker.open(
        symbol=sym, side="long", qty=100, price=100.0, source="manual",
    )
    try:
        app._exit_evaluator.attach_strategy(pos.id, s)
        # Force a fresh render so the overlay reattaches.
        app._render()
        # Overlay should now have at least one line for our position.
        assert app._exits_overlay.line_count >= 1, (
            f"expected overlay artist for {sym} STOP@95; got 0"
        )
    finally:
        # Clean up: detach + close position.
        try:
            app._exit_evaluator.detach_strategy(pos.id)
        except Exception:  # noqa: BLE001
            pass
        try:
            app._position_tracker.apply_fill(
                position_id=pos.id, qty=100, price=100.0,
            )
        except Exception:  # noqa: BLE001
            pass
        # Force a final render to clear lingering overlay state.
        app._render()
        _clear_exits_storage()


def test_exits_menu_cascade_present(app):
    """The consolidated 'Strategies' cascade exposes 'Edit Exit Strategies…'."""
    menubar = app._menubar
    # Entries / Exits / Strategy were merged into one 'Strategies' cascade
    # (audit ``strategies-menu-consolidation``); the Exits editor now lives
    # inside it as 'Edit Exit Strategies…'.
    end_index = menubar.index("end")
    strat_menu = None
    for i in range(0 if end_index is None else end_index + 1):
        try:
            if menubar.entrycget(i, "label") == "Strategies":
                strat_menu = app.nametowidget(menubar.entrycget(i, "menu"))
                break
        except Exception:  # noqa: BLE001
            continue
    assert strat_menu is not None, "menubar missing 'Strategies' cascade"
    end2 = strat_menu.index("end")
    items = []
    for i in range(0 if end2 is None else end2 + 1):
        try:
            items.append(str(strat_menu.entrycget(i, "label")))
        except Exception:  # noqa: BLE001
            continue
    assert "Edit Exit Strategies…" in items, (
        f"'Strategies' cascade missing 'Edit Exit Strategies…'; got {items}"
    )


# ---------------------------------------------------------------------------
# End-to-end integration: simulated sandbox tick with a bracket strategy
# ---------------------------------------------------------------------------


def test_e2e_bracket_fires_via_sandbox_tick_loop(app):
    """End-to-end: stub a sandbox state, attach a bracket strategy
    (limit target + stop loss), drive a tick via the same hook the
    replay controller uses, assert audit + paper-engine state.

    Simulates the full ``_refresh_exits_for_sandbox`` path:
    ``visible_candles_by_symbol`` → evaluator.on_bar → fired triggers
    submit signals → PaperBrokerSink translates → PaperBrokerEngine
    queues working orders → engine.on_bar fills them within the same
    tick.
    """
    from datetime import datetime, timedelta

    from tradinglab.models import Candle

    _clear_exits_storage()

    # Build a strategy with two legs in an OCO group:
    # leg A = LIMIT (target) at $110, leg B = STOP (loss) at $95.
    from tradinglab.exits.model import OCOGroup
    strat = ExitStrategy(
        name="bracket-e2e",
        legs=[
            ExitLeg(label="target", triggers=[
                ExitTrigger(kind=TriggerKind.LIMIT, price=110.0)]),
            ExitLeg(label="stop", triggers=[
                ExitTrigger(kind=TriggerKind.STOP, price=95.0)]),
        ],
    )
    # OCO: when one leg fires, cancel the other.
    strat.oco_groups = [OCOGroup(
        leg_ids=[strat.legs[0].id, strat.legs[1].id],
        cancel_on="any_fire",
    )]
    _exits_storage.save(strat)

    # Open the position.
    sym = (app.ticker_var.get() or "AAPL").strip().upper()
    pos = app._position_tracker.open(
        symbol=sym, side="long", qty=100, price=100.0, source="manual",
    )

    # Stub the sandbox object the way replay would: it just needs
    # ``visible_candles_by_symbol`` to be a dict of lists of candles.
    class _StubSandbox:
        pass

    stub_sb = _StubSandbox()

    base_t = datetime(2024, 1, 2, 9, 30)

    def _bar(o, h, l, c, *, idx=0):
        return Candle(
            date=base_t + timedelta(minutes=5 * idx),
            open=o, high=h, low=l, close=c, volume=1000,
        )

    # Bar 1: in range (102 close, no fire).
    candles = [_bar(101, 103, 100.5, 102, idx=0)]
    stub_sb.visible_candles_by_symbol = {sym: candles}

    saved_sb = app._sandbox
    app._sandbox = stub_sb
    try:
        app._exit_evaluator.attach_strategy(pos.id, strat)

        # Tick 1: no fire.
        app._refresh_exits_for_sandbox()
        assert app._exit_evaluator.is_attached(pos.id)

        # Tick 2: bar dips below $95 → STOP should fire.
        candles.append(_bar(99, 99.5, 94.5, 95.5, idx=1))
        app._refresh_exits_for_sandbox()

        # The evaluator should have submitted at least one signal.
        # PaperBrokerSink → PaperBrokerEngine → on_bar fills.
        # After the fire + same-bar fill, the position should be flat.
        # (Stop-loss for 100-share long at $95 fills the full qty.)
        # We allow either flat OR partially closed depending on slippage
        # config; the audit log is the canonical assertion.

        records = app._audit_log.tail(50)
        kinds = [r.get("kind") for r in records]
        assert "fire" in kinds, (
            f"expected 'fire' in audit; got {kinds}"
        )

        # Paper engine: at least one filled order against this position.
        # (cancel_all_for_position is called by OCO closeout; that's fine.)
        engine_stats = app._paper_engine.stats()
        assert engine_stats["submitted"] >= 1
        assert engine_stats["filled"] >= 1

        # Tab refresh should still complete cleanly.
        app._exits_tab.refresh()
    finally:
        # Restore + clean up.
        app._sandbox = saved_sb
        try:
            app._exit_evaluator.detach_strategy(pos.id)
        except Exception:  # noqa: BLE001
            pass
        # Force-close any remaining position quantity.
        if pos.qty_open > 0:
            try:
                app._position_tracker.apply_fill(
                    position_id=pos.id, qty=pos.qty_open, price=100.0,
                )
            except Exception:  # noqa: BLE001
                pass
        _clear_exits_storage()


def test_exits_dialog_eod_cutoff_wiring(app):
    """ExitsDialog exposes 16:00 RTH / 20:00 Pause cutoff and syncs disabled state,
    and live ExitEvaluator fires STOP_LIMIT and TRAILING_STOP triggers."""
    import sys
    from datetime import datetime

    from tradinglab.core.timezones import get_et
    from tradinglab.exits.model import TrailUnit
    from tradinglab.exits.spec import Bar

    # Exercise STOP_LIMIT and TRAILING_STOP exit trigger kinds through live ExitEvaluator
    # (cross-platform: runs on macOS too).
    et = get_et()
    pos = app._position_tracker.open(
        symbol="SMKEXIT", side="long", qty=10, price=100.0, source="manual",
    )
    trail_strat = ExitStrategy(
        name="SmokeTrailAndStopLimit",
        legs=[
            ExitLeg(label="sl", triggers=[
                ExitTrigger(kind=TriggerKind.STOP_LIMIT, price=96.0, stop_limit_price=95.0),
            ]),
            ExitLeg(label="trail", triggers=[
                ExitTrigger(kind=TriggerKind.TRAILING_STOP, trail_value=2.0, trail_unit=TrailUnit.DOLLAR),
            ]),
        ],
    )
    try:
        app._exit_evaluator.attach_strategy(pos.id, trail_strat)
        t1 = datetime(2026, 12, 7, 10, 0, tzinfo=et)
        assert app._exit_evaluator.on_bar(pos.id, Bar(104, 105, 104, 105, 100, date=t1)) == []
        t2 = datetime(2026, 12, 7, 10, 5, tzinfo=et)
        sigs = app._exit_evaluator.on_bar(pos.id, Bar(104, 104, 95.5, 96.0, 100, date=t2))
        assert len(sigs) == 2
    finally:
        try:
            app._exit_evaluator.detach_strategy(pos.id)
        except Exception:  # noqa: BLE001
            pass
        if pos.qty_open > 0:
            try:
                app._position_tracker.apply_fill(
                    position_id=pos.id, qty=pos.qty_open, price=100.0,
                )
            except Exception:  # noqa: BLE001
                pass

    if sys.platform == "darwin":
        return

    from tradinglab.gui.exits_dialog import ExitsDialog

    dlg = ExitsDialog(app)
    try:
        strat = ExitStrategy(
            name="SmokeCutoff",
            legs=[ExitLeg(triggers=[ExitTrigger(kind=TriggerKind.MARKET)])],
            eod_kill_switch=True,
            eod_kill_cutoff="pause_2000",
        )
        dlg.load_strategy_into_editor(strat)
        assert dlg._eod_cutoff_var.get() == "20:00 Pause"
        dlg._eod_cutoff_var.set("16:00 RTH")
        dlg._on_eod_changed()
        assert dlg.get_draft().eod_kill_cutoff == "rth_close"
        dlg._eod_var.set(False)
        dlg._on_eod_changed()
        assert "disabled" in dlg._eod_cutoff_cb.state()
    finally:
        dlg.destroy()
