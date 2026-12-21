"""Focused real-widget smoke checks for the interactive tutorial."""

from __future__ import annotations

from tests.smoke._helpers import _pump, _pump_until


def _continue_when_ready(app, controller) -> None:
    assert _pump_until(
        app,
        lambda: controller.callout is not None
        and "disabled" not in controller.callout.continue_button.state(),
        timeout=2.0,
    )
    controller.callout.continue_button.invoke()
    _pump(app, 0.05)


def test_tutorial_strict_steps_and_isolated_workflows(app) -> None:
    from tradinglab import data as data_package
    from tradinglab.gui.tutorial import TutorialController
    from tradinglab.tutorial.data import (
        EMA_EXIT_ID,
        EMA_SYMBOL,
        fetch_tutorial_data,
        seed_tutorial_strategies,
    )

    previous_tutorial = data_package.DATA_SOURCES.get("tutorial")
    try:
        data_package.register_source("tutorial", fetch_tutorial_data)
        seed_tutorial_strategies()
        app._entries_tab.refresh()
        app._exits_tab.refresh()

        controller = TutorialController(app)

        # Real chart controls: strict completion enables Continue but never
        # auto-advances.
        controller.start_lesson("chart-basics", step_index=0)
        app.ticker_var.set(EMA_SYMBOL)
        controller._poll_validation()
        assert controller.step_index == 0
        _continue_when_ready(app, controller)
        app.interval_var.set("5m")
        controller._poll_validation()
        _continue_when_ready(app, controller)
        app.prepost_var.set(True)
        controller._poll_validation()
        _continue_when_ready(app, controller)

        # Safe credential simulation: no network or credential store.
        controller.start_lesson("data-credentials", step_index=0)
        dialog = controller.credential_dialog
        credential_window_state = {}

        def verify_real_and_simulation() -> None:
            real_credentials = next(
                child
                for child in app.winfo_children()
                if hasattr(child, "title") and child.title() == "Configure Credentials"
            )
            credential_window_state["real_exists"] = real_credentials.winfo_exists()
            credential_window_state["grab"] = app.grab_current()
            credential_window_state["simulation_exists"] = dialog.winfo_exists()
            real_credentials.destroy()

        app.after(300, verify_real_and_simulation)
        app.after(0, app._on_help_configure_credentials)
        _pump(app, 0.5)
        assert credential_window_state == {
            "real_exists": 1,
            "grab": None,
            "simulation_exists": 1,
        }
        assert dialog.winfo_exists()
        dialog.provider_var.set("Alpaca (simulated)")
        controller._poll_validation()
        _continue_when_ready(app, controller)
        dialog.key_var.set("DEMO-KEY")
        controller._poll_validation()
        _continue_when_ready(app, controller)
        dialog.test_button.invoke()
        controller._poll_validation()
        _continue_when_ready(app, controller)
        dialog.save_button.invoke()
        controller._poll_validation()
        _continue_when_ready(app, controller)

        # Real paper-position attach row: one share and the requested
        # opposite-cross exit strategy.
        controller.start_lesson("paper-position", step_index=0)
        row = controller._position_row()
        assert row is not None
        assert app._position_tracker.get(controller._position_id).qty_open == 1
        row._strategy_var.set("Tutorial - 3/8 EMA opposite cross")
        controller._poll_validation()
        _continue_when_ready(app, controller)
        row._attach_btn.invoke()
        controller._poll_validation()
        _continue_when_ready(app, controller)
        attached = app._exit_evaluator.attached_strategy(controller._position_id)
        assert attached is not None and attached.id == EMA_EXIT_ID
    finally:
        controller = locals().get("controller")
        if controller is not None:
            controller.stop_lesson(show_hub=False)
        hub = getattr(app, "_tutorial_hub", None)
        if hub is not None:
            try:
                hub._close()
            except Exception:
                pass
        if previous_tutorial is None:
            data_package.unregister_source("tutorial")
        else:
            data_package.DATA_SOURCES["tutorial"] = previous_tutorial


