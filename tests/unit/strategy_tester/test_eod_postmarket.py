"""Regression tests for the EOD kill switch RTH-only constraint.

The ``eod_kill_switch`` must synthesise flatten fills on **regular-session
bars only** (Mon-Fri, 09:30-16:00 ET). If the input candle stream contains
postmarket bars (e.g. 1m yfinance data extending to 20:00 ET), the kill
previously landed on the last bar of the day at the postmarket close —
producing incorrect P&L and screenshots dated at extended-hours prices.

See landmine CLAUDE.md §7.12 and ``evaluator._find_last_rth_bar_at_or_before``.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from tradinglab.entries.model import (
    Direction,
    EntryStrategy,
    EntryTrigger,
    ShareRounding,
    SizingKind,
    SizingRule,
)
from tradinglab.entries.model import (
    TriggerKind as EntryTriggerKind,
)
from tradinglab.entries.model import (
    Universe as EntryUniverse,
)
from tradinglab.exits.model import (
    ExitLeg,
    ExitStrategy,
    ExitTrigger,
)
from tradinglab.exits.model import (
    TriggerKind as ExitTriggerKind,
)
from tradinglab.models import Candle
from tradinglab.strategy_tester import CostModel, evaluate_symbol

_ET = ZoneInfo("America/New_York")


# ---------------------------------------------------------------------------
# Candle factories
# ---------------------------------------------------------------------------


def _build_candles(
    *,
    day: datetime,
    start_time: time,
    end_time: time,
    step_minutes: int = 5,
    start_price: float = 100.0,
    price_step: float = 0.1,
) -> list[Candle]:
    """Build linearly-rising candles for ``day`` between ``start_time`` and
    ``end_time`` (both ET, inclusive)."""
    out: list[Candle] = []
    t = day.replace(
        hour=start_time.hour, minute=start_time.minute, second=0, microsecond=0,
        tzinfo=_ET,
    )
    end_dt = day.replace(
        hour=end_time.hour, minute=end_time.minute, second=0, microsecond=0,
        tzinfo=_ET,
    )
    price = start_price
    while t <= end_dt:
        op = price
        cl = price + price_step
        hi = max(op, cl) + 0.05
        lo = min(op, cl) - 0.05
        out.append(Candle(date=t, open=op, high=hi, low=lo, close=cl,
                          volume=1000, session="regular"))
        price = cl
        t = t + timedelta(minutes=step_minutes)
    return out


def _market_long_strategy(*, require_market_open: bool = True,
                           arm_start: str = "09:35",
                           arm_end: str = "15:30") -> EntryStrategy:
    s = EntryStrategy(
        id="entry-eod-pm",
        name="Market Long",
        direction=Direction.LONG,
        universe=EntryUniverse(symbols=("TEST",)),
        trigger=EntryTrigger(kind=EntryTriggerKind.MARKET),
        sizing=SizingRule(
            kind=SizingKind.FIXED_QTY, qty=5.0,
            share_rounding=ShareRounding.DOWN,
        ),
        max_fires_per_session_per_symbol=1,
    )
    s.require_market_open = require_market_open
    s.arm_window_start = arm_start
    s.arm_window_end = arm_end
    return s


def _eod_only_exit() -> ExitStrategy:
    return ExitStrategy(
        id="exit-eod-only",
        name="EOD only",
        legs=[],
        eod_kill_switch=True,
    )


def _time_of_day_exit(cutoff: str) -> ExitStrategy:
    return ExitStrategy(
        id="exit-tod",
        name="time-of-day",
        legs=[
            ExitLeg(
                id="leg-tod",
                triggers=[
                    ExitTrigger(
                        kind=ExitTriggerKind.TIME_OF_DAY,
                        time_of_day=cutoff,
                        qty_pct=100.0,
                    ),
                ],
            ),
        ],
        eod_kill_switch=False,
    )


def _et_hhmm(fill_ts: float) -> tuple[int, int]:
    dt = datetime.fromtimestamp(fill_ts, tz=_ET)
    return (dt.hour, dt.minute)


# ---------------------------------------------------------------------------
# Test 1: per-day kill prefers RTH close over postmarket
# ---------------------------------------------------------------------------


def test_per_day_eod_kill_lands_on_rth_close_not_postmarket() -> None:
    """Monday 09:30→19:55 ET + Tuesday 09:30→11:00 ET, eod_kill_switch=True.

    The Tuesday-rollover per-day kill MUST flatten at Monday's 16:00 ET bar,
    NOT at Monday's 19:55 ET postmarket bar.
    """
    monday = datetime(2026, 1, 5)
    tuesday = datetime(2026, 1, 6)
    candles = (
        _build_candles(day=monday, start_time=time(9, 30), end_time=time(19, 55))
        + _build_candles(day=tuesday, start_time=time(9, 30), end_time=time(11, 0))
    )

    result = evaluate_symbol(
        symbol="TEST",
        candles=candles,
        interval="5m",
        entry_strategy=_market_long_strategy(),
        exit_strategy=_eod_only_exit(),
        starting_cash=1_000_000.0,
        cost_model=CostModel(),
    )
    sells = [f for f in result.fills if f.side.value == "sell"]
    assert sells, "expected at least one EOD-kill SELL fill"

    # The first SELL is the per-day kill at Monday's rollover.
    per_day_sell = sells[0]
    hh, mm = _et_hhmm(float(per_day_sell.fill_ts))
    # The bar selected MUST be a Monday RTH bar (≤ 16:00 ET).
    assert (hh, mm) <= (16, 0), (
        f"per-day EOD kill landed at {hh:02d}:{mm:02d} ET (postmarket); "
        "expected a regular-session bar at ≤ 16:00 ET"
    )
    # Sanity: confirm it's actually on Monday, not Tuesday.
    et_dt = datetime.fromtimestamp(float(per_day_sell.fill_ts), tz=_ET)
    assert et_dt.date() == monday.date(), (
        f"per-day kill timestamp {et_dt} is not on Monday {monday.date()}"
    )


# ---------------------------------------------------------------------------
# Test 2: end-of-run kill prefers RTH close over postmarket
# ---------------------------------------------------------------------------


def test_end_of_run_eod_kill_lands_on_rth_close_not_postmarket() -> None:
    """Monday 09:30 → 19:55 ET only, position open at end-of-run.

    The end-of-run kill MUST flatten at a Monday RTH bar (≤ 16:00 ET),
    NOT at the very last bar at 19:55 ET.
    """
    monday = datetime(2026, 1, 5)
    candles = _build_candles(day=monday, start_time=time(9, 30), end_time=time(19, 55))

    result = evaluate_symbol(
        symbol="TEST",
        candles=candles,
        interval="5m",
        entry_strategy=_market_long_strategy(),
        exit_strategy=_eod_only_exit(),
        starting_cash=1_000_000.0,
        cost_model=CostModel(),
    )
    sells = [f for f in result.fills if f.side.value == "sell"]
    assert len(sells) == 1, f"expected exactly 1 end-of-run SELL, got {len(sells)}"

    hh, mm = _et_hhmm(float(sells[0].fill_ts))
    assert (hh, mm) <= (16, 0), (
        f"end-of-run EOD kill landed at {hh:02d}:{mm:02d} ET (postmarket); "
        "expected a regular-session bar at ≤ 16:00 ET"
    )


# ---------------------------------------------------------------------------
# Test 3: no RTH bars → kill silently skipped, no crash
# ---------------------------------------------------------------------------


def test_eod_kill_skipped_when_no_rth_bars_exist() -> None:
    """Only premarket bars (04:00-09:25 ET). With an entry that fires
    pre-market (require_market_open=False, blank arm window), a position
    is opened but the timeline contains zero RTH bars. The end-of-run kill
    must skip cleanly (no exit, no exception)."""
    monday = datetime(2026, 1, 5)
    candles = _build_candles(day=monday, start_time=time(4, 0), end_time=time(9, 25))

    entry = _market_long_strategy(
        require_market_open=False, arm_start="", arm_end="",
    )

    # Should not raise.
    result = evaluate_symbol(
        symbol="TEST",
        candles=candles,
        interval="5m",
        entry_strategy=entry,
        exit_strategy=_eod_only_exit(),
        starting_cash=1_000_000.0,
        cost_model=CostModel(),
    )
    buys = [f for f in result.fills if f.side.value == "buy"]
    sells = [f for f in result.fills if f.side.value == "sell"]
    assert buys, "sanity: expected at least one BUY in premarket window"
    assert sells == [], (
        f"expected NO SELL fills when no RTH bars exist (kill must skip); "
        f"got {len(sells)} SELL fills at {[_et_hhmm(float(f.fill_ts)) for f in sells]}"
    )


# ---------------------------------------------------------------------------
# Test 4: RTH-only data — backwards compatibility
# ---------------------------------------------------------------------------


def test_eod_kill_unchanged_for_rth_only_data() -> None:
    """RTH-only data (09:35-15:30 ET): the fix must NOT change behaviour.
    The end-of-run kill should land on the very last bar (which is also
    the last RTH bar)."""
    monday = datetime(2026, 1, 5)
    candles = _build_candles(day=monday, start_time=time(9, 35), end_time=time(15, 30))

    result = evaluate_symbol(
        symbol="TEST",
        candles=candles,
        interval="5m",
        entry_strategy=_market_long_strategy(),
        exit_strategy=_eod_only_exit(),
        starting_cash=1_000_000.0,
        cost_model=CostModel(),
    )
    sells = [f for f in result.fills if f.side.value == "sell"]
    assert len(sells) == 1, f"expected 1 end-of-run SELL, got {len(sells)}"

    # The fill_ts should equal the last bar's ts (which is 15:30 ET).
    last_bar_ts = int(candles[-1].date.timestamp())
    assert int(sells[0].fill_ts) == last_bar_ts, (
        f"end-of-run kill fill_ts {sells[0].fill_ts} != last RTH bar ts {last_bar_ts}"
    )
    hh, mm = _et_hhmm(float(sells[0].fill_ts))
    assert (hh, mm) == (15, 30)


# ---------------------------------------------------------------------------
# Test 5: TIME_OF_DAY trigger is NOT affected by the RTH-only fix
# ---------------------------------------------------------------------------


def test_time_of_day_exit_fires_in_postmarket_data_unchanged() -> None:
    """The TIME_OF_DAY trigger lives in ``_exit_time_of_day`` (a separate
    code path) and must still fire at its authored time even on postmarket
    bars. This guards against accidental scope-creep of the RTH-only kill
    constraint into the TIME_OF_DAY handler.
    """
    monday = datetime(2026, 1, 5)
    candles = _build_candles(day=monday, start_time=time(9, 30), end_time=time(19, 55))

    # arm window allows postmarket entries so we can verify the TOD exit
    # fires even when the position is opened/held into extended hours.
    entry = _market_long_strategy(
        require_market_open=False, arm_start="", arm_end="",
    )
    # Cutoff at 18:00 ET — well inside postmarket hours.
    exit_strat = _time_of_day_exit("18:00")

    result = evaluate_symbol(
        symbol="TEST",
        candles=candles,
        interval="5m",
        entry_strategy=entry,
        exit_strategy=exit_strat,
        starting_cash=1_000_000.0,
        cost_model=CostModel(),
    )
    sells = [f for f in result.fills if f.side.value == "sell"]
    assert sells, "expected TIME_OF_DAY exit to fire even on postmarket bars"
    hh, mm = _et_hhmm(float(sells[0].fill_ts))
    # First fill at/after 18:00 ET — postmarket.
    assert (hh, mm) >= (18, 0), (
        f"TIME_OF_DAY exit fired at {hh:02d}:{mm:02d} ET; "
        "expected at/after 18:00 ET cutoff (postmarket)"
    )


# ---------------------------------------------------------------------------
# Test 6: both kill paths flatten at the last RTH bar's CLOSE (market-on-close)
# ---------------------------------------------------------------------------


def _last_rth_candle(candles: list[Candle]) -> Candle:
    """Return the last candle at or before 16:00 ET on a weekday."""
    rth = [
        c for c in candles
        if c.date.weekday() < 5 and (9, 30) <= (c.date.hour, c.date.minute) <= (16, 0)
    ]
    assert rth, "fixture has no RTH candles"
    return rth[-1]


def test_end_of_run_eod_kill_fills_at_rth_close_not_open() -> None:
    """The end-of-run kill must price the flatten at the last RTH bar's CLOSE.

    Regression pin for the copy-paste divergence between the two
    ``eod_kill_switch`` sites: the per-day rollover kill used the bar close
    while the end-of-run kill used the bar OPEN. Both now route through
    ``evaluator._synthesize_eod_flatten_fills`` and use the close, matching
    the documented "market-on-close at 15:55 ET" behaviour.

    Slippage is zeroed so the fill price is exactly the bar close; with the
    default 5 bps the open/close gap (0.10) and the slippage (~0.05) are too
    close to distinguish.
    """
    monday = datetime(2026, 1, 5)
    candles = _build_candles(day=monday, start_time=time(9, 30), end_time=time(19, 55))
    last_rth = _last_rth_candle(candles)
    assert last_rth.open != last_rth.close, "fixture must distinguish open from close"

    result = evaluate_symbol(
        symbol="TEST",
        candles=candles,
        interval="5m",
        entry_strategy=_market_long_strategy(),
        exit_strategy=_eod_only_exit(),
        starting_cash=1_000_000.0,
        cost_model=CostModel(slippage_bps=0.0),
    )
    sells = [f for f in result.fills if f.side.value == "sell"]
    assert len(sells) == 1, f"expected exactly 1 end-of-run SELL, got {len(sells)}"

    fill_price = float(sells[0].fill_price)
    assert fill_price == last_rth.close, (
        f"end-of-run EOD kill filled at {fill_price}; expected the last RTH "
        f"bar's close {last_rth.close} (got its open {last_rth.open}?)"
    )


def test_per_day_eod_kill_fills_at_rth_close_not_open() -> None:
    """The per-day rollover kill prices the flatten at the prior RTH close."""
    monday = datetime(2026, 1, 5)
    tuesday = datetime(2026, 1, 6)
    monday_candles = _build_candles(
        day=monday, start_time=time(9, 30), end_time=time(19, 55),
    )
    candles = monday_candles + _build_candles(
        day=tuesday, start_time=time(9, 30), end_time=time(11, 0),
    )
    monday_last_rth = _last_rth_candle(monday_candles)

    result = evaluate_symbol(
        symbol="TEST",
        candles=candles,
        interval="5m",
        entry_strategy=_market_long_strategy(),
        exit_strategy=_eod_only_exit(),
        starting_cash=1_000_000.0,
        cost_model=CostModel(slippage_bps=0.0),
    )
    sells = [f for f in result.fills if f.side.value == "sell"]
    assert sells, "expected at least one EOD-kill SELL fill"

    fill_price = float(sells[0].fill_price)
    assert fill_price == monday_last_rth.close, (
        f"per-day EOD kill filled at {fill_price}; expected Monday's last RTH "
        f"close {monday_last_rth.close}"
    )


# ---------------------------------------------------------------------------
# Test 7: 23/5 extensions — pause_2000 EOD kill, overnight trade_date roll,
#         and extended-hours require_market_open
# ---------------------------------------------------------------------------


def test_eod_kill_pause_2000_flattens_at_1955_not_1600() -> None:
    """eod_kill_cutoff='pause_2000' flattens on the last active 23/5 bar
    before the 20:00 ET pause (19:55 ET), NOT at the 16:00 ET RTH close."""
    monday = datetime(2026, 12, 7)
    tuesday = datetime(2026, 12, 8)
    monday_candles = _build_candles(
        day=monday, start_time=time(9, 30), end_time=time(19, 55),
    )
    candles = monday_candles + _build_candles(
        day=tuesday, start_time=time(9, 30), end_time=time(11, 0),
    )
    exit_strat = ExitStrategy(
        id="exit-eod-pause",
        name="EOD pause 20:00",
        legs=[],
        eod_kill_switch=True,
        eod_kill_cutoff="pause_2000",
    )
    result = evaluate_symbol(
        symbol="TEST",
        candles=candles,
        interval="5m",
        entry_strategy=_market_long_strategy(),
        exit_strategy=exit_strat,
        starting_cash=1_000_000.0,
        cost_model=CostModel(slippage_bps=0.0),
        include_extended_hours=True,
    )
    sells = [f for f in result.fills if f.side.value == "sell"]
    assert len(sells) >= 1
    assert _et_hhmm(float(sells[0].fill_ts)) == (19, 55)
    assert float(sells[0].fill_price) == monday_candles[-1].close


def test_overnight_2100_entry_holds_past_midnight_and_flattens_at_rth_close() -> None:
    """With include_extended_hours=True and require_market_open=True:
    * Sunday 21:05 ET is active 23/5 -> entry fires!
    * Midnight (Sun 23:55 -> Mon 00:00 ET) is the SAME trade_date -> NO bogus EOD roll!
    * Monday 21:00 ET rolls trade_date to Tuesday -> flattens at Monday 16:00 ET (rth_close).
    """
    sun = datetime(2026, 12, 6)
    mon = datetime(2026, 12, 7)
    candles = (
        _build_candles(day=sun, start_time=time(21, 0), end_time=time(23, 55), step_minutes=15)
        + _build_candles(day=mon, start_time=time(0, 0), end_time=time(19, 45), step_minutes=15)
        + _build_candles(day=mon, start_time=time(21, 0), end_time=time(21, 30), step_minutes=15)
    )
    entry = _market_long_strategy(
        require_market_open=True, arm_start="21:00", arm_end="23:59",
    )
    result = evaluate_symbol(
        symbol="TEST",
        candles=candles,
        interval="15m",
        entry_strategy=entry,
        exit_strategy=_eod_only_exit(),  # default rth_close
        starting_cash=1_000_000.0,
        cost_model=CostModel(slippage_bps=0.0),
        include_extended_hours=True,
    )
    buys = [f for f in result.fills if f.side.value == "buy"]
    sells = [f for f in result.fills if f.side.value == "sell"]
    # Entered Sun 21:15 (filled next tick after Sun 21:00 signal), closed Mon 16:00
    assert len(buys) >= 1
    assert datetime.fromtimestamp(float(buys[0].fill_ts), tz=_ET).date().day == 6
    assert len(sells) >= 1
    assert datetime.fromtimestamp(float(sells[0].fill_ts), tz=_ET).date().day == 7
    assert _et_hhmm(float(sells[0].fill_ts)) == (16, 0)


def test_require_market_open_blocks_daily_pause_and_weekend_with_extended_hours() -> None:
    """Even with include_extended_hours=True, 20:00–21:00 ET daily pause and
    Saturday bars are NOT active 23/5 hours and must stay blocked."""
    sat = datetime(2026, 12, 5)
    mon = datetime(2026, 12, 7)
    candles = (
        _build_candles(day=sat, start_time=time(10, 0), end_time=time(12, 0), step_minutes=15)
        + _build_candles(day=mon, start_time=time(20, 5), end_time=time(20, 55), step_minutes=5)
    )
    entry = _market_long_strategy(
        require_market_open=True, arm_start="", arm_end="",
    )
    result = evaluate_symbol(
        symbol="TEST",
        candles=candles,
        interval="5m",
        entry_strategy=entry,
        exit_strategy=_eod_only_exit(),
        starting_cash=1_000_000.0,
        cost_model=CostModel(),
        include_extended_hours=True,
    )
    assert result.fills == []


def test_eod_kill_rth_close_never_time_travels_before_overnight_entry() -> None:
    """Overnight entry with NO subsequent RTH bar before end-of-run or day roll
    must NEVER walk backward onto a prior day's RTH bar (exit_ts < entry_ts)."""
    # Case 1: End-of-run — Mon RTH (09:30..16:00) followed by Mon 21:00..23:00
    # (Tuesday trade_date, no Tuesday RTH bars yet).
    mon = datetime(2026, 12, 7)
    candles_eor = (
        _build_candles(day=mon, start_time=time(9, 30), end_time=time(16, 0), step_minutes=15)
        + _build_candles(day=mon, start_time=time(21, 0), end_time=time(23, 0), step_minutes=15)
    )
    entry = _market_long_strategy(
        require_market_open=True, arm_start="21:00", arm_end="23:59",
    )
    res_eor = evaluate_symbol(
        symbol="TEST",
        candles=candles_eor,
        interval="15m",
        entry_strategy=entry,
        exit_strategy=_eod_only_exit(),
        starting_cash=100_000.0,
        cost_model=CostModel(slippage_bps=0.0),
        include_extended_hours=True,
    )
    assert any(f.side.value == "buy" for f in res_eor.fills)
    for pt in res_eor.post_trades:
        assert pt.exit_ts >= pt.entry_ts, (
            f"end-of-run EOD kill time-traveled: exit {pt.exit_ts} < entry {pt.entry_ts}"
        )
    assert [f for f in res_eor.fills if f.side.value == "sell"] == []

    # Case 2: Per-day rollover — Fri RTH + Sun 21:00..21:30 (Mon trade_date,
    # zero Mon RTH bars) + Tue RTH. Rollover into Tue must NOT flatten on Fri!
    fri = datetime(2026, 12, 4)
    sun = datetime(2026, 12, 6)
    tue = datetime(2026, 12, 8)
    candles_roll = (
        _build_candles(day=fri, start_time=time(9, 30), end_time=time(16, 0), step_minutes=15)
        + _build_candles(day=sun, start_time=time(21, 0), end_time=time(21, 30), step_minutes=15)
        + _build_candles(day=tue, start_time=time(9, 30), end_time=time(10, 0), step_minutes=15)
    )
    res_roll = evaluate_symbol(
        symbol="TEST",
        candles=candles_roll,
        interval="15m",
        entry_strategy=entry,
        exit_strategy=_eod_only_exit(),
        starting_cash=100_000.0,
        cost_model=CostModel(slippage_bps=0.0),
        include_extended_hours=True,
    )
    for pt in res_roll.post_trades:
        assert pt.exit_ts >= pt.entry_ts, (
            f"per-day EOD kill time-traveled: exit {pt.exit_ts} < entry {pt.entry_ts}"
        )
