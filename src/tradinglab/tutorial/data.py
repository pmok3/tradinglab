"""Live-derived display data and deterministic fixtures for Tutorial Mode."""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import datetime, time, timedelta

from ..constants import classify_session, interval_minutes, is_intraday
from ..models import Candle

EMA_SYMBOL = "TUT-EMA"
SMA_SYMBOL = "TUT-SMA"
EMA_ENTRY_ID = "tmpl-tutorial-ema-3-8-long"
EMA_EXIT_ID = "tmpl-tutorial-ema-3-8-exit"
SMA_ENTRY_ID = "tmpl-tutorial-sma-20-50-long"
SMA_EXIT_ID = "tmpl-tutorial-sma-20-50-exit"

_DISPLAY_COMPONENTS = ("AMD", "NVDA")
_DISPLAY_MIN_OVERLAP = 50
_DISPLAY_WEIGHTS = {
    EMA_SYMBOL: 0.55,
    SMA_SYMBOL: 0.45,
    "TUT-START": 0.50,
}
_DISPLAY_BASE_PRICES = {
    EMA_SYMBOL: 100.0,
    SMA_SYMBOL: 140.0,
    "TUT-START": 120.0,
}

TutorialUpstreamFetcher = Callable[[str, str], list[Candle] | None]


def fetch_tutorial_data(
    ticker: str = EMA_SYMBOL,
    interval: str = "5m",
) -> list[Candle]:
    """Return repeatable offline bars with enough crosses for both lessons."""
    symbol = (ticker or EMA_SYMBOL).upper()
    if is_intraday(interval):
        return _intraday_bars(symbol, interval)
    return _daily_bars(symbol, interval)


def make_tutorial_display_fetcher(
    upstream: TutorialUpstreamFetcher,
) -> TutorialUpstreamFetcher:
    """Return a live-derived tutorial fetcher with deterministic fallback."""

    def fetch(
        ticker: str = EMA_SYMBOL,
        interval: str = "5m",
    ) -> list[Candle]:
        try:
            derived = _fetch_live_composite(
                ticker,
                interval,
                upstream=upstream,
            )
        except Exception:  # noqa: BLE001
            derived = None
        return derived or fetch_tutorial_data(ticker, interval)

    return fetch


def _fetch_live_composite(
    ticker: str,
    interval: str,
    *,
    upstream: TutorialUpstreamFetcher,
) -> list[Candle] | None:
    first = upstream(_DISPLAY_COMPONENTS[0], interval)
    second = upstream(_DISPLAY_COMPONENTS[1], interval)
    if not first or not second:
        return None

    second_by_date = {bar.date: bar for bar in second}
    pairs = [(bar, second_by_date[bar.date]) for bar in first if bar.date in second_by_date]
    if len(pairs) < _DISPLAY_MIN_OVERLAP:
        return None

    first_close = float(pairs[-1][0].close)
    second_close = float(pairs[-1][1].close)
    if first_close <= 0 or second_close <= 0:
        return None

    symbol = (ticker or EMA_SYMBOL).upper()
    weight = _DISPLAY_WEIGHTS.get(symbol, 0.5)
    base_price = _DISPLAY_BASE_PRICES.get(symbol, 110.0)

    def blend(first_value: float, second_value: float) -> float:
        first_ratio = float(first_value) / first_close
        second_ratio = float(second_value) / second_close
        if first_ratio <= 0 or second_ratio <= 0:
            raise ValueError("tutorial composite requires positive prices")
        return base_price * math.exp(
            weight * math.log(first_ratio)
            + (1.0 - weight) * math.log(second_ratio),
        )

    result: list[Candle] = []
    for first_bar, second_bar in pairs:
        try:
            open_price = blend(first_bar.open, second_bar.open)
            close = blend(first_bar.close, second_bar.close)
            high = blend(first_bar.high, second_bar.high)
            low = blend(first_bar.low, second_bar.low)
        except (TypeError, ValueError, OverflowError):
            continue
        high = max(high, open_price, close)
        low = min(low, open_price, close)
        volume = int(math.sqrt(
            max(0, int(first_bar.volume))
            * max(0, int(second_bar.volume)),
        ))
        session = (
            first_bar.session
            if first_bar.session == second_bar.session
            else (
                classify_session(first_bar.date.hour, first_bar.date.minute)
                if is_intraday(interval)
                else "regular"
            )
        )
        result.append(Candle(
            date=first_bar.date,
            open=open_price,
            high=high,
            low=low,
            close=close,
            volume=volume,
            session=session,
        ))
    return result if len(result) >= _DISPLAY_MIN_OVERLAP else None


def _intraday_bars(symbol: str, interval: str) -> list[Candle]:
    step = max(1, interval_minutes(interval))
    today = datetime.now().date()
    day = today - timedelta(days=90)
    bars: list[Candle] = []
    index = 0
    while day <= today:
        if day.weekday() < 5:
            stamp = datetime.combine(day, time(4, 0))
            end = datetime.combine(day, time(20, 0))
            while stamp < end:
                phase = index / 34.0
                base = 100.0 if symbol == EMA_SYMBOL else 140.0
                close = base + 0.0025 * index + 3.8 * math.sin(phase)
                open_price = close - 0.18 * math.cos(phase * 1.7)
                high = max(open_price, close) + 0.32
                low = min(open_price, close) - 0.32
                session = classify_session(stamp.hour, stamp.minute)
                volume = 180_000 + int(55_000 * (1.0 + math.sin(index / 9.0)))
                if session != "regular":
                    volume = max(1, int(volume * 0.16))
                bars.append(Candle(
                    date=stamp,
                    open=open_price,
                    high=high,
                    low=low,
                    close=close,
                    volume=volume,
                    session=session,
                ))
                stamp += timedelta(minutes=step)
                index += 1
        day += timedelta(days=1)
    return bars


