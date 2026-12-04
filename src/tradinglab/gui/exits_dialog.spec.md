# gui/exits_dialog.py — Spec

Last updated: 2026-12-04

The library pane has zero resize weight: its measured filter/button width is
reserved while the editor receives resize slack. This prevents a stale narrow
window with enlarged fonts from clipping the final library filter; it does not
size the whole editor from an indicator tree's natural request.
Library action rows reserve their bottom allocation before the expanding
Listbox, which yields height instead of hiding New/Bracket/Delete/Import/Export.

## Purpose

Top-level editor for `ExitStrategy` records. Two panes:
**Library** (saved strategies / templates) and **Editor** (leg +
trigger form). Edits are committed via Save (atomic JSON write +
evaluator notify). The dialog is a singleton per-app: re-opening
focuses the existing window rather than spawning a duplicate.

## Public API

```python
def open_exits_dialog(app: tk.Misc, *,
                      on_library_changed: Callable[[], None] | None = None) -> ExitsDialog
    """Singleton entry-point: open the dialog (focus if already open),
    storing the instance on app._exits_dialog."""

def make_bracket_strategy(*, target_unit: str, target_value: float,
                          stop_unit: str, stop_value: float,
                          qty_pct: float = 100.0,
                          name: str = "Bracket") -> ExitStrategy
    """Helper used by the '+ Bracket' template button."""

class ExitsDialog(BaseEditorDialog):
    def __init__(self, master, *,
                 on_library_changed: Callable[[], None] | None = None) -> None
    @property
    def draft(self) -> ExitStrategy | None
    @property
    def library(self) -> tuple[ExitStrategy, ...]
    @property
    def broken(self) -> tuple[_exits_storage.BrokenStrategy, ...]
    def refresh_library(self) -> None
    def load_strategy_into_editor(strategy: ExitStrategy | None) -> None
    def get_draft(self) -> ExitStrategy | None
    def _on_new(self) -> None
    def _on_bracket(self) -> None
    def _on_delete(self) -> None
    def _on_import(self) -> None
    def _on_export(self) -> None
    def _on_validate(self) -> list[str]
    def _on_save(self) -> None
    def _on_cancel(self) -> None       # BaseModalDialog hook
    def _on_primary(self) -> None      # BaseModalDialog hook -> _on_save
```

## Modal plumbing

`ExitsDialog` subclasses :class:`gui._modal_base.BaseEditorDialog`
(audit item #4; was ``BaseModalDialog``. Geometry key ``"dlg.exits"``,
default ``1400x780``). The base class owns ``title`` / ``transient`` /
``grab_set`` / ESC+Return bindings / WM_DELETE / persistent geometry
**and the shared editor footer**; the constructor just builds widgets +
calls ``self._finalize_modal(primary=self._on_save,
cancel=self._on_cancel)`` at the end. The footer is built via
``self._build_editor_footer(editor_outer, on_validate=…,
on_save_close=self._on_save, on_cancel=self._on_cancel,
save_close_text="Save", cancel_text="Close")`` — this dialog keeps its
``[Validate] [Save] [Close]`` wording (no Apply button: ``on_apply`` is
not passed, so that slot is suppressed) and the same order, so the
migration is not user-visible. ``_status_var`` / ``_status_lbl`` now come
from the shared base / footer builder rather than being constructed
inline.

`_on_cancel` simply destroys the window — edits live in
``self._draft`` (a deep clone via dict round-trip) and are never
written to disk until Save, so cancel needs no explicit revert.
`_on_primary` delegates to `_on_save`. The footer ``[Close]``
button is wired to `_on_cancel` so ESC, the X, and the button
all share one path.

## Native-widget theming

The Library pane uses a classic `tk.Listbox`, so construction explicitly applies the active theme via `gui.native_theme`: `tree_bg` / `tree_fg` for rows, `spine` for selection and focus ring, and no native border. `tests/unit/gui/test_native_widget_dark_theme.py` pins the dark-mode colors.

## Combobox-wheel guard (CLAUDE.md §7.11)

``protect_combobox_wheel(self, scroll_target=self._legs_canvas)``
runs **(a)** once at the end of ``__init__`` after the initial
build, and **(b)** at the bottom of every ``_rebuild_editor``
call. The rebuild path destroys + recreates the per-leg widget
tree (trigger-kind / interval comboboxes, offset / qty spinboxes)
on every leg add/remove, OCO group mutation, or library load —
fresh widgets start with no bindings, so the guard must be
re-applied. Idempotent so the double-call at initial build is
harmless.

## Layout

```
+-- Library ------+-- Editor ----------------------------------------+
| Name | Kind     |  Header: name / EOD kill-switch + cutoff + offset|
| Show filter     |    (cutoff & offset disabled when EOD unchecked) |
| [+ New]         |  Legs: one _LegFrame per leg                    |
| [+ New]         |    each leg owns _TriggerRow children            |
| [+ Bracket]     |  OCO Groups: leg chips + cancel_on dropdowns    |
| [Delete]        |                                                  |
| [Import]        |                                                  |
| [Export]        |  [Validate] [Save] [Close]                       |
+-----------------+--------------------------------------------------+
```

## Dependencies

- `..exits.{model, storage}`.
- `.exits_dialog_widgets._BracketDialog / _LegFrame / _TriggerRow /
  _OCOGroupRow / _FieldSpec`.
- Optional `on_library_changed` callback for live tab refresh after
  save/delete/import.

## Design Decisions

- **Singleton via `app._exits_dialog`.** Prevents two concurrent editors
  writing the same file; re-opening focuses the live dialog.
- **Bracket helper** (`make_bracket_strategy`) is a function so unit
  tests can build a bracket without instantiating Tk.
- **Save runs `validate_strategy`** and surfaces errors in the status label;
  doesn't dismiss on failure.
- **OCO groups are first-class editor rows.** The editor exposes an OCO
  section where each group is a row of leg chips plus a `cancel_on`
  dropdown; duplicate leg membership is highlighted and rejected by
  validation.
- **Mine | Templates | All filter** (audit `template-filter`). A radio
  segment above the library `Listbox` filters the saved-strategy *view*;
  it **defaults to "All" every time the dialog opens** (session-only
  `tk.StringVar`, NOT persisted) so the ~22 bundled starter templates
  seeded on first run are visible alongside the user's own exit
  strategies (switch to "Mine" to declutter). A strategy is a
  *bundled template* iff its `id` starts with `tmpl-` (`_is_template`) —
  NOT `created_with.template` (a copy keeps a UUID id and stays "Mine").
  `_populate_library_listbox` rebuilds the listbox from the filtered
  subset and stores it as `self._visible_library`; `_on_library_select`
  indexes **`_visible_library`** (NOT `self._library`) so a clicked row
  maps to the correct strategy under any filter. Segment labels carry
  live counts; an empty view shows a muted hint.

## Invariants

- One ExitsDialog per `ChartApp` at a time.
- Library pane is sorted deterministically by `(name.lower(), id)`.
- Cancel produces no side effects.
- Save produces exactly one `storage.save(...)` write on success; save/delete/import invoke `on_library_changed`.

## See also

- Widgets: [`exits_dialog_widgets.spec.md`](exits_dialog_widgets.spec.md).
- Mirror: [`entries_dialog.spec.md`](entries_dialog.spec.md).
