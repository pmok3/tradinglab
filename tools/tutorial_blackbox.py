"""Capture every learner-facing tutorial step without reading implementation code.

The harness opens the real Tutorial Mode ChartApp, visits each declarative step,
and saves one screenshot of the TradingLab toplevel containing the callout plus
a JSON report of the visible text and geometry. It never captures the full
desktop.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any


def _pump(app: Any, seconds: float = 0.2) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.update_idletasks()
        app.update()
        time.sleep(0.01)


def _grab_window_image(window: Any):
    from PIL import ImageGrab

    window.update_idletasks()
    if os.name == "nt":
        try:
            if window.winfo_class() in ("Tk", "Toplevel"):
                return ImageGrab.grab(window=window.winfo_id())
        except (AttributeError, OSError, TypeError):
            pass
        try:
            import ctypes

            dpi = ctypes.windll.user32.GetDpiForWindow(window.winfo_id())
            scale = max(1.0, float(dpi) / 96.0)
            x = round(window.winfo_rootx() * scale)
            y = round(window.winfo_rooty() * scale)
            width = round(max(1, window.winfo_width()) * scale)
            height = round(max(1, window.winfo_height()) * scale)
            return ImageGrab.grab(
                bbox=(x, y, x + width, y + height),
                all_screens=True,
            )
        except (AttributeError, OSError, TypeError):
            pass
    x = window.winfo_rootx()
    y = window.winfo_rooty()
    width = max(1, window.winfo_width())
    height = max(1, window.winfo_height())
    return ImageGrab.grab(
        bbox=(x, y, x + width, y + height),
        all_screens=True,
    )


def _capture_window(window: Any, path: Path) -> str:
    try:
        image = _grab_window_image(window)
        image.save(path)
        return ""
    except Exception as exc:  # noqa: BLE001
        return str(exc)


def _capture_windows(windows: list[Any], path: Path) -> str:
    """Composite only the supplied TradingLab windows onto a blank image."""
    try:
        from PIL import Image

        host_window = windows[0]
        host_image = _grab_window_image(host_window).convert("RGB")
        captures = [host_image]
        for window in windows[1:]:
            try:
                same_host = window.winfo_toplevel() is host_window
            except Exception:  # noqa: BLE001
                same_host = False
            if same_host and window is not host_window:
                host_window.update_idletasks()
                scale_x = host_image.width / max(1, host_window.winfo_width())
                scale_y = host_image.height / max(1, host_window.winfo_height())
                rel_x = window.winfo_rootx() - host_window.winfo_rootx()
                rel_y = window.winfo_rooty() - host_window.winfo_rooty()
                pad = 12
                left = max(0, round(rel_x * scale_x) - pad)
                top = max(0, round(rel_y * scale_y) - pad)
                right = min(
                    host_image.width,
                    round((rel_x + window.winfo_width()) * scale_x) + pad,
                )
                bottom = min(
                    host_image.height,
                    round((rel_y + window.winfo_height()) * scale_y) + pad,
                )
                captures.append(host_image.crop((left, top, right, bottom)))
            else:
                captures.append(_grab_window_image(window).convert("RGB"))
        if len(captures) == 1:
            captures[0].save(path)
            return ""
        host, *side = captures
        normalized = []
        for image in side:
            if image.width < 500:
                scale = min(4.0, 500.0 / max(1, image.width))
                image = image.resize(
                    (round(image.width * scale), round(image.height * scale)),
                )
            normalized.append(image)
        gap = 12
        side_width = max(image.width for image in normalized)
        side_height = sum(image.height for image in normalized) + gap * (len(normalized) - 1)
        width = host.width + gap + side_width
        height = max(host.height, side_height)
        composite = Image.new("RGB", (width, height), "#303030")
        composite.paste(host, (0, 0))
        y = 0
        for image in normalized:
            composite.paste(image, (host.width + gap, y))
            y += image.height + gap
        composite.save(path)
        return ""
    except Exception as exc:  # noqa: BLE001
        return str(exc)


def _close_child_windows(app: Any) -> None:
    import tkinter as tk

    windows = []

    def walk(widget):
        for child in widget.winfo_children():
            walk(child)
            if isinstance(child, tk.Toplevel):
                windows.append(child)

    walk(app)
    for window in windows:
        try:
            window.destroy()
        except tk.TclError:
            pass


def _run_strategy_example(app: Any, step_id: str) -> None:
    tab = app._strategy_tab
    ema = step_id.startswith("ema_test")
    entry_name = (
        "Tutorial - 3/8 EMA cross (long)"
        if ema else "Tutorial - 20/50 SMA cross (long)"
    )
    exit_name = (
        "Tutorial - 3/8 EMA opposite cross"
        if ema else "Tutorial - 20/50 SMA opposite cross"
    )
    symbol = "TUT-EMA" if ema else "TUT-SMA"
    interval = "5m" if ema else "1d"
    tab._var_entry_id.set(
        next(value for value in tab._cb_entry.cget("values") if entry_name in value),
    )
    tab._var_exit_id.set(
        next(value for value in tab._cb_exit.cget("values") if exit_name in value),
    )
    tab._var_universe_kind.set("symbols")
    tab._on_universe_kind_change()
    tab._var_universe_symbols.set(symbol)
    tab._var_interval.set(interval)
    tab._var_user_label.set(f"Tutorial {symbol}")
    tab._var_screenshots.set(False)
    tab._btn_run.invoke()
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        _pump(app, 0.1)
        if (
            tab._current_aggregate is not None
            and tab._current_aggregate.trade_count > 0
            and tab._var_status.get().startswith("Done.")
        ):
            return
    raise RuntimeError(f"Tutorial Strategy Tester run did not finish: {step_id}")


def run(track: str, output: Path) -> int:
    output.mkdir(parents=True, exist_ok=True)
    isolated_root = Path(tempfile.mkdtemp(prefix="TradingLab-Tutorial-Blackbox-"))
    progress_path = output / "tutorial_progress.json"
    os.environ["TRADINGLAB_TUTORIAL_MODE"] = "1"
    os.environ["TRADINGLAB_TUTORIAL_ROOT"] = str(isolated_root)
    os.environ["TRADINGLAB_DATA_DIR"] = str(isolated_root)
    os.environ["TRADINGLAB_CACHE_DIR"] = str(isolated_root)
    os.environ["TRADINGLAB_TUTORIAL_PROGRESS_PATH"] = str(progress_path)
    os.environ["TRADINGLAB_STARTUP_SOURCE"] = "tutorial"
    os.environ["TRADINGLAB_NO_SPLASH"] = "1"
    os.environ["TRADINGLAB_PREFETCH_SCHEDULER"] = "off"
    os.environ["PYTEST_CURRENT_TEST"] = "tutorial-blackbox"

    import tkinter as tk

    tk.Variable.__del__ = lambda self: None  # type: ignore[assignment]
    tk.Image.__del__ = lambda self: None  # type: ignore[assignment]

    from tradinglab.app import ChartApp
    from tradinglab.gui.tutorial import TutorialOfferDialog
    from tradinglab.tutorial.catalog import LESSONS
    from tradinglab.tutorial.progress import ProgressStore
    from tradinglab.tutorial.runtime import configure_tutorial_process

    configure_tutorial_process()
    app = ChartApp()
    app.deiconify()
    try:
        app.state("zoomed")
    except Exception:  # noqa: BLE001
        screen_w = max(800, app.winfo_screenwidth())
        screen_h = max(600, app.winfo_screenheight())
        app.geometry(f"{max(800, screen_w - 80)}x{max(600, screen_h - 100)}+20+20")
    _pump(app, 0.8)
    progress_store = ProgressStore(progress_path)
    progress = progress_store.load()
    progress_store.set_track(progress, track)
    controller = app._tutorial_controller
    if controller is None:
        app._initialize_tutorial_mode()
        controller = app._tutorial_controller
    offer = TutorialOfferDialog(app, store=progress_store, progress=progress_store.load())
    _pump(app, 0.2)
    offer_error = _capture_window(offer, output / "00-first-run-offer.png")
    offer._later()
    hub = getattr(app, "_tutorial_hub", None)
    hub_error = ""
    if hub is not None:
        hub._track_var.set(track)
        hub._on_track_changed()
        hub.deiconify()
        _pump(app, 0.2)
        hub_error = _capture_window(hub, output / "00-tutorial-hub.png")
        hub._hub_notebook.select(1)
        _pump(app, 0.1)
        reference_error = _capture_window(
            hub,
            output / "00-tutorial-reference.png",
        )
        hub._hub_notebook.select(0)
    else:
        reference_error = ""
    if hub is not None:
        hub._close()
    report: list[dict[str, Any]] = []
    try:
        for lesson in LESSONS:
            progress_store.reset_lesson(progress_store.load(), lesson.id)
            controller.start_lesson(lesson.id, step_index=0)
            for step_index, step in enumerate(lesson.steps):
                _pump(app, 0.35)
                callout = controller.callout
                target = controller._resolve_target(step.target)
                host = target.winfo_toplevel() if target is not None else app
                screenshot = output / f"{lesson.id}__{step_index + 1:02d}__{step.id.replace('.', '-')}.png"
                capture_windows = [host]
                if target is not None and target is not host:
                    capture_windows.append(target)
                if callout is not None:
                    capture_windows.append(callout)
                capture_error = _capture_windows(capture_windows, screenshot)
                record = {
                    "lesson_id": lesson.id,
                    "lesson_title": (
                        callout._title_var.get().split(" - ", 1)[0]
                        if callout is not None else ""
                    ),
                    "step_id": step.id,
                    "step_number": step_index + 1,
                    "title": callout._title_var.get() if callout is not None else "",
                    "body": callout._body_var.get() if callout is not None else "",
                    "goal": callout._expected_var.get() if callout is not None else "",
                    "target_id": step.target,
                    "target_found": target is not None,
                    "target_mapped": bool(target and target.winfo_ismapped()),
                    "target_class": target.winfo_class() if target is not None else "",
                    "host_title": host.title(),
                    "callout_mapped": bool(callout and callout.winfo_ismapped()),
                    "screenshot": screenshot.name if not capture_error else "",
                    "capture_error": capture_error,
                }
                report.append(record)
                if step.id in ("ema_test.run", "sma_test.run"):
                    _run_strategy_example(app, step.id)
                controller._skip()
                _pump(app, 0.1)
            hub = getattr(app, "_tutorial_hub", None)
            if hub is not None:
                hub._close()
            _close_child_windows(app)
            _pump(app, 0.05)
    finally:
        controller.stop_lesson(show_hub=False)
        app._on_close()
        shutil.rmtree(isolated_root, ignore_errors=True)
    (output / "report.json").write_text(
        json.dumps(
            {
                "track": track,
                "steps": report,
                "all_targets_found": all(item["target_found"] for item in report),
                "all_targets_mapped": all(item["target_mapped"] for item in report),
                "all_callouts_mapped": all(item["callout_mapped"] for item in report),
                "capture_errors": [
                    error
                    for error in (
                        offer_error,
                        hub_error,
                        reference_error,
                        *(item["capture_error"] for item in report),
                    )
                    if error
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture TradingLab tutorial steps.")
    parser.add_argument(
        "--track",
        choices=("beginner", "experienced"),
        required=True,
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    return run(args.track, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