def test_tutorial_strategy_tester_lessons_complete_with_trades(app) -> None:
    from tradinglab import data as data_package
    from tradinglab.gui.tutorial import TutorialController
    from tradinglab.tutorial.data import (
        EMA_SYMBOL,
        SMA_SYMBOL,
        fetch_tutorial_data,
        seed_tutorial_strategies,
    )

    previous_tutorial = data_package.DATA_SOURCES.get("tutorial")
    previous_yfinance = data_package.DATA_SOURCES.get("yfinance")

    def select_value(combo, variable, name: str) -> None:
        value = next(item for item in combo.cget("values") if name in item)
        variable.set(value)
        combo.event_generate("<<ComboboxSelected>>")

    try:
        data_package.register_source("tutorial", fetch_tutorial_data)
        data_package.register_source("yfinance", fetch_tutorial_data)
        seed_tutorial_strategies()
        controller = TutorialController(app)

        for lesson_id, symbol, interval, entry_name, exit_name in (
            (
                "strategy-test-ema",
                EMA_SYMBOL,
                "5m",
                "Tutorial - 3/8 EMA cross (long)",
                "Tutorial - 3/8 EMA opposite cross",
            ),
            (
                "strategy-test-sma",
                SMA_SYMBOL,
                "1d",
                "Tutorial - 20/50 SMA cross (long)",
                "Tutorial - 20/50 SMA opposite cross",
            ),
        ):
            controller.start_lesson(lesson_id, step_index=0)
            tab = app._strategy_tab
            select_value(tab._cb_entry, tab._var_entry_id, entry_name)
            controller._poll_validation()
            _continue_when_ready(app, controller)
            select_value(tab._cb_exit, tab._var_exit_id, exit_name)
            controller._poll_validation()
            _continue_when_ready(app, controller)

            tab._var_universe_kind.set("symbols")
            tab._on_universe_kind_change()
            tab._var_universe_symbols.set(symbol)
            tab._var_user_label.set(f"Tutorial {symbol}")
            tab._var_screenshots.set(False)
            controller._poll_validation()
            _continue_when_ready(app, controller)

            tab._var_interval.set(interval)
            tab._cb_interval.event_generate("<<ComboboxSelected>>")
            controller._poll_validation()
            _continue_when_ready(app, controller)

            controller._poll_validation()
            assert "disabled" in controller.callout.continue_button.state()
            tab._btn_run.invoke()
            completed = _pump_until(
                app,
                lambda tab=tab: tab._current_aggregate is not None
                and tab._current_aggregate.trade_count > 0
                and tab._var_status.get().startswith("Done."),
                timeout=30.0,
            )
            assert completed, (
                tab._var_status.get(),
                tab._worker_result,
                tab._var_entry_id.get(),
                tab._var_exit_id.get(),
            )
            controller._poll_validation()
            _continue_when_ready(app, controller)
            review_button = controller._resolve_target("strategy.review-button")
            assert review_button is not None
            review_button.invoke()
            controller._poll_validation()
            _continue_when_ready(app, controller)
    finally:
        controller = locals().get("controller")
        if controller is not None:
            controller.stop_lesson(show_hub=False)
        hub = getattr(app, "_tutorial_hub", None)
        if hub is not None:
            try:
                hub._close()
            except Exception:
                pass
        if previous_tutorial is None:
            data_package.unregister_source("tutorial")
        else:
            data_package.DATA_SOURCES["tutorial"] = previous_tutorial
        if previous_yfinance is not None:
            data_package.DATA_SOURCES["yfinance"] = previous_yfinance


def test_chart_lesson_closes_strategy_tester_popup(app) -> None:
    from tradinglab.gui.tutorial import TutorialController

    app._on_open_strategy_dialog()
    dialog = app._strategy_dialog
    assert dialog is not None and dialog.winfo_exists()

    controller = TutorialController(app)
    controller.start_lesson("chart-basics", step_index=0)
    try:
        assert app._strategy_dialog is None
        assert app._strategy_tab is None
        assert not dialog.winfo_exists()
    finally:
        controller.stop_lesson(show_hub=False)


