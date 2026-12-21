"""First-run offer, tutorial hub, spotlight runner, and app integration."""

from __future__ import annotations

import os
import sys
import time
import tkinter as tk
from collections.abc import Callable, Iterator
from datetime import datetime, timezone
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any

from ..tutorial.catalog import (
    LESSONS,
    TRACKS,
    Lesson,
    Step,
    lesson_by_id,
    reference_matches,
    text,
)
from ..tutorial.data import (
    EMA_ENTRY_ID,
    EMA_SYMBOL,
    SMA_SYMBOL,
    fetch_tutorial_data,
)
from ..tutorial.progress import OFFER_VERSION, ProgressStore, TutorialProgress
from ..tutorial.runtime import TUTORIAL_LESSON_ENV, is_tutorial_mode, launch_tutorial
from .native_theme import apply_text_theme, apply_toplevel_theme, current_theme


def _safe_transient(window: tk.Toplevel, parent: tk.Misc) -> None:
    if sys.platform == "darwin":
        return
    try:
        window.transient(parent)
    except tk.TclError:
        pass


def _center_on_parent(
    window: tk.Toplevel,
    parent: tk.Misc,
    *,
    width: int,
    height: int,
) -> None:
    window.update_idletasks()
    screen_w = max(1, window.winfo_screenwidth())
    screen_h = max(1, window.winfo_screenheight())
    width = min(max(1, width), screen_w)
    height = min(max(1, height), screen_h)
    try:
        px = parent.winfo_rootx()
        py = parent.winfo_rooty()
        pw = max(1, parent.winfo_width())
        ph = max(1, parent.winfo_height())
    except tk.TclError:
        px = py = 0
        pw, ph = screen_w, screen_h
    x = max(0, min(screen_w - width, px + (pw - width) // 2))
    y = max(0, min(screen_h - height, py + (ph - height) // 2))
    window.geometry(f"{width}x{height}+{x}+{y}")


def _theme_tutorial_window(window: tk.Toplevel) -> None:
    apply_toplevel_theme(window, current_theme(window))


def _walk_widgets(widget: tk.Misc) -> Iterator[tk.Misc]:
    for child in widget.winfo_children():
        yield child
        yield from _walk_widgets(child)


def _all_toplevels(root: tk.Misc) -> Iterator[tk.Toplevel]:
    for child in root.winfo_children():
        if isinstance(child, tk.Toplevel):
            yield child
            yield from _all_toplevels(child)


def _find_toplevel(root: tk.Misc, title_part: str) -> tk.Toplevel | None:
    needle = title_part.casefold()
    for window in _all_toplevels(root):
        try:
            if needle in window.title().casefold() and window.winfo_exists():
                return window
        except tk.TclError:
            continue
    return None


def _find_button(root: tk.Misc, label: str) -> ttk.Button | None:
    for widget in _walk_widgets(root):
        if isinstance(widget, ttk.Button):
            try:
                if str(widget.cget("text")) == label:
                    return widget
            except tk.TclError:
                continue
    return None


def _find_checkbutton(root: tk.Misc, label: str) -> ttk.Checkbutton | None:
    for widget in _walk_widgets(root):
        if isinstance(widget, ttk.Checkbutton):
            try:
                if str(widget.cget("text")) == label:
                    return widget
            except tk.TclError:
                continue
    return None


class TutorialOfferDialog(tk.Toplevel):
    """Modal first-run offer with Start, Later, and Do not show again."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        store: ProgressStore | None = None,
        progress: TutorialProgress | None = None,
    ) -> None:
        super().__init__(parent)
        self.title("Welcome to TradingLab")
        self.resizable(False, False)
        _safe_transient(self, parent)
        _theme_tutorial_window(self)
        self._parent = parent
        self._store = store or ProgressStore()
        self._progress = progress or self._store.load()

        frame = ttk.Frame(self, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(
            frame,
            text="Learn TradingLab with an interactive tutorial",
            font="TkHeadingFont",
        ).pack(anchor="w")
        ttk.Label(
            frame,
            text=(
                "Start Tutorial Mode, then choose Beginner or Experienced Trader. "
                "Deterministic practice data keeps every tutorial action isolated "
                "from your normal workspace."
            ),
            wraplength=520,
            justify="left",
        ).pack(fill="x", pady=(10, 16))
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Do not show again", command=self._dont_show).pack(
            side="left",
        )
        ttk.Button(buttons, text="Later", command=self._later).pack(
            side="right",
        )
        ttk.Button(buttons, text="Start tutorial", command=self._start).pack(
            side="right", padx=(0, 8),
        )
        self.protocol("WM_DELETE_WINDOW", self._later)
        self.bind("<Escape>", lambda _event: self._later())
        self.bind("<Return>", lambda _event: self._start())
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.update_idletasks()
        width = max(620, self.winfo_reqwidth() + 16)
        height = max(220, self.winfo_reqheight() + 16)
        self.minsize(width, height)
        _center_on_parent(self, parent, width=width, height=height)

    def _finish(self) -> None:
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()

    def _start(self) -> None:
        try:
            launch_tutorial()
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(
                "Tutorial",
                f"TradingLab could not start Tutorial Mode:\n\n{exc}",
                parent=self,
            )
            return
        self._store.mark_offer(self._progress, "start")
        self._finish()

    def _later(self) -> None:
        self._finish()

    def _dont_show(self) -> None:
        self._store.mark_offer(self._progress, "dont_show")
        self._finish()


class CredentialSimulationDialog(tk.Toplevel):
    """Tutorial-only credential flow that never persists or transmits values."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent)
        self.title("Credential setup simulation")
        self.resizable(False, False)
        _safe_transient(self, parent)
        _theme_tutorial_window(self)
        self.provider_var = tk.StringVar(self, value="Choose a provider")
        self.key_var = tk.StringVar(self, value="")
        self.status_var = tk.StringVar(self, value="Nothing is saved or sent.")
        self.tested = False
        self.saved = False

        frame = ttk.Frame(self, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(
            frame,
            text="Safe simulation - do not enter a real credential",
            font="TkHeadingFont",
        ).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(frame, text="Provider:").grid(row=1, column=0, sticky="w", pady=(14, 4))
        self.provider_combo = ttk.Combobox(
            frame,
            textvariable=self.provider_var,
            values=("Alpaca (simulated)", "Polygon (simulated)", "Schwab (simulated)"),
            state="readonly",
            width=28,
        )
        self.provider_combo.grid(row=1, column=1, sticky="ew", pady=(14, 4))
        ttk.Label(frame, text="Placeholder key:").grid(row=2, column=0, sticky="w", pady=4)
        self.key_entry = ttk.Entry(frame, textvariable=self.key_var, width=30)
        self.key_entry.grid(row=2, column=1, sticky="ew", pady=4)
        ttk.Label(
            frame,
            textvariable=self.status_var,
            wraplength=420,
            justify="left",
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 12))
        buttons = ttk.Frame(frame)
        buttons.grid(row=4, column=0, columnspan=2, sticky="ew")
        self.test_button = ttk.Button(buttons, text="Test connection", command=self._test)
        self.test_button.pack(side="left")
        self.save_button = ttk.Button(
            buttons,
            text="Save simulation",
            command=self._save,
            state="disabled",
        )
        self.save_button.pack(side="right")
        ttk.Button(buttons, text="Cancel", command=self._close).pack(side="right", padx=(0, 8))
        frame.columnconfigure(1, weight=1)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.update_idletasks()
        width = max(540, self.winfo_reqwidth() + 16)
        height = max(250, self.winfo_reqheight() + 16)
        self.minsize(width, height)
        _center_on_parent(self, parent, width=width, height=height)

    def _test(self) -> None:
        if self.provider_var.get() == "Choose a provider":
            self.status_var.set("Choose a simulated provider first.")
            return
        if self.key_var.get().strip() != "DEMO-KEY":
            self.status_var.set("For this lesson, enter the placeholder DEMO-KEY.")
            return
        self.tested = True
        self.status_var.set("Simulation succeeded. No network request was made.")
        self.save_button.state(["!disabled"])

    def _save(self) -> None:
        if not self.tested:
            return
        self.saved = True
        self._close()

    def _close(self) -> None:
        self.destroy()


class TutorialReflectionDialog(tk.Toplevel):
    """Isolated journal reflection saved only inside Tutorial Mode."""

    def __init__(self, parent: tk.Misc, *, initial_text: str = "") -> None:
        super().__init__(parent)
        self.title("Tutorial journal reflection")
        self.resizable(True, True)
        _safe_transient(self, parent)
        _theme_tutorial_window(self)
        self.saved = False
        self.saved_text = ""

        frame = ttk.Frame(self, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(
            frame,
            text="Write one useful observation",
            font="TkHeadingFont",
        ).pack(anchor="w")
        ttk.Label(
            frame,
            text=(
                "Record what the setup was, what happened, and one thing you "
                "would repeat or change. This note stays in the isolated "
                "Tutorial Mode workspace."
            ),
            wraplength=500,
            justify="left",
        ).pack(fill="x", pady=(6, 8))
        self.text_widget = tk.Text(frame, height=8, wrap="word")
        self.text_widget.pack(fill="both", expand=True)
        if initial_text:
            self.text_widget.insert("1.0", initial_text)
        apply_text_theme(self.text_widget, current_theme(self))
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right")
        self.save_button = ttk.Button(
            buttons,
            text="Save reflection",
            command=self._save,
        )
        self.save_button.pack(side="right", padx=(0, 8))
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.minsize(560, 360)
        _center_on_parent(self, parent, width=600, height=420)

    def text(self) -> str:
        try:
            return self.text_widget.get("1.0", "end-1c").strip()
        except tk.TclError:
            return self.saved_text

    def _save(self) -> None:
        content = self.text()
        if not content:
            return
        try:
            from ..paths import app_data_dir
            path = app_data_dir() / "tutorial_reflection.txt"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content + "\n", encoding="utf-8")
        except OSError:
            return
        self.saved_text = content
        self.saved = True
        self.destroy()


class TutorialPositionDialog(tk.Toplevel):
    """Visible one-row bridge to the real Exits attachment callback."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        strategy_var: tk.StringVar,
        values: tuple[str, ...],
        attach_command: Callable[[], None],
    ) -> None:
        super().__init__(parent)
        self.title("Tutorial paper position")
        self.resizable(False, False)
        _safe_transient(self, parent)
        _theme_tutorial_window(self)
        frame = ttk.Frame(self, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(
            frame,
            text="TUT-EMA  |  LONG  |  quantity 1 share  |  entry $100  |  paper only",
            font="TkHeadingFont",
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 12))
        ttk.Label(frame, text="Exit strategy:").grid(row=1, column=0, sticky="w")
        self.strategy_combo = ttk.Combobox(
            frame,
            textvariable=strategy_var,
            values=values,
            state="readonly",
            width=38,
        )
        self.strategy_combo.grid(row=1, column=1, sticky="ew", padx=(8, 8))
        self.attach_button = ttk.Button(
            frame,
            text="Attach",
            command=attach_command,
        )
        self.attach_button.grid(row=1, column=2, sticky="e")
        frame.columnconfigure(1, weight=1)
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.minsize(650, 150)
        _center_on_parent(self, parent, width=720, height=180)


class TutorialActionDialog(tk.Toplevel):
    """Small labeled action surface that delegates to real app callbacks."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        title: str,
        summary: str,
        actions: tuple[tuple[str, Callable[[], None]], ...],
    ) -> None:
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        _safe_transient(self, parent)
        _theme_tutorial_window(self)
        frame = ttk.Frame(self, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=summary, font="TkHeadingFont").pack(
            anchor="w",
            pady=(0, 12),
        )
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x")
        self.buttons: dict[str, ttk.Button] = {}
        for label, callback in actions:
            button = ttk.Button(buttons, text=label, command=callback)
            button.pack(side="left", padx=(0, 8))
            self.buttons[label] = button
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.minsize(620, 150)
        _center_on_parent(self, parent, width=700, height=180)


class TutorialCallout(tk.Toplevel):
    """Separate callout positioned beside the highlighted real control."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_continue: Callable[[], None],
        on_skip: Callable[[], None],
        on_exit: Callable[[], None],
    ) -> None:
        super().__init__(parent)
        self.title("TradingLab Tutorial - Isolated")
        self.resizable(False, False)
        _safe_transient(self, parent)
        _theme_tutorial_window(self)
        frame = ttk.Frame(self, padding=12, borderwidth=3, relief="ridge")
        frame.pack(fill="both", expand=True)
        self._title_var = tk.StringVar(self)
        self._body_var = tk.StringVar(self)
        self._expected_var = tk.StringVar(self)
        self._status_var = tk.StringVar(self)
        ttk.Label(
            frame,
            text="TUTORIAL MODE - ISOLATED | no real orders | normal workspace unchanged",
            font="TkSmallCaptionFont",
        ).pack(anchor="w", pady=(0, 6))
        ttk.Label(frame, textvariable=self._title_var, font="TkHeadingFont").pack(
            anchor="w",
        )
        ttk.Label(
            frame,
            textvariable=self._body_var,
            wraplength=430,
            justify="left",
        ).pack(fill="x", pady=(6, 8))
        ttk.Label(
            frame,
            textvariable=self._expected_var,
            wraplength=430,
            justify="left",
        ).pack(fill="x")
        ttk.Label(
            frame,
            textvariable=self._status_var,
            wraplength=430,
            justify="left",
        ).pack(fill="x", pady=(8, 10))
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x")
        ttk.Button(buttons, text=text("callout.exit"), command=on_exit).pack(side="left")
        ttk.Button(buttons, text=text("callout.skip"), command=on_skip).pack(side="right")
        self.continue_button = ttk.Button(
            buttons,
            text=text("callout.continue"),
            command=on_continue,
            state="disabled",
        )
        self.continue_button.pack(side="right", padx=(0, 8))
        self.protocol("WM_DELETE_WINDOW", on_exit)

    def show_step(
        self,
        *,
        lesson_title: str,
        step_title: str,
        body: str,
        expected: str,
        index: int,
        total: int,
    ) -> None:
        self._title_var.set(f"{lesson_title} - {index}/{total}: {step_title}")
        self._body_var.set(body)
        self._expected_var.set(f"Goal: {expected}")
        self.set_complete(False)

    def set_complete(self, complete: bool) -> None:
        self._status_var.set(
            text("callout.complete") if complete else text("callout.waiting"),
        )
        if complete:
            self.continue_button.state(["!disabled"])
        else:
            self.continue_button.state(["disabled"])


class TutorialHubDialog(tk.Toplevel):
    """Track selector, modular progress list, and searchable feature reference."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent)
        self.title(text("hub.title"))
        self.geometry("920x640")
        self.minsize(720, 500)
        _safe_transient(self, parent)
        _theme_tutorial_window(self)
        self._parent = parent
        self._store = ProgressStore()
        self._progress = self._store.load()
        self._track_var = tk.StringVar(self, value=self._progress.track)
        self._search_var = tk.StringVar(self, value="")
        self._actions_blocked_until = 0.0

        ttk.Label(
            self,
            text=(
                "TUTORIAL MODE - ISOLATED | AMD/NVDA via yfinance when online; "
                "source bars not bundled; offline fallback | no real orders | "
                "normal workspace unchanged"
            ),
            font="TkSmallCaptionFont",
            justify="left",
            wraplength=650,
        ).pack(fill="x", padx=12, pady=(8, 0))
        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=8, pady=8)
        self._hub_notebook = notebook
        lessons = ttk.Frame(notebook, padding=8)
        reference = ttk.Frame(notebook, padding=8)
        notebook.add(lessons, text=text("hub.lessons"))
        notebook.add(reference, text=text("hub.reference"))
        self._build_lessons(lessons)
        self._build_reference(reference)
        self._refresh_lessons()
        self._refresh_reference()
        self.bind("<FocusIn>", self._on_focus_in, add="+")
        self.protocol("WM_DELETE_WINDOW", self._close)
        _center_on_parent(self, parent, width=920, height=640)

    def _on_focus_in(self, event: tk.Event) -> None:
        if event.widget is self:
            self.refresh_from_store()

    def refresh_from_store(self) -> None:
        self._progress = self._store.load()
        self._track_var.set(self._progress.track)
        self._refresh_lessons()
        self._refresh_reference()

    def _build_lessons(self, parent: ttk.Frame) -> None:
        track_row = ttk.Frame(parent)
        track_row.pack(fill="x")
        ttk.Label(track_row, text=f"{text('hub.track')}:").pack(side="left")
        for track in TRACKS:
            ttk.Radiobutton(
                track_row,
                text=text(f"track.{track}"),
                value=track,
                variable=self._track_var,
                command=self._on_track_changed,
            ).pack(side="left", padx=(10, 0))

        self._lesson_tree = ttk.Treeview(
            parent,
            columns=("status",),
            show="tree headings",
            selectmode="browse",
        )
        self._lesson_tree.heading("#0", text="Lesson")
        self._lesson_tree.heading("status", text="Status")
        self._lesson_tree.column("#0", width=500, stretch=True)
        self._lesson_tree.column("status", width=140, stretch=False)
        self._lesson_tree.pack(fill="both", expand=True, pady=(8, 8))
        self._lesson_tree.bind(
            "<<TreeviewSelect>>",
            lambda _event: self._on_lesson_selected(),
        )
        self._lesson_summary_var = tk.StringVar(self)
        ttk.Label(
            parent,
            textvariable=self._lesson_summary_var,
            wraplength=820,
            justify="left",
        ).pack(fill="x", pady=(0, 8))

        buttons = ttk.Frame(parent)
        buttons.pack(fill="x")
        self._start_button = ttk.Button(buttons, text=text("hub.start"), command=self._start)
        self._start_button.pack(side="left")
        self._resume_button = ttk.Button(buttons, text=text("hub.resume"), command=self._resume)
        self._resume_button.pack(side="left", padx=(6, 0))
        ttk.Button(buttons, text=text("hub.skip_lesson"), command=self._skip_lesson).pack(
            side="left", padx=(6, 0),
        )
        ttk.Button(buttons, text=text("hub.reset"), command=self._reset_lesson).pack(
            side="right",
        )
        ttk.Button(buttons, text=text("hub.reset_all"), command=self._reset_all).pack(
            side="right", padx=(0, 6),
        )

    def _build_reference(self, parent: ttk.Frame) -> None:
        ttk.Label(
            parent,
            text=(
                "Search major feature families. Each entry shows its purpose, "
                "menu path, and related lesson."
            ),
            wraplength=820,
            justify="left",
        ).pack(fill="x", pady=(0, 8))
        search_row = ttk.Frame(parent)
        search_row.pack(fill="x")
        ttk.Label(search_row, text=f"{text('hub.search')}:").pack(side="left")
        entry = ttk.Entry(search_row, textvariable=self._search_var)
        entry.pack(side="left", fill="x", expand=True, padx=(8, 0))
        self._search_var.trace_add("write", lambda *_args: self._refresh_reference())

        body = ttk.Panedwindow(parent, orient="horizontal")
        body.pack(fill="both", expand=True, pady=(8, 0))
        tree_frame = ttk.Frame(body)
        self._reference_tree = ttk.Treeview(
            tree_frame,
            show="tree",
            selectmode="browse",
        )
        reference_hscroll = ttk.Scrollbar(
            tree_frame,
            orient="horizontal",
            command=self._reference_tree.xview,
        )
        self._reference_tree.configure(xscrollcommand=reference_hscroll.set)
        self._reference_tree.pack(fill="both", expand=True)
        reference_hscroll.pack(fill="x")
        self._reference_text = tk.Text(body, wrap="word", state="disabled", padx=10, pady=10)
        body.add(tree_frame, weight=1)
        body.add(self._reference_text, weight=2)
        self._reference_tree.bind(
            "<<TreeviewSelect>>",
            lambda _event: self._show_reference_detail(),
        )
        apply_text_theme(self._reference_text, current_theme(self))

    def _status_for(self, lesson: Lesson) -> str:
        item = self._progress.lessons.get(lesson.id)
        key = item.status if item is not None else "not_started"
        return text(f"status.{key}")

    def _refresh_lessons(self) -> None:
        self._progress = self._store.load()
        for item in self._lesson_tree.get_children(""):
            self._lesson_tree.delete(item)
        for lesson in LESSONS:
            self._lesson_tree.insert(
                "",
                "end",
                iid=lesson.id,
                text=text(lesson.title_key, self._track_var.get()),
                values=(self._status_for(lesson),),
            )
        if self._progress.current_lesson in {lesson.id for lesson in LESSONS}:
            self._lesson_tree.selection_set(self._progress.current_lesson)
            self._lesson_tree.see(self._progress.current_lesson)
        elif LESSONS:
            self._lesson_tree.selection_set(LESSONS[0].id)
        self._sync_buttons()
        self._sync_lesson_summary()

    def _on_lesson_selected(self) -> None:
        self._sync_buttons()
        self._sync_lesson_summary()

    def _sync_lesson_summary(self) -> None:
        lesson = self._selected_lesson()
        self._lesson_summary_var.set(
            text(lesson.summary_key, self._track_var.get())
            if lesson is not None else "",
        )

    def _refresh_reference(self) -> None:
        for item in self._reference_tree.get_children(""):
            self._reference_tree.delete(item)
        categories: dict[str, str] = {}
        for entry in reference_matches(self._search_var.get()):
            category = categories.get(entry.category_key)
            if category is None:
                category = f"category:{entry.category_key}"
                categories[entry.category_key] = category
                self._reference_tree.insert(
                    "",
                    "end",
                    iid=category,
                    text=text(entry.category_key),
                    open=True,
                )
            self._reference_tree.insert(
                category,
                "end",
                iid=f"reference:{entry.id}",
                text=entry.title_key,
            )
        leaves = [
            item
            for category in self._reference_tree.get_children("")
            for item in self._reference_tree.get_children(category)
        ]
        if leaves:
            self._reference_tree.selection_set(leaves[0])
            self._show_reference_detail()
        else:
            self._set_reference_text("No matching feature was found.")

    def _show_reference_detail(self) -> None:
        selected = self._reference_tree.selection()
        if not selected or not selected[0].startswith("reference:"):
            return
        entry_id = selected[0].split(":", 1)[1]
        entry = next((item for item in reference_matches("") if item.id == entry_id), None)
        if entry is None:
            return
        details = [entry.title_key, "", entry.body_key]
        if entry.menu_path:
            details.extend(("", f"Find it: {entry.menu_path}"))
        if entry.lesson_id:
            lesson = lesson_by_id(entry.lesson_id)
            if lesson is not None:
                details.extend(("", f"Related lesson: {text(lesson.title_key, self._track_var.get())}"))
        self._set_reference_text("\n".join(details))

    def _set_reference_text(self, value: str) -> None:
        self._reference_text.configure(state="normal")
        self._reference_text.delete("1.0", "end")
        self._reference_text.insert("1.0", value)
        self._reference_text.configure(state="disabled")

    def _selected_lesson(self) -> Lesson | None:
        selected = self._lesson_tree.selection()
        return lesson_by_id(selected[0]) if selected else None

    def _sync_buttons(self) -> None:
        lesson = self._selected_lesson()
        if lesson is None or time.monotonic() < self._actions_blocked_until:
            self._start_button.state(["disabled"])
            self._resume_button.state(["disabled"])
            return
        self._start_button.state(["!disabled"])
        item = self._progress.lessons.get(lesson.id)
        if item is not None and item.status == "in_progress":
            self._resume_button.state(["!disabled"])
        else:
            self._resume_button.state(["disabled"])

    def guard_actions(self, milliseconds: int = 500) -> None:
        self._actions_blocked_until = time.monotonic() + milliseconds / 1000.0
        self._sync_buttons()
        try:
            self.after(milliseconds, self._sync_buttons)
        except tk.TclError:
            pass

    def _on_track_changed(self) -> None:
        track = self._track_var.get()
        if track in TRACKS:
            self._store.set_track(self._progress, track)
            self._refresh_lessons()

    def _run_lesson(self, lesson: Lesson, *, resume: bool) -> None:
        if is_tutorial_mode():
            controller = getattr(self._parent, "_tutorial_controller", None)
            if controller is None:
                return
            step_index = None
            if resume:
                item = self._progress.lessons.get(lesson.id)
                step_index = item.next_step if item is not None else 0
            self.withdraw()
            controller.start_lesson(lesson.id, step_index=step_index)
            return
        try:
            launch_tutorial(lesson.id)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(
                "Tutorial",
                f"TradingLab could not start Tutorial Mode:\n\n{exc}",
                parent=self,
            )

    def _start(self) -> None:
        if time.monotonic() < self._actions_blocked_until:
            return
        lesson = self._selected_lesson()
        if lesson is None:
            return
        item = self._progress.lessons.get(lesson.id)
        if item is None or item.status not in ("completed", "skipped"):
            self._store.reset_lesson(self._progress, lesson.id)
            self._progress = self._store.load()
        self._run_lesson(lesson, resume=False)

    def _resume(self) -> None:
        if time.monotonic() < self._actions_blocked_until:
            return
        lesson = self._selected_lesson()
        if lesson is not None:
            self._run_lesson(lesson, resume=True)

    def _skip_lesson(self) -> None:
        lesson = self._selected_lesson()
        if lesson is None:
            return
        self._store.finish_lesson(self._progress, lesson.id, skipped=True)
        self._refresh_lessons()

    def _reset_lesson(self) -> None:
        lesson = self._selected_lesson()
        if lesson is not None:
            self._store.reset_lesson(self._progress, lesson.id)
            self._refresh_lessons()

    def _reset_all(self) -> None:
        if not messagebox.askyesno(
            "Reset tutorial progress",
            "Reset every lesson while keeping your selected learning track?",
            parent=self,
        ):
            return
        self._store.reset_all(self._progress)
        self._refresh_lessons()

    def _close(self) -> None:
        try:
            self._parent._tutorial_hub = None
        except Exception:  # noqa: BLE001
            pass
        self.destroy()


class TutorialController:
    """Run declarative lesson steps against the real Tutorial Mode UI."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self.store = ProgressStore()
        self.progress = self.store.load()
        self.lesson: Lesson | None = None
        self.step_index = 0
        self.callout: TutorialCallout | None = None
        self._overlay_frames: list[tk.Frame] = []
        self._target: tk.Misc | None = None
        self._poll_job: str | None = None
        self._event_seen: set[str] = set()
        self._drawing_baseline = 0
        self._position_id = ""
        self._tutorial_rules_dialog: TutorialActionDialog | None = None
        self._tutorial_position_dialog: TutorialPositionDialog | None = None
        self._tutorial_position_combo: ttk.Combobox | None = None
        self._tutorial_position_attach: ttk.Button | None = None
        self._sandbox_clock_baseline: float | None = None
        self._tutorial_replay_dialog: TutorialActionDialog | None = None
        self._tutorial_sandbox_end: ttk.Button | None = None
        self._tutorial_results_dialog: TutorialActionDialog | None = None
        self._results_reviewed = False
        self._settings_dark_baseline = False
        self._journal_run_baseline: Any = None
        self.credential_dialog: CredentialSimulationDialog | None = None
        self.reflection_dialog: TutorialReflectionDialog | None = None
        self._scanner_picker: Any = None
        self._reflection_draft = ""
        self._step_complete = False
        self._preserve_completion = False

    def start_lesson(self, lesson_id: str, *, step_index: int | None = None) -> None:
        lesson = lesson_by_id(lesson_id)
        if lesson is None:
            raise KeyError(lesson_id)
        self.stop_lesson(show_hub=False)
        self.progress = self.store.load()
        self.lesson = lesson
        item = self.progress.lessons.get(lesson_id)
        self._preserve_completion = bool(
            item is not None and item.status in ("completed", "skipped")
        )
        if step_index is None:
            step_index = item.next_step if item is not None and item.status == "in_progress" else 0
        self.step_index = max(0, min(int(step_index), len(lesson.steps) - 1))
        self._show_current_step()

    def stop_lesson(self, *, show_hub: bool = True) -> None:
        lesson = self.lesson
        if self._poll_job is not None:
            try:
                self.app.after_cancel(self._poll_job)
            except (tk.TclError, ValueError):
                pass
            self._poll_job = None
        self._clear_spotlight()
        if self.callout is not None:
            try:
                self.callout.destroy()
            except tk.TclError:
                pass
            self.callout = None
        if lesson is not None:
            self._teardown_lesson(lesson.id)
        self.lesson = None
        if show_hub:
            hub = self.app._open_tutorial_hub()
            hub.guard_actions()

    def _teardown_lesson(self, lesson_id: str) -> None:
        if lesson_id == "paper-position":
            dialog = self._tutorial_position_dialog
            if dialog is not None:
                try:
                    dialog.destroy()
                except tk.TclError:
                    pass
            self._tutorial_position_dialog = None
            self._tutorial_position_combo = None
            self._tutorial_position_attach = None
            return
        if lesson_id == "entry-exit-rules":
            dialog = self._tutorial_rules_dialog
            if dialog is not None:
                try:
                    dialog.destroy()
                except tk.TclError:
                    pass
            self._tutorial_rules_dialog = None
            return
        if lesson_id in ("strategy-test-ema", "strategy-test-sma"):
            dialog = self._tutorial_results_dialog
            if dialog is not None:
                try:
                    dialog.destroy()
                except tk.TclError:
                    pass
            self._tutorial_results_dialog = None
            self._results_reviewed = False
        if lesson_id != "sandbox-replay":
            return
        try:
            if self.app._is_sandbox_active():
                self.app._sandbox.end_session()
                self.app._hide_sandbox_panel()
                self.app._restore_toolbar_intervals_from_sandbox()
        except Exception:  # noqa: BLE001
            pass
        dialog = self._tutorial_replay_dialog
        if dialog is not None:
            try:
                dialog.destroy()
            except tk.TclError:
                pass
        self._tutorial_replay_dialog = None
        self._tutorial_sandbox_end = None

    def _show_current_step(self) -> None:
        if self.lesson is None:
            return
        if self.step_index >= len(self.lesson.steps):
            if not self._preserve_completion:
                self.store.finish_lesson(self.progress, self.lesson.id)
            self.stop_lesson(show_hub=True)
            return
        step = self.lesson.steps[self.step_index]
        if not self._preserve_completion:
            self.store.set_position(self.progress, self.lesson.id, self.step_index)
            self.progress = self.store.load()
        self._run_setup(step.setup)
        try:
            self.app.update_idletasks()
        except tk.TclError:
            return
        target = self._resolve_target(step.target)
        self._target = target
        host = target.winfo_toplevel() if target is not None else self.app
        self._step_complete = False
        self._build_callout(host)
        self._bind_step_event(step)
        self._position_spotlight(target)
        if step.id == "chart.symbol" and target is not None:
            try:
                self.app.after_idle(target.focus_set)
            except tk.TclError:
                pass
        self._poll_validation()

    def _build_callout(self, host: tk.Misc) -> None:
        if self.lesson is None:
            return
        step = self.lesson.steps[self.step_index]
        self.callout = TutorialCallout(
            host,
            on_continue=self._continue,
            on_skip=self._skip,
            on_exit=lambda: self.stop_lesson(show_hub=True),
        )
        track = self.progress.track
        self.callout.show_step(
            lesson_title=text(self.lesson.title_key, track),
            step_title=text(step.title_key, track),
            body=text(step.body_key, track),
            expected=text(step.expected_key, track),
            index=self.step_index + 1,
            total=len(self.lesson.steps),
        )
        self.callout.set_complete(self._step_complete)

    def _continue(self) -> None:
        if self.callout is None or "disabled" in self.callout.continue_button.state():
            return
        if self.lesson is not None:
            step = self.lesson.steps[self.step_index]
            if step.validator == "reflection:text" and self.reflection_dialog is not None:
                try:
                    self._reflection_draft = self.reflection_dialog.text()
                except tk.TclError:
                    self._reflection_draft = self.reflection_dialog.saved_text
        self.step_index += 1
        self._dispose_step()
        self._show_current_step()

    def _skip(self) -> None:
        if self.lesson is None:
            return
        step = self.lesson.steps[self.step_index]
        if not self._preserve_completion:
            self.store.skip_step(
                self.progress,
                self.lesson.id,
                step.id,
                self.step_index + 1,
            )
            self.progress = self.store.load()
        self.step_index += 1
        if self.step_index >= len(self.lesson.steps):
            if not self._preserve_completion:
                self.store.finish_lesson(self.progress, self.lesson.id, skipped=True)
            self.stop_lesson(show_hub=True)
            return
        self._dispose_step()
        self._show_current_step()

    def _dispose_step(self) -> None:
        if self._poll_job is not None:
            try:
                self.app.after_cancel(self._poll_job)
            except (tk.TclError, ValueError):
                pass
            self._poll_job = None
        self._clear_spotlight()
        if self.callout is not None:
            try:
                self.callout.destroy()
            except tk.TclError:
                pass
            self.callout = None

    def _poll_validation(self) -> None:
        if self.lesson is None:
            return
        self._maintain_credential_simulation()
        step = self.lesson.steps[self.step_index]
        callout_exists = False
        if self.callout is not None:
            try:
                callout_exists = bool(self.callout.winfo_exists())
            except tk.TclError:
                callout_exists = False
        target = self._resolve_target(step.target)
        if not callout_exists:
            self.callout = None
            host = target.winfo_toplevel() if target is not None else self.app
            self._build_callout(host)
        if not self._step_complete:
            try:
                self._step_complete = self._validate(step.validator)
            except Exception:  # noqa: BLE001
                self._step_complete = False
        if self.callout is None:
            return
        self.callout.set_complete(self._step_complete)
        self._position_spotlight(target)
        try:
            self._poll_job = self.app.after(150, self._poll_validation)
        except tk.TclError:
            self._poll_job = None

    def _maintain_credential_simulation(self) -> None:
        if self.lesson is None or self.lesson.id != "data-credentials":
            return
        dialog = self.credential_dialog
        try:
            alive = dialog is not None and bool(dialog.winfo_exists())
        except tk.TclError:
            alive = False
        if not alive and not bool(dialog and dialog.saved):
            self._setup_credentials()
            dialog = self.credential_dialog
        try:
            grab = self.app.grab_current()
        except (tk.TclError, KeyError):
            grab = None
        if grab is None or grab is dialog:
            return
        try:
            if isinstance(grab, tk.Toplevel) and "Configure Credentials" in grab.title():
                grab.grab_release()
                if dialog is not None:
                    dialog.deiconify()
                    dialog.lift()
                    dialog.focus_force()
        except tk.TclError:
            pass

    def _bind_step_event(self, step: Step) -> None:
        if not step.validator.startswith("event:") or self._target is None:
            return
        event_key = step.validator.split(":", 1)[1]
        sequence = "<Button-1>" if event_key in (
            "chart-click",
            "journal-load",
            "report-click",
            "indicator-apply",
            "indicator-save",
        ) else "<Key>"
        try:
            self._target.bind(
                sequence,
                lambda _event, key=event_key: self._event_seen.add(key),
                add="+",
            )
        except tk.TclError:
            pass

    def _run_setup(self, setup: str) -> None:
        if not setup:
            return
        handlers: dict[str, Callable[[], None]] = {
            "chart:start": self._setup_chart,
            "chart:ensure-symbol": self._setup_chart_symbol,
            "chart:ensure-5m": self._setup_chart_5m,
            "candles:start": self._setup_candles,
            "credentials:open": self._setup_credentials,
            "credentials:ensure": self._setup_credentials_ensure,
            "credentials:ensure-key": self._setup_credentials_ensure_key,
            "credentials:ensure-tested": self._setup_credentials_ensure_tested,
            "indicators:open": self._setup_indicators,
            "indicators:ensure-one": self._setup_indicators_ensure_one,
            "indicators:ensure-ema3": self._setup_indicators_ensure_ema3,
            "indicators:ensure-two": self._setup_indicators_ensure_two,
            "indicators:ensure-first-kind": self._setup_indicators_first_kind,
            "indicators:ensure-first-length": self._setup_indicators_first_length,
            "indicators:ensure-last-kind": self._setup_indicators_last_kind,
            "indicators:ensure-last-length": self._setup_indicators_last_length,
            "drawings:start": self._setup_drawings,
            "watchlist:open": self._setup_watchlist,
            "watchlist:ensure": self._setup_watchlist_ensure,
            "watchlist:ensure-ema": self._setup_watchlist_ensure_ema,
            "watchlist:ensure-symbols": self._setup_watchlist_ensure_symbols,
            "scanner:start": self._setup_scanner,
            "scanner:select": self._setup_scanner_selected,
            "scanner:open-picker": self._setup_scanner_picker,
            "scanner:ensure-picker-selection": self._setup_scanner_picker_selection,
            "entries:start": self._setup_entries,
            "entries:ensure-selected": self._setup_entry_selected,
            "entries:ensure-armed-and-exits": self._setup_entry_armed_and_exits,
            "exits:select": self._setup_exits_selected,
            "position:start": self._setup_position,
            "position:ensure-selected": self._setup_position_selected,
            "sandbox:start": self._setup_sandbox,
            "sandbox:ensure-date": self._setup_sandbox_ensure_date,
            "sandbox:ensure-active": self._setup_sandbox_active,
            "strategy:open": self._setup_strategy,
            "strategy:ensure-ema-entry": self._setup_strategy_ema_entry,
            "strategy:ensure-ema-rules": self._setup_strategy_ema_rules,
            "strategy:ensure-ema-symbol": self._setup_strategy_ema_symbol,
            "strategy:ensure-ema-config": self._setup_strategy_ema_config,
            "strategy:ensure-ema-result": self._setup_strategy_ema_result,
            "strategy:ensure-sma-entry": self._setup_strategy_sma_entry,
            "strategy:ensure-sma-rules": self._setup_strategy_sma_rules,
            "strategy:ensure-sma-symbol": self._setup_strategy_sma_symbol,
            "strategy:ensure-sma-config": self._setup_strategy_sma_config,
            "strategy:ensure-sma-result": self._setup_strategy_sma_result,
            "strategy:ensure-review-run": self._setup_strategy_review_run,
            "strategy:ensure-review-selection": self._setup_strategy_review_selection,
            "reflection:open": self._setup_reflection,
            "reflection:ensure": self._setup_reflection_ensure,
            "settings:open": self._setup_settings,
            "settings:ensure-changed": self._setup_settings_changed,
        }
        handler = handlers.get(setup)
        if handler is not None:
            handler()

    def _load_chart(self, symbol: str, interval: str, *, extended: bool) -> None:
        self.app.source_var.set("tutorial")
        self.app.ticker_var.set(symbol)
        self.app.interval_var.set(interval)
        self.app.prepost_var.set(extended)
        try:
            self.app._load_data_async(force=True)
        except TypeError:
            self.app._load_data_async()

    def _set_side_panel_ratio(self, ratio: float) -> None:
        try:
            self.app.update_idletasks()
            width = max(1, self.app._main_paned.winfo_width())
            self.app._main_paned.sashpos(0, int(width * ratio))
            self.app.update_idletasks()
        except Exception:  # noqa: BLE001
            pass

    def _setup_chart(self) -> None:
        dialog = getattr(self.app, "_strategy_dialog", None)
        if dialog is not None:
            try:
                dialog.destroy()
            except tk.TclError:
                pass
            self.app._strategy_dialog = None
            self.app._strategy_tab = None
        try:
            self.app.deiconify()
            self.app.lift()
            self.app.focus_force()
        except tk.TclError:
            pass
        self._set_side_panel_ratio(0.72)
        self._load_chart("TUT-START", "1d", extended=False)

    def _setup_chart_symbol(self) -> None:
        self._load_chart(EMA_SYMBOL, "1d", extended=False)

    def _setup_chart_5m(self) -> None:
        self._load_chart(EMA_SYMBOL, "5m", extended=False)

    def _setup_candles(self) -> None:
        self._event_seen.discard("chart-click")
        self._load_chart(EMA_SYMBOL, "5m", extended=True)

    def _setup_credentials(self) -> None:
        if self.credential_dialog is not None:
            try:
                if self.credential_dialog.winfo_exists():
                    self.credential_dialog.destroy()
            except tk.TclError:
                pass
        self.credential_dialog = CredentialSimulationDialog(self.app)

    def _setup_credentials_ensure(self) -> None:
        dialog = self.credential_dialog
        if dialog is None:
            self._setup_credentials()
            dialog = self.credential_dialog
        else:
            try:
                if not dialog.winfo_exists():
                    self._setup_credentials()
                    dialog = self.credential_dialog
            except tk.TclError:
                self._setup_credentials()
                dialog = self.credential_dialog
        if dialog is not None and dialog.provider_var.get() == "Choose a provider":
            dialog.provider_var.set("Alpaca (simulated)")

    def _setup_credentials_ensure_key(self) -> None:
        self._setup_credentials_ensure()
        if self.credential_dialog is not None:
            self.credential_dialog.key_var.set("DEMO-KEY")

    def _setup_credentials_ensure_tested(self) -> None:
        self._setup_credentials_ensure_key()
        if self.credential_dialog is not None and not self.credential_dialog.tested:
            self.credential_dialog._test()

    def _setup_indicators(self) -> None:
        try:
            self.app._indicator_manager.clear()
        except Exception:  # noqa: BLE001
            pass
        dialog = getattr(self.app, "_indicator_dialog", None)
        if dialog is not None:
            try:
                if not dialog.winfo_exists():
                    self.app._indicator_dialog = None
            except tk.TclError:
                self.app._indicator_dialog = None
        try:
            from .indicator_dialog import open_indicator_dialog
            open_indicator_dialog(self.app)
        except Exception:  # noqa: BLE001
            pass

    def _ensure_indicator_dialog(self) -> Any:
        dialog = getattr(self.app, "_indicator_dialog", None)
        try:
            if dialog is not None and dialog.winfo_exists():
                return dialog
        except tk.TclError:
            pass
        try:
            from .indicator_dialog import open_indicator_dialog
            return open_indicator_dialog(self.app)
        except Exception:  # noqa: BLE001
            return None

    def _setup_indicators_ensure_one(self) -> None:
        dialog = self._ensure_indicator_dialog()
        if dialog is None:
            return
        try:
            configs = self.app._indicator_manager.list()
            for config in configs[1:]:
                self.app._indicator_manager.remove(config.id)
            if not configs:
                dialog._on_click_add()
            dialog._reconcile_from_manager()
        except Exception:  # noqa: BLE001
            pass

    def _setup_indicators_ensure_ema3(self) -> None:
        dialog = self._ensure_indicator_dialog()
        if dialog is None:
            return
        try:
            if not self._validate("indicator:ema:3"):
                from ..indicators.config import IndicatorConfig
                self.app._indicator_manager.clear()
                self.app._indicator_manager.add(IndicatorConfig(
                    kind_id="ema",
                    params={"length": 3},
                    display_name="EMA(3)",
                ))
        except Exception:  # noqa: BLE001
            pass

    def _setup_indicators_ensure_two(self) -> None:
        self._setup_indicators_ensure_ema3()
        dialog = self._ensure_indicator_dialog()
        if dialog is None:
            return
        try:
            configs = self.app._indicator_manager.list()
            for config in configs[2:]:
                self.app._indicator_manager.remove(config.id)
            if len(configs) < 2:
                dialog._on_click_add()
            dialog._reconcile_from_manager()
        except Exception:  # noqa: BLE001
            pass

    def _install_tutorial_emas(self, lengths: tuple[int, ...]) -> None:
        dialog = self._ensure_indicator_dialog()
        if dialog is None:
            return
        try:
            from ..indicators.config import IndicatorConfig

            self.app._indicator_manager.clear()
            for length in lengths:
                self.app._indicator_manager.add(IndicatorConfig(
                    kind_id="ma",
                    params={
                        "ma_type": "EMA",
                        "length": length,
                        "source": "Close",
                    },
                    display_name=f"EMA({length})",
                ))
            dialog._reconcile_from_manager()
        except Exception:  # noqa: BLE001
            pass

    def _setup_indicators_first_kind(self) -> None:
        self._setup_indicators_ensure_one()
        if not self._validate("indicator:kind:first:ema"):
            self._install_tutorial_emas((20,))

    def _setup_indicators_first_length(self) -> None:
        if not self._validate("indicator:length:first:3"):
            self._install_tutorial_emas((3,))
        self._enable_indicator_apply()

    def _setup_indicators_last_kind(self) -> None:
        self._setup_indicators_ensure_two()
        if not self._validate("indicator:kind:last:ema"):
            self._install_tutorial_emas((3, 20))

    def _setup_indicators_last_length(self) -> None:
        if not self._validate("indicator:length:last:8"):
            self._install_tutorial_emas((3, 8))
        self._enable_indicator_apply()

    def _enable_indicator_apply(self) -> None:
        dialog = self._ensure_indicator_dialog()
        button = getattr(dialog, "_apply_btn", None) if dialog is not None else None
        if button is not None:
            try:
                button.state(["!disabled"])
            except tk.TclError:
                pass

    def _setup_drawings(self) -> None:
        self._load_chart(EMA_SYMBOL, "5m", extended=False)
        try:
            self._drawing_baseline = self.app._drawings.count(EMA_SYMBOL)
        except Exception:  # noqa: BLE001
            self._drawing_baseline = 0

    def _setup_watchlist(self) -> None:
        try:
            if "Tutorial" in self.app._watchlists.list_names():
                self.app._watchlists.delete("Tutorial")
        except Exception:  # noqa: BLE001
            pass
        self._ensure_tutorial_watchlist_path()
        try:
            self.app._open_watchlist_dialog()
        except Exception:  # noqa: BLE001
            pass

    def _ensure_tutorial_watchlist_path(self) -> None:
        manager = getattr(self.app, "_watchlists", None)
        if manager is None or manager.loaded_path() is not None:
            return
        root = os.environ.get("TRADINGLAB_DATA_DIR", "").strip()
        if not root:
            return
        try:
            manager.save_to_file(Path(root) / "tutorial-watchlists.json")
        except Exception:  # noqa: BLE001
            pass

    def _ensure_watchlist_dialog(self) -> tk.Toplevel | None:
        dialog = _find_toplevel(self.app, "Watchlists")
        if dialog is not None:
            return dialog
        try:
            return self.app._open_watchlist_dialog()
        except Exception:  # noqa: BLE001
            return None

    def _refresh_watchlist_dialog(self) -> None:
        dialog = _find_toplevel(self.app, "Watchlists")
        if dialog is None:
            return
        try:
            dialog._refresh_names()
            dialog._names.selection_set("Tutorial")
            dialog._names.focus("Tutorial")
            dialog._on_select_name()
        except Exception:  # noqa: BLE001
            pass

    def _setup_watchlist_ensure(self) -> None:
        try:
            if "Tutorial" not in self.app._watchlists.list_names():
                self.app._watchlists.create("Tutorial")
        except Exception:  # noqa: BLE001
            pass
        self._ensure_tutorial_watchlist_path()
        self._ensure_watchlist_dialog()
        self._refresh_watchlist_dialog()

    def _setup_watchlist_ensure_ema(self) -> None:
        self._setup_watchlist_ensure()
        try:
            watchlist = self.app._watchlists.get("Tutorial")
            if watchlist is not None and EMA_SYMBOL not in watchlist.tickers:
                self.app._watchlists.add_ticker("Tutorial", EMA_SYMBOL)
        except Exception:  # noqa: BLE001
            pass
        self._refresh_watchlist_dialog()

    def _setup_watchlist_ensure_symbols(self) -> None:
        self._setup_watchlist_ensure_ema()
        try:
            watchlist = self.app._watchlists.get("Tutorial")
            if watchlist is not None and SMA_SYMBOL not in watchlist.tickers:
                self.app._watchlists.add_ticker("Tutorial", SMA_SYMBOL)
        except Exception:  # noqa: BLE001
            pass
        self._refresh_watchlist_dialog()

    def _reset_scanner_tabs(self) -> None:
        try:
            self.app._scanner_tab._open_ids = []
            self.app._scanner_tab._rebuild_subtabs()
        except Exception:  # noqa: BLE001
            pass

    def _setup_scanner(self) -> None:
        self._reset_scanner_tabs()
        try:
            self.app._notebook.select(0)
        except Exception:  # noqa: BLE001
            pass

    def _setup_scanner_selected(self) -> None:
        self._reset_scanner_tabs()
        self._set_side_panel_ratio(0.55)
        try:
            self.app._notebook.select(self.app._scanner_tab)
        except Exception:  # noqa: BLE001
            pass

    def _setup_scanner_picker(self) -> None:
        self._setup_scanner_selected()
        picker = self._scanner_picker
        if picker is not None:
            try:
                if picker.winfo_exists():
                    return
            except tk.TclError:
                pass
        try:
            from .scanner_tab import _LoadScanDialog

            candidates = list(self.app._scanner_tab._library.items())
            picker = _LoadScanDialog(self.app._scanner_tab, candidates)
            load_button = _find_button(picker, "Load")
            original_ok = picker._on_ok

            def _load() -> None:
                original_ok()
                if picker._result is not None:
                    self.app._scanner_tab.open_scan(picker._result)

            if load_button is not None:
                load_button.configure(command=_load)
            self._scanner_picker = picker
        except Exception:  # noqa: BLE001
            self._scanner_picker = None

    def _setup_scanner_picker_selection(self) -> None:
        self._setup_scanner_picker()
        picker = self._scanner_picker
        if picker is None:
            return
        try:
            for index, (_scan_id, scan) in enumerate(picker._items):
                if "EMA(9) > EMA(21)" in scan.name:
                    picker._listbox.selection_clear(0, "end")
                    picker._listbox.selection_set(index)
                    picker._listbox.activate(index)
                    picker._listbox.see(index)
                    break
        except Exception:  # noqa: BLE001
            pass

    def _setup_entries(self) -> None:
        self._set_side_panel_ratio(0.55)
        try:
            self.app._entry_evaluator.disarm(EMA_ENTRY_ID)
            self.app._entries_tab.refresh()
            self.app._notebook.select(self.app._entries_tab)
            self.app._entries_tab._tree.see(EMA_ENTRY_ID)
            self._build_tutorial_rules_dialog()
        except Exception:  # noqa: BLE001
            pass

    def _build_tutorial_rules_dialog(self) -> None:
        old = self._tutorial_rules_dialog
        if old is not None:
            try:
                old.destroy()
            except tk.TclError:
                pass
        dialog = TutorialActionDialog(
            self.app,
            title="Tutorial entry and exit rules",
            summary="Selected: Tutorial - 3/8 EMA cross (long) | paper monitoring only",
            actions=(
                ("Arm", self.app._entries_tab._on_arm),
                ("Edit Exit Strategies", self.app._on_open_exits_dialog),
            ),
        )
        self._tutorial_rules_dialog = dialog

    def _setup_exits_selected(self) -> None:
        self._set_side_panel_ratio(0.55)
        try:
            self.app._notebook.select(self.app._exits_tab)
        except Exception:  # noqa: BLE001
            pass

    def _setup_entry_selected(self) -> None:
        self._setup_entries()
        try:
            tree = self.app._entries_tab._tree
            tree.selection_set(EMA_ENTRY_ID)
            tree.focus(EMA_ENTRY_ID)
            tree.see(EMA_ENTRY_ID)
        except Exception:  # noqa: BLE001
            pass

    def _setup_entry_armed_and_exits(self) -> None:
        self._setup_entry_selected()
        try:
            if not self.app._entry_evaluator.is_armed(EMA_ENTRY_ID):
                self.app._entry_evaluator.arm(EMA_ENTRY_ID)
                self.app._entries_tab._refresh_tree()
        except Exception:  # noqa: BLE001
            pass
        self._setup_exits_selected()

    def _setup_position(self) -> None:
        self._set_side_panel_ratio(0.55)
        try:
            for position in list(self.app._position_tracker.list_open()):
                self.app._position_tracker.apply_fill(
                    position_id=position.id,
                    qty=position.qty_open,
                    price=position.last_price or position.avg_entry_price,
                )
            position = self.app._position_tracker.open(
                symbol=EMA_SYMBOL,
                side="long",
                qty=1,
                price=100,
                source="paper",
                ts=datetime.now(timezone.utc),
            )
            self._position_id = position.id
            self.app._exits_tab.refresh()
            self.app._notebook.select(self.app._exits_tab)
            self.app._exits_tab._attach_canvas.xview_moveto(0)
            self.app._exits_tab._attach_canvas.yview_moveto(0)
            self.app.update_idletasks()
            self._build_tutorial_position_controls()
        except Exception:  # noqa: BLE001
            self._position_id = ""

    def _setup_position_selected(self) -> None:
        position = (
            self.app._position_tracker.get(self._position_id)
            if self._position_id else None
        )
        if position is None or not position.is_open:
            self._setup_position()
        row = self._position_row()
        if row is not None:
            try:
                row._strategy_var.set("Tutorial - 3/8 EMA opposite cross")
            except tk.TclError:
                pass
        self._build_tutorial_position_controls()

    def _build_tutorial_position_controls(self) -> None:
        row = self._position_row()
        if row is None:
            return
        old = self._tutorial_position_dialog
        if old is not None:
            try:
                old.destroy()
            except tk.TclError:
                pass
        dialog = TutorialPositionDialog(
            self.app,
            strategy_var=row._strategy_var,
            values=tuple(row._strategy_combo.cget("values")),
            attach_command=row._on_attach,
        )
        self._tutorial_position_dialog = dialog
        self._tutorial_position_combo = dialog.strategy_combo
        self._tutorial_position_attach = dialog.attach_button

    def _setup_sandbox(self) -> None:
        try:
            if self.app._is_sandbox_active():
                self.app._sandbox.end_session()
                self.app._hide_sandbox_panel()
        except Exception:  # noqa: BLE001
            pass
        self._sandbox_clock_baseline = None
        self._load_chart(EMA_SYMBOL, "5m", extended=False)
        try:
            from .sandbox_dialog import SandboxStartDialog

            intraday = fetch_tutorial_data(EMA_SYMBOL, "5m")
            dates = sorted({
                candle.date.date()
                for candle in intraday
                if candle.session == "regular"
            })
            dialog = SandboxStartDialog(
                self.app,
                reference_symbol=EMA_SYMBOL,
                intervals=["5m"],
                eligible_dates_provider=lambda _interval, _source: dates,
                default_interval="5m",
                default_selected_intervals=["5m"],
                sources=["tutorial"],
                default_source="tutorial",
            )
            start_button = _find_button(dialog, "Start")
            original_start = dialog._on_start

            def _start() -> None:
                original_start()
                result = dialog.result
                if result is not None:
                    self._start_sandbox_session(result.get("session_date"))

            if start_button is not None:
                start_button.configure(command=_start)
        except Exception:  # noqa: BLE001
            pass

    def _setup_sandbox_active(self) -> None:
        dialog = _find_toplevel(self.app, "Start Sandbox Session")
        if dialog is not None:
            try:
                dialog.destroy()
            except tk.TclError:
                pass
        try:
            if self.app._is_sandbox_active():
                return
        except Exception:  # noqa: BLE001
            pass
        self._start_sandbox_session(None)

    def _setup_sandbox_ensure_date(self) -> None:
        dialog = _find_toplevel(self.app, "Start Sandbox Session")
        if dialog is None:
            self._setup_sandbox()
            dialog = _find_toplevel(self.app, "Start Sandbox Session")
        if dialog is None:
            return
        try:
            if not dialog._date_var.get().strip():
                dates = sorted({
                    candle.date.date()
                    for candle in fetch_tutorial_data(EMA_SYMBOL, "5m")
                    if candle.session == "regular"
                })
                if dates:
                    dialog._date_var.set(dates[-1].isoformat())
        except Exception:  # noqa: BLE001
            pass

    def _start_sandbox_session(self, session_date: Any | None) -> None:
        try:
            from ..backtest.replay import SandboxController
            from ..backtest.session import ENGINE_VERSION, SessionSpec
            from ..tutorial.data import fetch_tutorial_data

            intraday = fetch_tutorial_data(EMA_SYMBOL, "5m")
            daily = fetch_tutorial_data(EMA_SYMBOL, "1d")
            session_date = session_date or intraday[-1].date.date()
            spec = SessionSpec(
                deck_seed=7,
                tickers=(EMA_SYMBOL,),
                start_clock_iso=session_date.isoformat(),
                slippage_bps=0.0,
                commission=0.0,
                engine_version=ENGINE_VERSION,
                setup_tags=(),
                starting_cash=100_000.0,
            )
            sandbox = SandboxController(
                app=self.app,
                tag_store=self.app._sandbox_tag_store,
            )
            self.app._sandbox = sandbox
            sandbox.start_session(
                spec=spec,
                session_date=session_date,
                interval="5m",
                reference_symbol=EMA_SYMBOL,
                reference_candles=intraday,
                lookback_days=1,
                include_extended=False,
                eligible_dates=[session_date],
                daily_reference_candles=daily,
                display_intervals=("5m",),
                data_source="tutorial",
            )
            self.app._show_sandbox_panel()
            self.app._notebook.select(self.app._sandbox_tab_frame)
            panel = self.app._sandbox_panel
            end_button = ttk.Button(
                panel,
                text="End session",
                command=panel._on_end_session,
            )
            end_button.grid(row=0, column=1, sticky="e", padx=6, pady=4)
            self._tutorial_sandbox_end = end_button
            replay_dialog = TutorialActionDialog(
                self.app,
                title="Tutorial replay controls",
                summary="TUT-EMA | 5-minute isolated replay",
                actions=(
                    ("Next bar (\u2192)", panel._on_next_bar),
                    ("End session", panel._on_end_session),
                ),
            )
            self._tutorial_replay_dialog = replay_dialog
            self._sandbox_clock_baseline = None
        except Exception:  # noqa: BLE001
            self.app._sandbox = None

    def _setup_strategy(self) -> None:
        try:
            self.app._on_open_strategy_dialog()
            try:
                self.app._strategy_dialog.state("zoomed")
            except tk.TclError:
                pass
            tab = self.app._strategy_tab
            tab.refresh()
            tab._var_screenshots.set(False)
            tab._strategy_filter_var.set("all")
            tab._on_strategy_filter_change()
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _select_strategy_value(combo: ttk.Combobox, variable: tk.StringVar, name: str) -> None:
        values = tuple(combo.cget("values"))
        match = next((value for value in values if name in value), "")
        if match:
            variable.set(match)
            combo.event_generate("<<ComboboxSelected>>")

    def _strategy_tab(self) -> Any:
        self._setup_strategy()
        return getattr(self.app, "_strategy_tab", None)

    def _setup_strategy_ema_entry(self) -> None:
        tab = self._strategy_tab()
        if tab is not None:
            self._select_strategy_value(
                tab._cb_entry,
                tab._var_entry_id,
                "Tutorial - 3/8 EMA cross (long)",
            )

    def _setup_strategy_ema_rules(self) -> None:
        self._setup_strategy_ema_entry()
        tab = self.app._strategy_tab
        self._select_strategy_value(
            tab._cb_exit,
            tab._var_exit_id,
            "Tutorial - 3/8 EMA opposite cross",
        )

    def _setup_strategy_ema_symbol(self) -> None:
        self._setup_strategy_ema_rules()
        tab = self.app._strategy_tab
        tab._var_universe_kind.set("symbols")
        tab._on_universe_kind_change()
        tab._var_universe_symbols.set(EMA_SYMBOL)

    def _setup_strategy_ema_config(self) -> None:
        self._setup_strategy_ema_symbol()
        tab = self.app._strategy_tab
        tab._var_interval.set("5m")
        tab._var_user_label.set(f"Tutorial {EMA_SYMBOL}")
        tab._var_screenshots.set(False)

    def _setup_strategy_ema_result(self) -> None:
        self._setup_strategy_ema_config()
        self._ensure_strategy_result(EMA_SYMBOL)
        self._build_results_review_dialog("3/8 EMA intraday results")

    def _setup_strategy_sma_entry(self) -> None:
        tab = self._strategy_tab()
        if tab is not None:
            self._select_strategy_value(
                tab._cb_entry,
                tab._var_entry_id,
                "Tutorial - 20/50 SMA cross (long)",
            )

    def _setup_strategy_sma_rules(self) -> None:
        self._setup_strategy_sma_entry()
        tab = self.app._strategy_tab
        self._select_strategy_value(
            tab._cb_exit,
            tab._var_exit_id,
            "Tutorial - 20/50 SMA opposite cross",
        )

    def _setup_strategy_sma_symbol(self) -> None:
        self._setup_strategy_sma_rules()
        tab = self.app._strategy_tab
        tab._var_universe_kind.set("symbols")
        tab._on_universe_kind_change()
        tab._var_universe_symbols.set(SMA_SYMBOL)

    def _setup_strategy_sma_config(self) -> None:
        self._setup_strategy_sma_symbol()
        tab = self.app._strategy_tab
        tab._var_interval.set("1d")
        tab._var_user_label.set(f"Tutorial {SMA_SYMBOL}")
        tab._var_screenshots.set(False)

    def _setup_strategy_sma_result(self) -> None:
        self._setup_strategy_sma_config()
        self._ensure_strategy_result(SMA_SYMBOL)
        self._build_results_review_dialog("20/50 SMA swing results")

    def _build_results_review_dialog(self, summary: str) -> None:
        old = self._tutorial_results_dialog
        if old is not None:
            try:
                old.destroy()
            except tk.TclError:
                pass
        self._results_reviewed = False

        def _confirm() -> None:
            self._results_reviewed = True

        self._tutorial_results_dialog = TutorialActionDialog(
            self.app,
            title="Tutorial result review",
            summary=summary,
            actions=(("I reviewed these results", _confirm),),
        )

    def _ensure_strategy_result(self, symbol: str) -> None:
        tab = self.app._strategy_tab
        if (
            self._strategy_run_complete(symbol)
            and tab._var_status.get().startswith("Done.")
        ):
            return
        tab._var_user_label.set(f"Tutorial {symbol}")
        tab._var_screenshots.set(False)
        tab._btn_run.invoke()
        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline:
            try:
                self.app.update_idletasks()
                self.app.update()
            except tk.TclError:
                return
            aggregate = tab._current_aggregate
            if (
                aggregate is not None
                and aggregate.trade_count > 0
                and tab._var_status.get().startswith("Done.")
            ):
                return
            time.sleep(0.01)

    def _setup_strategy_review_run(self) -> None:
        tab = self._strategy_tab()
        if tab is None:
            return
        tab._refresh_recent_runs()
        if tab._tree_recent.get_children(""):
            return
        self._setup_strategy_ema_result()
        tab._refresh_recent_runs()

    def _setup_strategy_review_selection(self) -> None:
        self._setup_strategy_review_run()
        tab = self.app._strategy_tab
        if tab._tree_recent.selection():
            return
        rows = tab._tree_recent.get_children("")
        if not rows:
            return
        tab._tree_recent.selection_set(rows[0])
        tab._tree_recent.focus(rows[0])
        tab._tree_recent.see(rows[0])
        tab._tree_recent.event_generate("<<TreeviewSelect>>")

    def _setup_reflection(self) -> None:
        if self.reflection_dialog is not None:
            try:
                if self.reflection_dialog.winfo_exists():
                    self.reflection_dialog.destroy()
            except tk.TclError:
                pass
        self.reflection_dialog = TutorialReflectionDialog(self.app)
        self.reflection_dialog.save_button.state(["disabled"])

    def _setup_reflection_ensure(self) -> None:
        dialog = self.reflection_dialog
        if dialog is not None:
            try:
                if dialog.winfo_exists():
                    dialog.save_button.state(["!disabled"])
                    return
            except tk.TclError:
                pass
        initial = self._reflection_draft or (
            "Setup: moving-average crossover\n"
            "Result: \n"
            "Repeat or change: "
        )
        self.reflection_dialog = TutorialReflectionDialog(
            self.app,
            initial_text=initial,
        )
        self.reflection_dialog.save_button.state(["!disabled"])

    def _setup_settings(self) -> None:
        self._settings_dark_baseline = bool(self.app.dark_var.get())
        try:
            self.app._open_settings_dialog()
        except Exception:  # noqa: BLE001
            pass

    def _setup_settings_changed(self) -> None:
        dialog = _find_toplevel(self.app, "Settings")
        if dialog is None:
            self._setup_settings()
            dialog = _find_toplevel(self.app, "Settings")
        if dialog is None:
            return
        try:
            desired = not self._settings_dark_baseline
            dialog._dark_var.set(desired)
            dialog._on_dark_toggle()
            dialog.update_idletasks()
            dialog._form_canvas.configure(
                scrollregion=dialog._form_canvas.bbox("all"),
            )
            dialog._form_canvas.yview_moveto(1.0)
            dialog.update()
        except Exception:  # noqa: BLE001
            pass

    def _resolve_target(self, target_id: str) -> tk.Misc | None:
        direct: dict[str, Callable[[], tk.Misc | None]] = {
            "main.window": lambda: self.app,
            "chart.canvas": lambda: self.app._canvas.get_tk_widget(),
            "toolbar.interval": lambda: self.app._toolbar.interval_combo,
            "toolbar.extended": lambda: self.app._toolbar.prepost_check,
            "main.notebook": lambda: self.app._notebook,
            "credentials.provider": lambda: (
                self.credential_dialog.provider_combo if self.credential_dialog else None
            ),
            "credentials.key": lambda: (
                self.credential_dialog.key_entry if self.credential_dialog else None
            ),
            "credentials.test": lambda: (
                self.credential_dialog.test_button if self.credential_dialog else None
            ),
            "credentials.save": lambda: (
                self.credential_dialog.save_button if self.credential_dialog else None
            ),
            "indicator.add": lambda: getattr(
                getattr(self.app, "_indicator_dialog", None),
                "_add_button",
                None,
            ),
            "indicator.dialog": lambda: getattr(self.app, "_indicator_dialog", None),
            "indicator.kind:first": lambda: self._indicator_kind_widget(first=True),
            "indicator.kind:last": lambda: self._indicator_kind_widget(first=False),
            "indicator.length:first": lambda: self._indicator_length_widget(first=True),
            "indicator.length:last": lambda: self._indicator_length_widget(first=False),
            "indicator.apply": lambda: getattr(
                getattr(self.app, "_indicator_dialog", None),
                "_apply_btn",
                None,
            ),
            "indicator.save": lambda: (
                _find_button(
                    getattr(self.app, "_indicator_dialog", None),
                    "Save and Close",
                )
                if getattr(self.app, "_indicator_dialog", None) is not None else None
            ),
            "watchlist.dialog": lambda: _find_toplevel(self.app, "Watchlists"),
            "watchlist.new": lambda: (
                _find_button(_find_toplevel(self.app, "Watchlists"), "New")
                if _find_toplevel(self.app, "Watchlists") is not None else None
            ),
            "watchlist.add": lambda: (
                _find_button(_find_toplevel(self.app, "Watchlists"), "Add")
                if _find_toplevel(self.app, "Watchlists") is not None else None
            ),
            "watchlist.save": lambda: (
                _find_button(_find_toplevel(self.app, "Watchlists"), "Save and Close")
                if _find_toplevel(self.app, "Watchlists") is not None else None
            ),
            "scanner.tab": lambda: getattr(self.app, "_scanner_tab", None),
            "scanner.load": lambda: (
                _find_button(getattr(self.app, "_scanner_tab", None), "Load…").master
                if getattr(self.app, "_scanner_tab", None) is not None else None
            ),
            "scanner.template-list": lambda: getattr(
                self._scanner_picker,
                "_listbox",
                None,
            ),
            "scanner.template-load": lambda: (
                _find_button(self._scanner_picker, "Load")
                if self._scanner_picker is not None else None
            ),
            "entries.tab": lambda: getattr(self.app, "_entries_tab", None),
            "entries.tree": lambda: getattr(
                getattr(self.app, "_entries_tab", None),
                "_tree",
                None,
            ),
            "entries.arm": lambda: (
                self._tutorial_rules_dialog.buttons.get("Arm")
                if self._tutorial_rules_dialog is not None else None
            ),
            "exits.edit": lambda: (
                self._tutorial_rules_dialog.buttons.get("Edit Exit Strategies")
                if self._tutorial_rules_dialog is not None else None
            ),
            "position.exit-combo": lambda: self._tutorial_position_combo,
            "position.attach": lambda: self._tutorial_position_attach,
            "sandbox.random-date": lambda: (
                _find_button(
                    _find_toplevel(self.app, "Start Sandbox Session"),
                    "Random eligible date",
                )
                if _find_toplevel(self.app, "Start Sandbox Session") is not None else None
            ),
            "sandbox.start": lambda: (
                _find_button(_find_toplevel(self.app, "Start Sandbox Session"), "Start")
                if _find_toplevel(self.app, "Start Sandbox Session") is not None else None
            ),
            "sandbox.next": lambda: (
                self._tutorial_replay_dialog.buttons.get("Next bar (→)")
                if self._tutorial_replay_dialog is not None else None
            ),
            "sandbox.end": lambda: (
                self._tutorial_replay_dialog.buttons.get("End session")
                if self._tutorial_replay_dialog is not None else None
            ),
            "strategy.entry": lambda: getattr(getattr(self.app, "_strategy_tab", None), "_cb_entry", None),
            "strategy.exit": lambda: getattr(getattr(self.app, "_strategy_tab", None), "_cb_exit", None),
            "strategy.symbols": lambda: getattr(
                getattr(self.app, "_strategy_tab", None),
                "_entry_symbols",
                None,
            ),
            "strategy.interval": lambda: getattr(
                getattr(self.app, "_strategy_tab", None),
                "_cb_interval",
                None,
            ),
            "strategy.run": lambda: getattr(getattr(self.app, "_strategy_tab", None), "_btn_run", None),
            "strategy.report": lambda: getattr(
                getattr(self.app, "_strategy_tab", None),
                "_lbl_trades",
                None,
            ),
            "strategy.review-button": lambda: (
                self._tutorial_results_dialog.buttons.get("I reviewed these results")
                if self._tutorial_results_dialog is not None else None
            ),
            "strategy.recent": lambda: getattr(getattr(self.app, "_strategy_tab", None), "_tree_recent", None),
            "strategy.load": lambda: getattr(getattr(self.app, "_strategy_tab", None), "_btn_load_run", None),
            "reflection.text": lambda: (
                self.reflection_dialog.text_widget if self.reflection_dialog else None
            ),
            "reflection.save": lambda: (
                self.reflection_dialog.save_button if self.reflection_dialog else None
            ),
            "settings.dialog": lambda: _find_toplevel(self.app, "Settings"),
            "settings.dark": lambda: (
                _find_checkbutton(_find_toplevel(self.app, "Settings"), "Dark mode")
                if _find_toplevel(self.app, "Settings") is not None else None
            ),
            "settings.save": lambda: (
                _find_button(
                    _find_toplevel(self.app, "Settings"),
                    "Save and Close",
                )
                if _find_toplevel(self.app, "Settings") is not None else None
            ),
        }
        resolver = direct.get(target_id)
        if resolver is None:
            return self.app
        try:
            target = resolver()
            if target is None or not target.winfo_exists():
                return None
            return target
        except Exception:  # noqa: BLE001
            return None

    def _position_row(self) -> Any:
        tab = getattr(self.app, "_exits_tab", None)
        rows = getattr(tab, "_attach_rows", {}) if tab is not None else {}
        return rows.get(self._position_id)

    def _indicator_row(self, *, first: bool) -> Any:
        dialog = getattr(self.app, "_indicator_dialog", None)
        rows = getattr(dialog, "_rows", ()) if dialog is not None else ()
        if not rows:
            return None
        return rows[0] if first else rows[-1]

    def _indicator_kind_widget(self, *, first: bool) -> tk.Misc | None:
        row = self._indicator_row(first=first)
        return getattr(row, "kind_combo", None)

    def _indicator_length_widget(self, *, first: bool) -> tk.Misc | None:
        row = self._indicator_row(first=first)
        widgets = getattr(row, "param_widgets", {}) if row is not None else {}
        return widgets.get("length")

    def _position_combo(self) -> tk.Misc | None:
        row = self._position_row()
        return getattr(row, "_strategy_combo", None)

    def _position_attach_button(self) -> tk.Misc | None:
        row = self._position_row()
        return getattr(row, "_attach_btn", None)

    def _validate(self, validator: str) -> bool:
        if validator == "ticker:tut-ema":
            return self.app.ticker_var.get().strip().upper() == EMA_SYMBOL
        if validator == "interval:5m":
            return self.app.interval_var.get() == "5m"
        if validator == "extended:on":
            return bool(self.app.prepost_var.get())
        if validator == "extended:off":
            return not bool(self.app.prepost_var.get())
        if validator.startswith("event:"):
            return validator.split(":", 1)[1] in self._event_seen
        if validator == "credentials:provider":
            return bool(
                self.credential_dialog
                and self.credential_dialog.provider_var.get() != "Choose a provider"
            )
        if validator == "credentials:key":
            return bool(
                self.credential_dialog
                and self.credential_dialog.key_var.get().strip() == "DEMO-KEY"
            )
        if validator == "credentials:tested":
            return bool(self.credential_dialog and self.credential_dialog.tested)
        if validator == "credentials:saved":
            return bool(self.credential_dialog and self.credential_dialog.saved)
        if validator.startswith("indicator:ema:"):
            length = int(validator.rsplit(":", 1)[1])
            return any(
                self._is_ema_config(cfg)
                and int(cfg.params.get("length", 0)) == length
                for cfg in self.app._indicator_manager.list()
            )
        if validator.startswith("indicator:count:"):
            expected = int(validator.rsplit(":", 1)[1])
            return len(self.app._indicator_manager.list()) >= expected
        if validator == "indicator:kind:first:ema":
            configs = self.app._indicator_manager.list()
            return bool(configs and self._is_ema_config(configs[0]))
        if validator == "indicator:kind:last:ema":
            configs = self.app._indicator_manager.list()
            return bool(configs and self._is_ema_config(configs[-1]))
        if validator == "indicator:length:first:3":
            configs = self.app._indicator_manager.list()
            return bool(
                configs
                and self._is_ema_config(configs[0])
                and int(configs[0].params.get("length", 0)) == 3
            )
        if validator == "indicator:length:last:8":
            configs = self.app._indicator_manager.list()
            return bool(
                configs
                and self._is_ema_config(configs[-1])
                and int(configs[-1].params.get("length", 0)) == 8
            )
        if validator == "drawing:new":
            return self.app._drawings.count(EMA_SYMBOL) > self._drawing_baseline
        if validator == "watchlist:exists":
            return "Tutorial" in self.app._watchlists.list_names()
        if validator == "watchlist:ema":
            watchlist = self.app._watchlists.get("Tutorial")
            return watchlist is not None and EMA_SYMBOL in {
                symbol.upper() for symbol in watchlist.tickers
            }
        if validator == "watchlist:symbols":
            watchlist = self.app._watchlists.get("Tutorial")
            return watchlist is not None and {EMA_SYMBOL, SMA_SYMBOL}.issubset(
                {symbol.upper() for symbol in watchlist.tickers},
            )
        if validator == "watchlist:closed":
            return (
                _find_toplevel(self.app, "Watchlists") is None
                and self._validate("watchlist:symbols")
            )
        if validator == "tab:scanner":
            return self.app._notebook.select() == str(self.app._scanner_tab)
        if validator == "scanner:ema-trend":
            scan_id = self.app._scanner_tab.current_scan_id()
            scan = self.app._scanner_tab._library.get(scan_id)
            return scan is not None and "EMA(9) > EMA(21)" in scan.name
        if validator == "scanner:template-selected":
            picker = self._scanner_picker
            if picker is None:
                return False
            selection = picker._listbox.curselection()
            if not selection:
                return False
            return "EMA(9) > EMA(21)" in picker._items[selection[0]][1].name
        if validator == "entry:armed":
            return self.app._entry_evaluator.is_armed(EMA_ENTRY_ID)
        if validator == "entry:selected":
            return self.app._entries_tab.selected_strategy_id == EMA_ENTRY_ID
        if validator == "exit-editor:open":
            return _find_toplevel(self.app, "Exit Strategies") is not None
        if validator == "position:exit-selected":
            row = self._position_row()
            return bool(
                row
                and row._strategy_var.get() == "Tutorial - 3/8 EMA opposite cross"
            )
        if validator == "position:exit-attached":
            return bool(
                self._position_id
                and self.app._exit_evaluator.attached_strategy(self._position_id) is not None
            )
        if validator == "sandbox:active":
            return bool(self.app._is_sandbox_active())
        if validator == "sandbox:date":
            dialog = _find_toplevel(self.app, "Start Sandbox Session")
            return bool(
                dialog is not None
                and getattr(dialog, "_date_var", None) is not None
                and dialog._date_var.get().strip()
            )
        if validator == "sandbox:advanced":
            if not self.app._is_sandbox_active():
                return False
            now = self.app._sandbox.clock_ts()
            if self._sandbox_clock_baseline is None:
                self._sandbox_clock_baseline = now
                return False
            return now > self._sandbox_clock_baseline
        if validator == "sandbox:inactive":
            return not bool(self.app._is_sandbox_active())
        if validator == "strategy:ema-entry":
            return "Tutorial - 3/8 EMA cross (long)" in self.app._strategy_tab._var_entry_id.get()
        if validator == "strategy:ema-exit":
            return "Tutorial - 3/8 EMA opposite cross" in self.app._strategy_tab._var_exit_id.get()
        if validator == "strategy:sma-entry":
            return "Tutorial - 20/50 SMA cross (long)" in self.app._strategy_tab._var_entry_id.get()
        if validator == "strategy:sma-exit":
            return "Tutorial - 20/50 SMA opposite cross" in self.app._strategy_tab._var_exit_id.get()
        if validator == "strategy:ema-symbol":
            return self._strategy_symbol_selected(EMA_SYMBOL)
        if validator == "strategy:sma-symbol":
            return self._strategy_symbol_selected(SMA_SYMBOL)
        if validator == "strategy:interval:5m":
            return self.app._strategy_tab._var_interval.get() == "5m"
        if validator == "strategy:interval:1d":
            return self.app._strategy_tab._var_interval.get() == "1d"
        if validator == "strategy:ema-complete":
            return self._strategy_run_complete(EMA_SYMBOL)
        if validator == "strategy:sma-complete":
            return self._strategy_run_complete(SMA_SYMBOL)
        if validator == "strategy:reviewed":
            return self._results_reviewed
        if validator == "journal:selected":
            tab = self.app._strategy_tab
            return bool(tab._tree_recent.selection())
        if validator == "journal:loaded":
            tab = self.app._strategy_tab
            return tab._current_aggregate is not None and tab._current_run_dir is not None
        if validator == "reflection:text":
            return bool(self.reflection_dialog and self.reflection_dialog.text())
        if validator == "reflection:saved":
            return bool(self.reflection_dialog and self.reflection_dialog.saved)
        if validator == "settings:theme-changed":
            dialog = _find_toplevel(self.app, "Settings")
            var = getattr(dialog, "_dark_var", None) if dialog is not None else None
            return bool(
                var is not None
                and bool(var.get()) != self._settings_dark_baseline
                and bool(self.app.dark_var.get()) == bool(var.get())
            )
        if validator == "settings:closed":
            return (
                _find_toplevel(self.app, "Settings") is None
                and bool(self.app.dark_var.get()) != self._settings_dark_baseline
            )
        return False

    def _strategy_rules_selected(self, entry_name: str, exit_name: str) -> bool:
        tab = self.app._strategy_tab
        return (
            entry_name in tab._var_entry_id.get()
            and exit_name in tab._var_exit_id.get()
        )

    @staticmethod
    def _is_ema_config(config: Any) -> bool:
        if config.kind_id == "ema":
            return True
        return (
            config.kind_id == "ma"
            and str(config.params.get("ma_type", "")).upper() == "EMA"
        )

    def _strategy_symbol_selected(self, symbol: str) -> bool:
        tab = self.app._strategy_tab
        symbols = {
            item.strip().upper()
            for item in tab._var_universe_symbols.get().split(",")
            if item.strip()
        }
        return tab._var_universe_kind.get() == "symbols" and symbol in symbols

    def _strategy_universe_selected(self, symbol: str, interval: str) -> bool:
        tab = self.app._strategy_tab
        symbols = {
            item.strip().upper()
            for item in tab._var_universe_symbols.get().split(",")
            if item.strip()
        }
        return (
            tab._var_universe_kind.get() == "symbols"
            and symbol in symbols
            and tab._var_interval.get() == interval
        )

    def _strategy_run_complete(self, symbol: str) -> bool:
        tab = self.app._strategy_tab
        aggregate = tab._current_aggregate
        if aggregate is None or aggregate.trade_count < 1:
            return False
        result_symbols = {
            str(item.symbol).strip().upper()
            for item in aggregate.per_symbol
        }
        return symbol.upper() in result_symbols

    def _position_spotlight(self, target: tk.Misc | None) -> None:
        self._clear_spotlight()
        if self.callout is None:
            return
        if target is None:
            target = self.app
        try:
            host = target.winfo_toplevel()
            host.update_idletasks()
            target.update_idletasks()
            hx = host.winfo_rootx()
            hy = host.winfo_rooty()
            x = max(0, target.winfo_rootx() - hx)
            y = max(0, target.winfo_rooty() - hy)
            tw = max(1, target.winfo_width())
            th = max(1, target.winfo_height())
            tx = target.winfo_rootx()
            ty = target.winfo_rooty()
        except tk.TclError:
            return
        if target is not host:
            border_color = "#ffd43b"
            border_regions = (
                (x - 3, y - 3, tw + 6, 3),
                (x - 3, y + th, tw + 6, 3),
                (x - 3, y, 3, th),
                (x + tw, y, 3, th),
            )
            for rx, ry, rw, rh in border_regions:
                frame = tk.Frame(host, background=border_color, borderwidth=0)
                frame.place(x=max(0, rx), y=max(0, ry), width=max(1, rw), height=max(1, rh))
                frame.lift()
                self._overlay_frames.append(frame)
        self.callout.update_idletasks()
        screen_w = max(1, self.callout.winfo_screenwidth())
        screen_h = max(1, self.callout.winfo_screenheight())
        cw = min(max(460, self.callout.winfo_reqwidth() + 8), max(320, screen_w - 24))
        ch = min(max(220, self.callout.winfo_reqheight() + 8), max(180, screen_h - 60))
        margin = 12

        def fits(cx: int, cy: int) -> bool:
            return (
                margin <= cx <= screen_w - cw - margin
                and margin <= cy <= screen_h - ch - margin
            )

        def overlaps_target(cx: int, cy: int) -> bool:
            return not (
                cx + cw <= tx
                or tx + tw <= cx
                or cy + ch <= ty
                or ty + th <= cy
            )

        candidates = (
            (tx + tw + margin, ty),
            (tx - cw - margin, ty),
            (tx, ty + th + margin),
            (tx, ty - ch - margin),
            (screen_w - cw - margin, margin),
            (margin, margin),
            (screen_w - cw - margin, screen_h - ch - margin),
            (margin, screen_h - ch - margin),
        )
        chosen = next(
            (
                (cx, cy)
                for cx, cy in candidates
                if fits(cx, cy) and not overlaps_target(cx, cy)
            ),
            None,
        )
        if chosen is None:
            cx = max(margin, min(screen_w - cw - margin, tx))
            cy = max(margin, min(screen_h - ch - margin, ty))
        else:
            cx, cy = chosen
        self.callout.geometry(f"{cw}x{ch}+{cx}+{cy}")
        self.callout.lift()

    def _clear_spotlight(self) -> None:
        for frame in self._overlay_frames:
            try:
                frame.destroy()
            except tk.TclError:
                pass
        self._overlay_frames.clear()


class TutorialAppMixin:
    """ChartApp integration for normal first-run offers and Tutorial Mode."""

    _tutorial_offer: TutorialOfferDialog | None = None
    _tutorial_hub: TutorialHubDialog | None = None
    _tutorial_controller: TutorialController | None = None
    _tutorial_mode_banner: ttk.Frame | None = None

    def _schedule_tutorial_startup(self) -> None:
        if is_tutorial_mode():
            try:
                self.after_idle(self._initialize_tutorial_mode)
            except tk.TclError:
                pass
            return
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return
        try:
            self.after(500, self._maybe_offer_tutorial)
        except tk.TclError:
            pass

    def _maybe_offer_tutorial(self) -> None:
        progress = ProgressStore().load()
        if progress.offer_version_handled >= OFFER_VERSION:
            return
        try:
            if self.grab_current() is not None:
                self.after(500, self._maybe_offer_tutorial)
                return
        except tk.TclError:
            return
        if self._tutorial_offer is not None:
            try:
                if self._tutorial_offer.winfo_exists():
                    return
            except tk.TclError:
                pass
        self._tutorial_offer = TutorialOfferDialog(self, progress=progress)

    def _open_tutorial_hub(self) -> TutorialHubDialog:
        hub = self._tutorial_hub
        if hub is not None:
            try:
                if hub.winfo_exists():
                    hub.deiconify()
                    hub.lift()
                    hub.focus_force()
                    hub.refresh_from_store()
                    return hub
            except tk.TclError:
                pass
        hub = TutorialHubDialog(self)
        self._tutorial_hub = hub
        return hub

    def _initialize_tutorial_mode(self) -> None:
        try:
            self.title("TradingLab Tutorial Mode")
        except tk.TclError:
            return
        if self._tutorial_mode_banner is None:
            banner = ttk.Frame(self, padding=(8, 4))
            ttk.Label(
                banner,
                text=(
                    "TUTORIAL MODE - ISOLATED | AMD/NVDA via yfinance when online; "
                    "source bars not bundled; offline fallback | no real orders | "
                    "normal workspace unchanged"
                ),
                anchor="center",
                font="TkSmallCaptionFont",
                justify="center",
                wraplength=1500,
            ).pack(fill="x", expand=True)
            packed = self.pack_slaves()
            if packed:
                banner.pack(side="top", fill="x", before=packed[0])
            else:
                banner.pack(side="top", fill="x")
            self._tutorial_mode_banner = banner
        if self._tutorial_controller is None:
            self._tutorial_controller = TutorialController(self)
        lesson_id = os.environ.get(TUTORIAL_LESSON_ENV, "").strip()
        if lesson_id and lesson_by_id(lesson_id) is not None:
            self._tutorial_controller.start_lesson(lesson_id)
        else:
            self._open_tutorial_hub()

    def _stop_tutorial_ui(self) -> None:
        controller = self._tutorial_controller
        if controller is not None:
            controller.stop_lesson(show_hub=False)
        for attr in ("_tutorial_hub", "_tutorial_offer"):
            window = getattr(self, attr, None)
            if window is not None:
                try:
                    if window.winfo_exists():
                        window.destroy()
                except tk.TclError:
                    pass
            setattr(self, attr, None)
        banner = self._tutorial_mode_banner
        if banner is not None:
            try:
                banner.destroy()
            except tk.TclError:
                pass
            self._tutorial_mode_banner = None


__all__ = [
    "CredentialSimulationDialog",
    "TutorialAppMixin",
    "TutorialActionDialog",
    "TutorialCallout",
    "TutorialHubDialog",
    "TutorialOfferDialog",
    "TutorialPositionDialog",
    "TutorialReflectionDialog",
]
