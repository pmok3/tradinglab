from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from tradinglab.models import Candle
from tradinglab.strategy_tester import CostModel, evaluate_symbol
from tradinglab.tutorial.data import (
    EMA_ENTRY_ID,
    EMA_EXIT_ID,
    EMA_SYMBOL,
    SMA_ENTRY_ID,
    SMA_EXIT_ID,
    SMA_SYMBOL,
    fetch_tutorial_data,
    make_tutorial_display_fetcher,
    seed_tutorial_strategies,
)


def test_tutorial_data_is_repeatable_and_contains_session_variety() -> None:
    first = fetch_tutorial_data(EMA_SYMBOL, "5m")
    second = fetch_tutorial_data(EMA_SYMBOL, "5m")
    assert first == second
    assert len(first) > 5_000
    assert {bar.session for bar in first} == {"regular", "extended"}
    assert len(fetch_tutorial_data(SMA_SYMBOL, "1d")) > 500


def _market_bars(
    *,
    start: float,
    drift: float,
    volume: int,
) -> list[Candle]:
    stamp = datetime(2026, 1, 5)
    bars: list[Candle] = []
    for index in range(80):
        close = start * (1.0 + drift * index + 0.015 * (index % 7))
        open_price = close * (0.996 if index % 2 else 1.004)
        bars.append(Candle(
            date=stamp + timedelta(days=index),
            open=open_price,
            high=max(open_price, close) * 1.012,
            low=min(open_price, close) * 0.988,
            close=close,
            volume=volume + index * 10_000,
            session="regular",
        ))
    return bars


def test_display_fetcher_blends_normalized_amd_nvda_bars() -> None:
    source = {
        "AMD": _market_bars(start=110.0, drift=0.0015, volume=50_000_000),
        "NVDA": _market_bars(start=180.0, drift=0.0025, volume=35_000_000),
    }
    calls: list[tuple[str, str]] = []

    def upstream(symbol: str, interval: str):
        calls.append((symbol, interval))
        return source[symbol]

    fetch = make_tutorial_display_fetcher(upstream)
    bars = fetch(EMA_SYMBOL, "1d")

    assert calls == [("AMD", "1d"), ("NVDA", "1d")]
    assert len(bars) == 80
    assert bars[-1].close == pytest.approx(100.0)
    assert bars[-1].close != source["AMD"][-1].close
    assert bars[-1].close != source["NVDA"][-1].close
    assert all(bar.low <= min(bar.open, bar.close) for bar in bars)
    assert all(bar.high >= max(bar.open, bar.close) for bar in bars)
    assert all(bar.volume > 0 for bar in bars)

    swing_bars = fetch(SMA_SYMBOL, "5m")
    assert swing_bars[-1].close == pytest.approx(140.0)


def test_display_fetcher_falls_back_when_live_data_is_unavailable() -> None:
    fetch = make_tutorial_display_fetcher(lambda _symbol, _interval: None)

    assert fetch(EMA_SYMBOL, "5m") == fetch_tutorial_data(EMA_SYMBOL, "5m")


def test_seeded_strategies_use_one_share_and_opposite_cross_exits(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("TRADINGLAB_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("TRADINGLAB_CACHE_DIR", str(tmp_path))
    seed_tutorial_strategies()

    from tradinglab.entries.storage import load as load_entry
    from tradinglab.exits.storage import load as load_exit

    for symbol, interval, entry_id, exit_id in (
        (EMA_SYMBOL, "5m", EMA_ENTRY_ID, EMA_EXIT_ID),
        (SMA_SYMBOL, "1d", SMA_ENTRY_ID, SMA_EXIT_ID),
    ):
        entry = load_entry(entry_id)
        exit_strategy = load_exit(exit_id)
        assert entry.sizing.qty == 1.0
        assert entry.on_fill_exit_ids == (exit_id,)
        trigger = exit_strategy.legs[0].triggers[0]
        assert trigger.qty_pct == 100.0
        assert trigger.condition.children[0].op == "crosses_below"

        result = evaluate_symbol(
            symbol=symbol,
            candles=fetch_tutorial_data(symbol, interval),
            interval=interval,
            entry_strategy=entry,
            exit_strategy=exit_strategy,
            starting_cash=100_000,
            cost_model=CostModel(slippage_bps=0),
        )
        assert len(result.post_trades) >= 2
        assert len(result.fills) == 2 * len(result.post_trades)