def _daily_bars(symbol: str, interval: str) -> list[Candle]:
    today = datetime.now().date()
    day = today - timedelta(days=1000)
    bars: list[Candle] = []
    index = 0
    stride = 1 if interval == "1d" else (7 if interval == "1wk" else 30)
    while day <= today:
        if day.weekday() < 5 and index % stride == 0:
            phase = index / 42.0
            base = 78.0 if symbol == SMA_SYMBOL else 105.0
            close = base + 0.018 * index + 10.5 * math.sin(phase)
            open_price = close - 0.7 * math.cos(phase * 1.3)
            high = max(open_price, close) + 1.1
            low = min(open_price, close) - 1.1
            bars.append(Candle(
                date=datetime.combine(day, time()),
                open=open_price,
                high=high,
                low=low,
                close=close,
                volume=1_000_000 + (index % 17) * 35_000,
                session="regular",
            ))
        day += timedelta(days=1)
        index += 1
    return bars


def seed_tutorial_strategies() -> tuple[str, ...]:
    """Write the four one-share crossover strategies into isolated storage."""
    from ..entries.model import (
        Direction,
        EntryStrategy,
        EntryTrigger,
        SizingKind,
        SizingRule,
        Universe,
    )
    from ..entries.model import (
        TriggerKind as EntryTriggerKind,
    )
    from ..entries.storage import save as save_entry
    from ..exits.model import (
        ExitLeg,
        ExitStrategy,
        ExitTrigger,
    )
    from ..exits.model import (
        TriggerKind as ExitTriggerKind,
    )
    from ..exits.storage import save as save_exit
    from ..scanner.model import (
        OP_CROSSES_ABOVE,
        OP_CROSSES_BELOW,
        Condition,
        FieldRef,
        Group,
    )

    def condition(kind: str, fast: int, slow: int, op: str, interval: str) -> Group:
        return Group(children=[
            Condition(
                left=FieldRef.indicator(kind, params={"length": fast}),
                op=op,
                params={
                    "right": FieldRef.indicator(kind, params={"length": slow}),
                    "lookback": 1,
                },
                interval=interval,
            ),
        ])

    definitions = (
        (
            EMA_ENTRY_ID,
            "Tutorial - 3/8 EMA cross (long)",
            EMA_EXIT_ID,
            "Tutorial - 3/8 EMA opposite cross",
            "ema",
            3,
            8,
            "5m",
            EMA_SYMBOL,
        ),
        (
            SMA_ENTRY_ID,
            "Tutorial - 20/50 SMA cross (long)",
            SMA_EXIT_ID,
            "Tutorial - 20/50 SMA opposite cross",
            "sma",
            20,
            50,
            "1d",
            SMA_SYMBOL,
        ),
    )
    written: list[str] = []
    for entry_id, entry_name, exit_id, exit_name, kind, fast, slow, interval, symbol in definitions:
        exit_strategy = ExitStrategy(
            id=exit_id,
            name=exit_name,
            legs=[ExitLeg(
                id=f"{exit_id}-leg",
                label="Opposite moving-average cross",
                triggers=[ExitTrigger(
                    id=f"{exit_id}-trigger",
                    kind=ExitTriggerKind.INDICATOR,
                    condition=condition(kind, fast, slow, OP_CROSSES_BELOW, interval),
                    interval=interval,
                    evaluate_intrabar=False,
                    qty_pct=100.0,
                    label=exit_name,
                )],
            )],
            eod_kill_switch=False,
            extra={"tutorial": True},
        )
        entry_strategy = EntryStrategy(
            id=entry_id,
            name=entry_name,
            direction=Direction.LONG,
            universe=Universe(symbols=(symbol,)),
            trigger=EntryTrigger(
                id=f"{entry_id}-trigger",
                kind=EntryTriggerKind.INDICATOR,
                condition=condition(kind, fast, slow, OP_CROSSES_ABOVE, interval),
                interval=interval,
                evaluate_intrabar=False,
                label=entry_name,
            ),
            sizing=SizingRule(kind=SizingKind.FIXED_QTY, qty=1.0),
            on_fill_exit_ids=(exit_id,),
            arm_window_start="00:00",
            arm_window_end="23:59",
            require_market_open=False,
            extra={"tutorial": True},
        )
        save_exit(exit_strategy)
        save_entry(entry_strategy)
        written.extend((entry_id, exit_id))
    return tuple(written)


__all__ = [
    "EMA_ENTRY_ID",
    "EMA_EXIT_ID",
    "EMA_SYMBOL",
    "SMA_ENTRY_ID",
    "SMA_EXIT_ID",
    "SMA_SYMBOL",
    "fetch_tutorial_data",
    "make_tutorial_display_fetcher",
    "seed_tutorial_strategies",
]