def test_tutorial_sandbox_dialog_and_replay_controls_are_reachable(app) -> None:
    from tradinglab import data as data_package
    from tradinglab.gui.tutorial import TutorialController
    from tradinglab.tutorial.data import fetch_tutorial_data

    previous_tutorial = data_package.DATA_SOURCES.get("tutorial")
    try:
        data_package.register_source("tutorial", fetch_tutorial_data)
        controller = TutorialController(app)
        controller.start_lesson("sandbox-replay", step_index=0)

        random_button = controller._resolve_target("sandbox.random-date")
        assert random_button is not None
        random_button.invoke()
        controller._poll_validation()
        _continue_when_ready(app, controller)

        start_button = controller._resolve_target("sandbox.start")
        assert start_button is not None
        start_button.invoke()
        assert _pump_until(app, app._is_sandbox_active, timeout=5.0)
        controller._poll_validation()
        _continue_when_ready(app, controller)

        next_button = controller._resolve_target("sandbox.next")
        assert next_button is not None
        next_button.invoke()
        controller._poll_validation()
        _continue_when_ready(app, controller)

        end_button = controller._resolve_target("sandbox.end")
        assert end_button is not None
        end_button.invoke()
        assert _pump_until(app, lambda: not app._is_sandbox_active(), timeout=5.0)
        controller._poll_validation()
        _continue_when_ready(app, controller)
    finally:
        controller = locals().get("controller")
        if controller is not None:
            controller.stop_lesson(show_hub=False)
        hub = getattr(app, "_tutorial_hub", None)
        if hub is not None:
            try:
                hub._close()
            except Exception:
                pass
        if previous_tutorial is None:
            data_package.unregister_source("tutorial")
        else:
            data_package.DATA_SOURCES["tutorial"] = previous_tutorial


def test_settings_lesson_shortcut_reuses_single_dialog(app) -> None:
    from tradinglab.gui.tutorial import TutorialController

    baseline = bool(app.dark_var.get())
    controller = TutorialController(app)
    controller.start_lesson("configuration", step_index=0)
    first = app._dialog_mgr.get("settings")
    assert first is not None
    app._on_accel_settings()
    second = app._dialog_mgr.get("settings")
    try:
        assert second is first
        assert first.winfo_exists()
        assert sum(
            child.winfo_exists() and child.title() == "Settings"
            for child in app.winfo_children()
            if hasattr(child, "title")
        ) == 1
        controller._setup_settings_changed()
        assert controller._validate("settings:theme-changed")
        first._on_ok()
        assert controller._validate("settings:closed")
    finally:
        controller.stop_lesson(show_hub=False)
        if first.winfo_exists():
            first._on_cancel()
        app.dark_var.set(baseline)
        app._apply_theme()


def test_tutorial_watchlist_saves_without_file_picker(
    app,
    monkeypatch,
    tmp_path,
) -> None:
    from tradinglab.gui.tutorial import TutorialController

    monkeypatch.setenv("TRADINGLAB_DATA_DIR", str(tmp_path))

    def unexpected_picker(**_kwargs):
        raise AssertionError("tutorial watchlist should have an isolated save path")

    monkeypatch.setattr(
        "tradinglab.gui.config_manager.filedialog.asksaveasfilename",
        unexpected_picker,
    )
    controller = TutorialController(app)
    controller.start_lesson("watchlists", step_index=0)
    try:
        controller._setup_watchlist_ensure_symbols()
        target = controller._resolve_target("watchlist.save")
        path = app._watchlists.loaded_path()
        assert target is not None
        assert path is not None and path.name == "tutorial-watchlists.json"
        target.invoke()
        assert not target.winfo_exists()
        assert path.is_file()
    finally:
        controller.stop_lesson(show_hub=False)


def test_indicator_resume_trims_duplicate_rows(app) -> None:
    from tradinglab.gui.tutorial import TutorialController

    controller = TutorialController(app)
    controller.start_lesson("moving-averages", step_index=0)
    dialog = app._indicator_dialog
    try:
        dialog._on_click_add()
        dialog._on_click_add()
        assert len(app._indicator_manager.list()) == 2
        controller._setup_indicators_ensure_one()
        assert len(app._indicator_manager.list()) == 1

        dialog._on_click_add()
        dialog._on_click_add()
        controller._setup_indicators_ensure_two()
        assert len(app._indicator_manager.list()) == 2
    finally:
        controller.stop_lesson(show_hub=False)
        if dialog.winfo_exists():
            dialog.destroy()
