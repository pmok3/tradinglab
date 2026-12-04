"""Unit tests for the binary session model clean break (Wave 1C).

Verifies:
* ``Candle.is_extended`` is True strictly for ``session == "extended"``
  (clean break: False for ``"regular"``, ``"gap"``, and retired
  ``"pre"``/``"post"`` labels).
* ``SeriesArrays.tooltip_text`` renders ``[EXT] `` for extended bars and
  no session prefix for regular bars.
* ``disk_cache.load`` performs no legacy ``"pre"``/``"post"`` translation.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from tradinglab import disk_cache
from tradinglab.core.series import SeriesArrays
from tradinglab.models import Candle


def _bar(session: str, hour: int = 10, minute: int = 0) -> Candle:
    return Candle(
        date=datetime(2026, 12, 7, hour, minute),
        open=100.0,
        high=101.0,
        low=99.0,
        close=100.5,
        volume=1000,
        session=session,
    )


class TestBinaryCandleSession:
    @pytest.mark.parametrize(
        "session,expected",
        [
            ("extended", True),
            ("regular", False),
            ("gap", False),
            # Clean break: no legacy compatibility for retired labels.
            ("pre", False),
            ("post", False),
        ],
    )
    def test_is_extended_strictly_binary(self, session: str, expected: bool) -> None:
        assert _bar(session).is_extended is expected


class TestSeriesTooltipTag:
    def test_extended_bar_shows_ext_tag(self) -> None:
        candles = [
            _bar("extended", hour=21, minute=5),
            _bar("regular", hour=9, minute=30),
            _bar("extended", hour=16, minute=30),
        ]
        sa = SeriesArrays(candles, lambda c: c.date.strftime("%Y-%m-%d %H:%M"))
        assert sa.tooltip_text(0).startswith("[EXT] ")
        assert not sa.tooltip_text(1).startswith("[")
        assert sa.tooltip_text(2).startswith("[EXT] ")
        assert "[PRE]" not in sa.tooltip_text(0)
        assert "[POST]" not in sa.tooltip_text(2)


class TestDiskCacheCleanBreak:
    def test_load_does_not_rewrite_legacy_pre_post(self, tmp_path, monkeypatch) -> None:
        monkeypatch.setattr("tradinglab.disk_cache._cache_dir", lambda: tmp_path)
        key = ("yfinance", "AMD", "5m")
        path = disk_cache._path_for(*key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            '{"d":"2026-12-06T21:00:00-05:00","o":100.0,"h":101.0,"l":99.0,"c":100.5,"v":50,"s":"extended"}\n'
            '{"d":"2026-12-07T08:00:00-05:00","o":100.5,"h":101.5,"l":100.0,"c":101.0,"v":60,"s":"pre"}\n',
            encoding="utf-8",
        )
        loaded = disk_cache.load(*key)
        assert loaded is not None
        assert len(loaded) == 2
        assert loaded[0].session == "extended"
        assert loaded[0].is_extended is True
        # Legacy "pre" is NOT silently upgraded to "extended".
        assert loaded[1].session == "pre"
        assert loaded[1].is_extended is False
