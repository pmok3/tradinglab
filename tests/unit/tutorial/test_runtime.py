from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from tradinglab import data as data_package
from tradinglab.tutorial import runtime
from tradinglab.tutorial.data import EMA_SYMBOL, fetch_tutorial_data


def test_launch_tutorial_uses_isolated_root_and_shared_progress_path(
    tmp_path,
    monkeypatch,
) -> None:
    progress = tmp_path / "normal" / "tutorial_progress.json"
    monkeypatch.setattr("tradinglab.tutorial.progress.progress_path", lambda: progress)
    monkeypatch.setattr(runtime.tempfile, "mkdtemp", lambda **_kwargs: str(tmp_path / "isolated"))
    captured = {}

    class FakeProcess:
        pid = 123

        def poll(self):
            return None

    def fake_popen(command, env):
        captured["command"] = command
        captured["env"] = env
        return FakeProcess()

    monkeypatch.setattr(runtime, "_active_tutorial_process", None)
    monkeypatch.setattr(runtime.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(runtime.sys, "frozen", False, raising=False)

    process = runtime.launch_tutorial("chart-basics")

    assert process.pid == 123
    assert captured["command"][-2:] == ["-m", "tradinglab"]
    env = captured["env"]
    assert env["TRADINGLAB_TUTORIAL_MODE"] == "1"
    assert env["TRADINGLAB_DATA_DIR"] == str(tmp_path / "isolated")
    assert env["TRADINGLAB_TUTORIAL_PROGRESS_PATH"] == str(progress)
    assert env["TRADINGLAB_TUTORIAL_LESSON"] == "chart-basics"


def test_launch_tutorial_reuses_running_child(tmp_path, monkeypatch) -> None:
    progress = tmp_path / "tutorial_progress.json"
    monkeypatch.setattr("tradinglab.tutorial.progress.progress_path", lambda: progress)
    monkeypatch.setattr(runtime.tempfile, "mkdtemp", lambda **_kwargs: str(tmp_path / "isolated"))

    class FakeProcess:
        def poll(self):
            return None

    process = FakeProcess()
    popen = SimpleNamespace()
    popen.call_count = 0

    def fake_popen(_command, env):
        popen.call_count += 1
        popen.env = env
        return process

    monkeypatch.setattr(runtime, "_active_tutorial_process", None)
    monkeypatch.setattr(runtime.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(runtime.sys, "frozen", True, raising=False)

    assert runtime.launch_tutorial() is process
    assert runtime.launch_tutorial("chart-basics") is process
    assert popen.call_count == 1


def test_cleanup_refuses_non_tutorial_directory(tmp_path, monkeypatch) -> None:
    keep = tmp_path / "important"
    keep.mkdir()
    monkeypatch.setenv(runtime.TUTORIAL_MODE_ENV, "1")
    monkeypatch.setenv(runtime.TUTORIAL_ROOT_ENV, str(keep))
    runtime.cleanup_tutorial_root()
    assert keep.is_dir()

    remove = tmp_path / "TradingLab-Tutorial-test"
    remove.mkdir()
    monkeypatch.setenv(runtime.TUTORIAL_ROOT_ENV, str(remove))
    runtime.cleanup_tutorial_root()
    assert not remove.exists()


def test_configure_uses_live_yfinance_only_for_tutorial_display(
    tmp_path,
    monkeypatch,
) -> None:
    captured = {}

    def upstream(_symbol, _interval):
        return None

    monkeypatch.setattr(runtime, "_configured", False)
    monkeypatch.setenv(runtime.TUTORIAL_MODE_ENV, "1")
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("TRADINGLAB_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("TRADINGLAB_CACHE_DIR", str(tmp_path))
    monkeypatch.setitem(data_package.DATA_SOURCES, "yfinance", upstream)
    monkeypatch.setattr(
        data_package,
        "register_source",
        lambda name, fetcher, **_kwargs: captured.setdefault(name, fetcher),
    )
    monkeypatch.setattr(
        "tradinglab.events.register_event_source",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        "tradinglab.templates.seed_default_templates_if_empty",
        lambda: None,
    )
    monkeypatch.setattr(
        "tradinglab.tutorial.data.seed_tutorial_strategies",
        lambda: (),
    )
    monkeypatch.setattr(runtime.atexit, "register", lambda _callback: None)

    runtime.configure_tutorial_process()

    assert captured["tutorial"](EMA_SYMBOL, "5m") == fetch_tutorial_data(
        EMA_SYMBOL,
        "5m",
    )
    assert captured["yfinance"] is fetch_tutorial_data
