from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tradinglab.gui.dialog_manager import DialogManager
from tradinglab.gui.tutorial import (
    CredentialSimulationDialog,
    TutorialController,
    TutorialHubDialog,
    TutorialOfferDialog,
    TutorialReflectionDialog,
)
from tradinglab.tutorial.catalog import lesson_by_id
from tradinglab.tutorial.progress import OFFER_VERSION, ProgressStore


@pytest.fixture
def tutorial_progress_path(tmp_path, monkeypatch):
    path = tmp_path / "tutorial_progress.json"
    monkeypatch.setenv("TRADINGLAB_TUTORIAL_PROGRESS_PATH", str(path))
    return path


def _pump(root: tk.Misc, count: int = 5) -> None:
    for _ in range(count):
        root.update_idletasks()
        root.update()


def test_offer_later_does_not_handle_version_and_dont_show_does(
    root,
    tutorial_progress_path,
) -> None:
    dialog = TutorialOfferDialog(root)
    dialog._later()
    assert not tutorial_progress_path.exists()

    dialog = TutorialOfferDialog(root)
    dialog._dont_show()
    progress = ProgressStore().load()
    assert progress.offer_version_handled == OFFER_VERSION
    assert progress.offer_choice == "dont_show"


def test_offer_start_launches_isolated_tutorial(
    root,
    tutorial_progress_path,
    monkeypatch,
) -> None:
    launcher = Mock()
    monkeypatch.setattr("tradinglab.gui.tutorial.launch_tutorial", launcher)
    dialog = TutorialOfferDialog(root)

    dialog._start()

    launcher.assert_called_once_with()
    assert ProgressStore().load().offer_choice == "start"


def test_credential_simulation_accepts_only_placeholder(root) -> None:
    dialog = CredentialSimulationDialog(root)
    try:
        dialog.provider_var.set("Alpaca (simulated)")
        dialog.key_var.set("real-looking-secret")
        dialog.test_button.invoke()
        assert dialog.tested is False
        assert "DEMO-KEY" in dialog.status_var.get()

        dialog.key_var.set("DEMO-KEY")
        dialog.test_button.invoke()
        assert dialog.tested is True
        assert "disabled" not in dialog.save_button.state()
        dialog.save_button.invoke()
        assert dialog.saved is True
    finally:
        if dialog.winfo_exists():
            dialog.destroy()


def test_credential_simulation_releases_real_credentials_grab(root) -> None:
    parent = tk.Toplevel(root)
    parent.title("Configure Credentials")
    dialog = CredentialSimulationDialog(root)
    parent.grab_set()
    controller = TutorialController.__new__(TutorialController)
    controller.app = root
    controller.lesson = lesson_by_id("data-credentials")
    controller.credential_dialog = dialog
    try:
        controller._maintain_credential_simulation()
        assert root.grab_current() is None
        assert dialog.winfo_exists()
    finally:
        if dialog.winfo_exists():
            dialog.destroy()
        parent.destroy()


def test_credential_simulation_ignores_native_combobox_popdown_grab(root) -> None:
    dialog = CredentialSimulationDialog(root)
    controller = TutorialController.__new__(TutorialController)
    controller.app = Mock()
    controller.app.grab_current.side_effect = KeyError("popdown")
    controller.lesson = lesson_by_id("data-credentials")
    controller.credential_dialog = dialog
    try:
        controller._maintain_credential_simulation()
        assert dialog.winfo_exists()
    finally:
        dialog.destroy()


def test_dialog_manager_ignores_descendant_destroy_events(root) -> None:
    manager = DialogManager(root)
    dialog = tk.Toplevel(root)
    child = ttk.Frame(dialog)
    child.pack()
    manager.register("settings", dialog)

    child.destroy()
    _pump(root)

    assert manager.get("settings") is dialog
    dialog.destroy()
    _pump(root)
    assert manager.get("settings") is None


