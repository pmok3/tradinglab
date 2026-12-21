"""Tutorial Mode process launch, isolation, and startup configuration."""

from __future__ import annotations

import atexit
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TUTORIAL_MODE_ENV = "TRADINGLAB_TUTORIAL_MODE"
TUTORIAL_ROOT_ENV = "TRADINGLAB_TUTORIAL_ROOT"
TUTORIAL_LESSON_ENV = "TRADINGLAB_TUTORIAL_LESSON"

_configured = False
_active_tutorial_process: subprocess.Popen | None = None


def is_tutorial_mode() -> bool:
    return os.environ.get(TUTORIAL_MODE_ENV, "").strip().lower() in (
        "1", "true", "yes", "on",
    )


def launch_tutorial(lesson_id: str = "") -> subprocess.Popen:
    """Launch a real TradingLab process with an isolated temporary data root."""
    global _active_tutorial_process
    process = _active_tutorial_process
    if process is not None and process.poll() is None:
        return process

    from .progress import progress_path

    root = Path(tempfile.mkdtemp(prefix="TradingLab-Tutorial-"))
    env = os.environ.copy()
    env[TUTORIAL_MODE_ENV] = "1"
    env[TUTORIAL_ROOT_ENV] = str(root)
    env["TRADINGLAB_DATA_DIR"] = str(root)
    env["TRADINGLAB_CACHE_DIR"] = str(root)
    env["TRADINGLAB_TUTORIAL_PROGRESS_PATH"] = str(progress_path())
    env["TRADINGLAB_STARTUP_SOURCE"] = "tutorial"
    env["TRADINGLAB_NO_SPLASH"] = "1"
    env["TRADINGLAB_PREFETCH_SCHEDULER"] = "off"
    if lesson_id:
        env[TUTORIAL_LESSON_ENV] = lesson_id
    else:
        env.pop(TUTORIAL_LESSON_ENV, None)
    command = [sys.executable] if getattr(sys, "frozen", False) else [
        sys.executable,
        "-m",
        "tradinglab",
    ]
    try:
        process = subprocess.Popen(command, env=env)
        _active_tutorial_process = process
        return process
    except Exception:
        shutil.rmtree(root, ignore_errors=True)
        raise


def configure_tutorial_process() -> None:
    """Install deterministic sources and fixtures before ChartApp construction."""
    global _configured
    if _configured or not is_tutorial_mode():
        return
    _configured = True
    os.environ.setdefault("TRADINGLAB_STARTUP_SOURCE", "tutorial")
    os.environ.setdefault("TRADINGLAB_PREFETCH_SCHEDULER", "off")
    os.environ.setdefault("TRADINGLAB_NO_SPLASH", "1")

    from ..data import DATA_SOURCES, register_source
    from ..events import fetch_synthetic_events, register_event_source
    from ..templates import seed_default_templates_if_empty
    from .data import (
        fetch_tutorial_data,
        make_tutorial_display_fetcher,
        seed_tutorial_strategies,
    )

    upstream = DATA_SOURCES.get("yfinance")
    display_fetcher = (
        make_tutorial_display_fetcher(upstream)
        if upstream is not None and not os.environ.get("PYTEST_CURRENT_TEST")
        else fetch_tutorial_data
    )
    register_source("tutorial", display_fetcher)
    register_source("yfinance", fetch_tutorial_data)
    register_event_source("tutorial", fetch_synthetic_events)
    register_event_source("yfinance", fetch_synthetic_events)
    seed_default_templates_if_empty()
    seed_tutorial_strategies()
    atexit.register(cleanup_tutorial_root)


def cleanup_tutorial_root() -> None:
    if not is_tutorial_mode():
        return
    raw = os.environ.get(TUTORIAL_ROOT_ENV, "").strip()
    if not raw:
        return
    root = Path(raw)
    if root.name.startswith("TradingLab-Tutorial-"):
        shutil.rmtree(root, ignore_errors=True)


__all__ = [
    "TUTORIAL_LESSON_ENV",
    "TUTORIAL_MODE_ENV",
    "TUTORIAL_ROOT_ENV",
    "cleanup_tutorial_root",
    "configure_tutorial_process",
    "is_tutorial_mode",
    "launch_tutorial",
]
