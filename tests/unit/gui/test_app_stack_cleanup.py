from unittest.mock import Mock

from tradinglab.entries.audit import KNOWN_KINDS as ENTRY_AUDIT_KINDS
from tradinglab.entries.audit import AuditLog as EntriesAuditLog
from tradinglab.exits.audit import KNOWN_KINDS as EXIT_AUDIT_KINDS
from tradinglab.exits.audit import AuditLog as ExitsAuditLog
from tradinglab.gui.entries_app import EntriesAppMixin
from tradinglab.gui.exits_app import ExitsAppMixin
from tradinglab.tutorial import runtime


class _EntriesApp(EntriesAppMixin):
    pass


class _ExitsApp(ExitsAppMixin):
    pass


def test_entries_stack_closes_audit_log() -> None:
    app = _EntriesApp()
    audit_log = Mock()
    app._entries_audit_log = audit_log

    app._close_entries_stack()

    audit_log.close.assert_called_once_with()
    assert app._entries_audit_log is None


def test_exits_stack_closes_audit_log() -> None:
    app = _ExitsApp()
    audit_log = Mock()
    app._audit_log = audit_log

    app._close_exits_stack()

    audit_log.close.assert_called_once_with()
    assert app._audit_log is None


def test_stack_teardown_allows_tutorial_root_cleanup(tmp_path, monkeypatch) -> None:
    root = tmp_path / "TradingLab-Tutorial-test"
    entries = EntriesAuditLog(root=root / "entries" / "audit")
    exits = ExitsAuditLog(root=root / "exits" / "audit")
    entries.append(sorted(ENTRY_AUDIT_KINDS)[0])
    exits.append(sorted(EXIT_AUDIT_KINDS)[0])

    entries_app = _EntriesApp()
    entries_app._entries_audit_log = entries
    entries_app._close_entries_stack()
    exits_app = _ExitsApp()
    exits_app._audit_log = exits
    exits_app._close_exits_stack()

    monkeypatch.setenv(runtime.TUTORIAL_MODE_ENV, "1")
    monkeypatch.setenv(runtime.TUTORIAL_ROOT_ENV, str(root))
    runtime.cleanup_tutorial_root()
    assert not root.exists()