def test_reflection_saves_only_inside_active_data_root(root, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("TRADINGLAB_DATA_DIR", str(tmp_path))
    dialog = TutorialReflectionDialog(root)
    dialog.text_widget.insert("1.0", "The slower average reduced noisy signals.")
    dialog.save_button.invoke()

    assert dialog.saved is True
    assert dialog.text() == "The slower average reduced noisy signals."
    assert (tmp_path / "tutorial_reflection.txt").read_text(
        encoding="utf-8",
    ).strip() == "The slower average reduced noisy signals."


def test_unified_moving_average_ema_is_recognized() -> None:
    config = SimpleNamespace(
        kind_id="ma",
        params={"ma_type": "EMA", "length": 3},
    )
    assert TutorialController._is_ema_config(config) is True


def test_hub_track_switch_keeps_shared_progress_and_reference_search(
    root,
    tutorial_progress_path,
) -> None:
    store = ProgressStore()
    progress = store.load()
    store.set_position(progress, "chart-basics", 1)
    hub = TutorialHubDialog(root)
    try:
        hub._track_var.set("experienced")
        hub._on_track_changed()
        loaded = store.load()
        assert loaded.track == "experienced"
        assert loaded.lessons["chart-basics"].next_step == 1

        store.finish_lesson(loaded, "chart-basics")
        hub.refresh_from_store()
        assert hub._progress.lessons["chart-basics"].status == "completed"

        hub._search_var.set("heatmap")
        _pump(root)
        leaves = [
            item
            for category in hub._reference_tree.get_children("")
            for item in hub._reference_tree.get_children(category)
        ]
        assert leaves == ["reference:heatmaps-quant"]
    finally:
        hub.destroy()


def test_strict_validation_enables_continue_without_auto_advance(
    root,
    tutorial_progress_path,
) -> None:
    chart = tk.Canvas(root, width=500, height=300)
    chart.pack(fill="both", expand=True)
    interval = ttk_combobox = ttk.Combobox(root)
    interval.pack()
    extended = ttk.Checkbutton(root)
    extended.pack()
    root.source_var = tk.StringVar(root, value="tutorial")
    root.ticker_var = tk.StringVar(root, value="OTHER")
    root.interval_var = tk.StringVar(root, value="1d")
    root.prepost_var = tk.BooleanVar(root, value=False)
    root._canvas = SimpleNamespace(get_tk_widget=lambda: chart)
    root._toolbar = SimpleNamespace(
        interval_combo=ttk_combobox,
        prepost_check=extended,
    )
    root._load_data_async = lambda *args, **kwargs: None
    root._open_tutorial_hub = lambda: None

    controller = TutorialController(root)
    controller.start_lesson("chart-basics")
    try:
        assert controller.step_index == 0
        assert "disabled" in controller.callout.continue_button.state()
        root.ticker_var.set("TUT-EMA")
        controller._poll_validation()
        assert controller.step_index == 0
        assert "disabled" not in controller.callout.continue_button.state()
    finally:
        controller.stop_lesson(show_hub=False)


def test_replaying_completed_lesson_preserves_completion(
    root,
    tutorial_progress_path,
) -> None:
    chart = tk.Canvas(root, width=500, height=300)
    chart.pack(fill="both", expand=True)
    interval = ttk.Combobox(root)
    interval.pack()
    extended = ttk.Checkbutton(root)
    extended.pack()
    root.source_var = tk.StringVar(root, value="tutorial")
    root.ticker_var = tk.StringVar(root, value="OTHER")
    root.interval_var = tk.StringVar(root, value="1d")
    root.prepost_var = tk.BooleanVar(root, value=False)
    root._canvas = SimpleNamespace(get_tk_widget=lambda: chart)
    root._toolbar = SimpleNamespace(
        interval_combo=interval,
        prepost_check=extended,
    )
    root._load_data_async = lambda *args, **kwargs: None
    guarded = Mock()
    root._open_tutorial_hub = lambda: SimpleNamespace(guard_actions=guarded)

    store = ProgressStore()
    progress = store.load()
    store.finish_lesson(progress, "chart-basics")
    controller = TutorialController(root)
    controller.start_lesson("chart-basics")

    root.ticker_var.set("TUT-EMA")
    controller._poll_validation()
    controller.callout.continue_button.invoke()
    root.interval_var.set("5m")
    controller._poll_validation()
    controller.callout.continue_button.invoke()
    root.prepost_var.set(True)
    controller._poll_validation()
    controller.callout.continue_button.invoke()

    assert controller.lesson is None
    assert store.load().lessons["chart-basics"].status == "completed"
    guarded.assert_called_once_with()
