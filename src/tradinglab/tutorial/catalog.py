"""Declarative lesson and feature-reference catalog for Tutorial Mode."""

from __future__ import annotations

from dataclasses import dataclass

TRACK_BEGINNER = "beginner"
TRACK_EXPERIENCED = "experienced"
TRACKS = (TRACK_BEGINNER, TRACK_EXPERIENCED)


@dataclass(frozen=True)
class Step:
    id: str
    title_key: str
    body_key: str
    target: str
    validator: str
    setup: str = ""
    expected_key: str = ""


@dataclass(frozen=True)
class Lesson:
    id: str
    version: int
    title_key: str
    summary_key: str
    feature_families: tuple[str, ...]
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class ReferenceEntry:
    id: str
    category_key: str
    title_key: str
    body_key: str
    menu_path: str = ""
    lesson_id: str = ""
    keywords: tuple[str, ...] = ()


_ENGLISH: dict[str, str] = {
    "track.beginner": "Beginner",
    "track.experienced": "Experienced Trader",
    "hub.title": "TradingLab Tutorial",
    "hub.lessons": "Lessons",
    "hub.reference": "Feature Reference",
    "hub.track": "Learning track",
    "hub.resume": "Resume",
    "hub.start": "Start",
    "hub.restart": "Restart",
    "hub.reset": "Reset",
    "hub.reset_all": "Reset all progress",
    "hub.skip_lesson": "Skip lesson",
    "hub.search": "Search features",
    "status.not_started": "Not started",
    "status.in_progress": "In progress",
    "status.completed": "Completed",
    "status.skipped": "Skipped",
    "callout.waiting": "Complete the highlighted action to continue.",
    "callout.complete": "Nice work. This step is complete.",
    "callout.continue": "Continue",
    "callout.skip": "Skip step",
    "callout.exit": "Exit lesson",
    "lesson.chart.title": "Navigate a chart",
    "lesson.chart.summary": "Load a tutorial symbol, choose a timeframe, and show extended hours.",
    "step.chart.symbol.title": "Load the tutorial symbol",
    "step.chart.symbol.body": (
        "Click inside the large candle chart (not the display-only Ticker label), type TUT-EMA, "
        "and press Enter. When online, it is locally derived from normalized AMD/NVDA bars "
        "fetched through yfinance; source bars are not bundled. Offline, it uses repeatable "
        "fallback bars."
    ),
    "step.chart.symbol.body.experienced": (
        "Load TUT-EMA: local AMD/NVDA via yfinance, no bundled source bars, with offline fallback."
    ),
    "step.chart.symbol.expected": "Ticker is TUT-EMA.",
    "step.chart.interval.title": "Choose the 5-minute chart",
    "step.chart.interval.body": (
        "Open the Interval list and choose 5m. Each candle now summarizes five minutes of "
        "open, high, low, close, and volume."
    ),
    "step.chart.interval.body.experienced": "Choose 5m from the Interval list.",
    "step.chart.interval.expected": "Interval is 5m.",
    "step.chart.extended.title": "Show extended-hours bars",
    "step.chart.extended.body": (
        "Turn on Extended Hours. TradingLab distinguishes regular-session candles from the "
        "thinner trading outside 09:30-16:00 ET."
    ),
    "step.chart.extended.body.experienced": "Turn on Extended Hours.",
    "step.chart.extended.expected": "Extended Hours is enabled.",
    "lesson.candles.title": "Read candles and sessions",
    "lesson.candles.summary": "Inspect a candle and compare regular versus extended sessions.",
    "step.candles.inspect.title": "Inspect a candle",
    "step.candles.inspect.body": (
        "Move the pointer over a candle and click it. The chart readout shows that candle's "
        "open, high, low, close, volume, and time."
    ),
    "step.candles.inspect.body.experienced": "Click a candle and inspect its OHLCV readout.",
    "step.candles.inspect.expected": "A chart candle was clicked.",
    "step.candles.rth.title": "Return to regular-session bars",
    "step.candles.rth.body": (
        "Turn Extended Hours off. This matters because pre-market and post-market prices can "
        "change moving-average calculations."
    ),
    "step.candles.rth.body.experienced": "Turn Extended Hours off to use regular-session bars.",
    "step.candles.rth.expected": "Extended Hours is disabled.",
    "lesson.credentials.title": "Understand data sources and credentials",
    "lesson.credentials.summary": "Practice provider setup safely in a simulation that saves no secrets.",
    "step.credentials.provider.title": "Choose a simulated provider",
    "step.credentials.provider.body": (
        "Choose Alpaca (simulated). In normal use, a provider supplies chart history and may "
        "require credentials."
    ),
    "step.credentials.provider.body.experienced": (
        "Choose Alpaca (simulated) to see how a provider becomes an app data source."
    ),
    "step.credentials.provider.expected": "A simulated provider is selected.",
    "step.credentials.key.title": "Enter the safe placeholder",
    "step.credentials.key.body": (
        "Enter DEMO-KEY. This literal placeholder is accepted only by the simulation and "
        "is never stored or transmitted."
    ),
    "step.credentials.key.body.experienced": "Enter DEMO-KEY; the simulation sends and saves nothing.",
    "step.credentials.key.expected": "The placeholder DEMO-KEY is entered.",
    "step.credentials.test.title": "Test the simulated connection",
    "step.credentials.test.body": (
        "Select Test connection. In normal use, testing checks whether the typed provider "
        "settings can access market data before you save them."
    ),
    "step.credentials.test.body.experienced": (
        "Test the simulated provider settings before saving, mirroring the real verification flow."
    ),
    "step.credentials.test.expected": "The simulated connection test succeeds.",
    "step.credentials.save.title": "Finish the simulation",
    "step.credentials.save.body": "Select Save simulation to finish this safe practice flow.",
    "step.credentials.save.body.experienced": "Select Save simulation.",
    "step.credentials.save.expected": "The simulation is saved and closed.",
    "lesson.indicators.title": "Add moving averages",
    "lesson.indicators.summary": "Add EMA(3) and EMA(8) to prepare the intraday strategy.",
    "step.indicators.add3.title": "Add the first indicator row",
    "step.indicators.add3.body": "Select Add Indicator to create a configurable indicator row.",
    "step.indicators.add3.body.experienced": "Add an indicator row for the fast EMA.",
    "step.indicators.add3.expected": "One indicator row exists.",
    "step.indicators.kind3.title": "Choose Moving Average and EMA",
    "step.indicators.kind3.body": (
        "Choose Moving Average in the indicator list, then set Type to EMA. "
        "EMA weights recent prices more heavily."
    ),
    "step.indicators.kind3.body.experienced": (
        "Choose Moving Average and set Type to EMA for the fast crossover leg."
    ),
    "step.indicators.kind3.expected": "The first indicator is an EMA.",
    "step.indicators.length3.title": "Set the fast length",
    "step.indicators.length3.body": (
        "Set Length to 3 and keep Primary selected. This fast average responds quickly."
    ),
    "step.indicators.length3.body.experienced": "Set the fast EMA length to 3.",
    "step.indicators.length3.expected": "The first EMA length is 3.",
    "step.indicators.apply3.title": "Save EMA(3)",
    "step.indicators.apply3.body": "Select Save and Close to render EMA(3) on the tutorial chart.",
    "step.indicators.apply3.body.experienced": "Save and close the EMA(3) chart change.",
    "step.indicators.apply3.expected": "EMA(3) was saved.",
    "step.indicators.add8.title": "Add the second indicator row",
    "step.indicators.add8.body": "Select Add Indicator again to create the slow-average row.",
    "step.indicators.add8.body.experienced": "Add a second row for the slow EMA.",
    "step.indicators.add8.expected": "Two indicator rows exist.",
    "step.indicators.kind8.title": "Choose Moving Average and EMA",
    "step.indicators.kind8.body": "Choose Moving Average in the second row, then set Type to EMA.",
    "step.indicators.kind8.body.experienced": (
        "Choose Moving Average and set Type to EMA for the slow crossover leg."
    ),
    "step.indicators.kind8.expected": "The second indicator is an EMA.",
    "step.indicators.length8.title": "Set the slow length",
    "step.indicators.length8.body": (
        "Set Length to 8 and keep Primary selected. Compare its slower response with EMA(3)."
    ),
    "step.indicators.length8.body.experienced": "Set the slow EMA length to 8.",
    "step.indicators.length8.expected": "The second EMA length is 8.",
    "step.indicators.apply8.title": "Save EMA(8)",
    "step.indicators.apply8.body": "Select Save and Close to render both crossover averages.",
    "step.indicators.apply8.body.experienced": "Save and close the two-EMA chart setup.",
    "step.indicators.apply8.expected": "EMA(8) was saved.",
    "lesson.drawings.title": "Mark a chart level",
    "lesson.drawings.summary": "Place a horizontal line on the isolated tutorial chart.",
    "step.drawings.line.title": "Place a horizontal line",
    "step.drawings.line.body": (
        "Move the pointer to a price and press Ctrl+H on Windows or Control+H on macOS. "
        "You can also right-click the chart and choose Add Horizontal Line Here."
    ),
    "step.drawings.line.body.experienced": (
        "Mark a price with Ctrl+H (Windows), Control+H (macOS), or the chart's "
        "right-click Add Horizontal Line Here command."
    ),
    "step.drawings.line.expected": "A new horizontal line exists for TUT-EMA.",
    "lesson.watchlists.title": "Build a watchlist",
    "lesson.watchlists.summary": "Create a Tutorial watchlist and add both strategy symbols.",
    "step.watchlists.create.title": "Create the Tutorial watchlist",
    "step.watchlists.create.body": (
        "Select New, name the watchlist Tutorial, and confirm. Watchlists organize symbols "
        "you want to revisit."
    ),
    "step.watchlists.create.body.experienced": (
        "Create a watchlist named Tutorial so both examples stay one click away."
    ),
    "step.watchlists.create.expected": "The Tutorial watchlist exists.",
    "step.watchlists.ema.title": "Add the intraday symbol",
    "step.watchlists.ema.body": (
        "Select Add, enter TUT-EMA, and confirm. This symbol holds the 5-minute EMA example."
    ),
    "step.watchlists.ema.body.experienced": "Add TUT-EMA for the 5-minute EMA workflow.",
    "step.watchlists.ema.expected": "Tutorial contains TUT-EMA.",
    "step.watchlists.sma.title": "Add the swing symbol",
    "step.watchlists.sma.body": (
        "Select Add again, enter TUT-SMA, and confirm. This symbol holds the daily SMA example."
    ),
    "step.watchlists.sma.body.experienced": "Add TUT-SMA for the daily SMA workflow.",
    "step.watchlists.sma.expected": "Tutorial contains TUT-EMA and TUT-SMA.",
    "step.watchlists.save.title": "Save the watchlist",
    "step.watchlists.save.body": "Select Save and Close to keep the Tutorial watchlist in this isolated workspace.",
    "step.watchlists.save.body.experienced": "Save and close the isolated Tutorial watchlist.",
    "step.watchlists.save.expected": "The watchlist is saved and the manager is closed.",
    "lesson.scanner.title": "Load a scanner",
    "lesson.scanner.summary": "Open the Scanner and load an EMA trend template.",
    "step.scanner.tab.title": "Orient to the Scanner tab",
    "step.scanner.tab.body": (
        "The Scanner tab is open in the right-side notebook. A scanner narrows a larger "
        "symbol set to charts matching the conditions you care about. Select Continue when "
        "you can identify the tab."
    ),
    "step.scanner.tab.body.experienced": (
        "Scanner is open; it turns condition trees into a ranked candidate list."
    ),
    "step.scanner.tab.expected": "The Scanner tab is selected.",
    "step.scanner.select.title": "Choose the EMA trend template",
    "step.scanner.select.body": (
        "In the template picker, select Uptrend: close & EMA(9) > EMA(21) (5m). "
        "It looks for candidates whose price and faster EMA are above the slower EMA."
    ),
    "step.scanner.select.body.experienced": (
        "Select the 5-minute EMA trend template; it ranks candidates already aligned "
        "with the faster-over-slower trend condition."
    ),
    "step.scanner.select.expected": "The EMA trend template is selected.",
    "step.scanner.load.title": "Load the selected scan",
    "step.scanner.load.body": "Select Load to open the saved EMA trend scan.",
    "step.scanner.load.body.experienced": "Load the selected EMA trend scan.",
    "step.scanner.load.expected": "The EMA trend scan is open.",
    "lesson.rules.title": "Prepare entry and exit rules",
    "lesson.rules.summary": "Arm the one-share 3/8 EMA entry and inspect its opposite-cross exit.",
    "step.rules.select.title": "Select the 3/8 EMA entry",
    "step.rules.select.body": (
        "In Entries, confirm the selected Tutorial - 3/8 EMA cross (long) row. In this isolated paper workflow, "
        "a long entry buys one simulated share when the faster EMA(3) crosses above EMA(8)."
    ),
    "step.rules.select.body.experienced": (
        "Confirm the selected Tutorial - 3/8 EMA cross (long) entry; its fast-over-slow "
        "signal is responsive but intentionally noisy on 5-minute bars."
    ),
    "step.rules.select.expected": "The tutorial entry strategy is selected.",
    "step.rules.arm.title": "Arm the selected entry",
    "step.rules.arm.body": (
        "Select Arm. Arming starts monitoring the isolated paper strategy; it cannot place a real order."
    ),
    "step.rules.arm.body.experienced": (
        "Arm the selected strategy to start isolated paper monitoring."
    ),
    "step.rules.arm.expected": "The tutorial entry strategy is armed.",
    "step.rules.exit.title": "Open the exit-strategy editor",
    "step.rules.exit.body": (
        "Open Edit Exit Strategies and select Tutorial - 3/8 EMA opposite cross. It closes the "
        "entire simulated long position when EMA(3) crosses back below EMA(8)."
    ),
    "step.rules.exit.body.experienced": (
        "Inspect Tutorial - 3/8 EMA opposite cross; it flattens the simulated long "
        "when momentum reverses."
    ),
    "step.rules.exit.expected": "The exit-strategy editor is open.",
    "lesson.position.title": "Manage a one-share paper position",
    "lesson.position.summary": "Attach the tutorial exit rule to an isolated paper position.",
    "step.position.select.title": "Choose the exit strategy",
    "step.position.select.body": (
        "The tutorial created a one-share TUT-EMA paper position. In its Open positions row, "
        "choose Tutorial - 3/8 EMA opposite cross."
    ),
    "step.position.select.body.experienced": "Choose Tutorial - 3/8 EMA opposite cross for TUT-EMA.",
    "step.position.select.expected": "The tutorial exit strategy is selected.",
    "step.position.attach.title": "Attach the exit strategy",
    "step.position.attach.body": "Select Attach. The position is now monitored by the opposite-cross rule.",
    "step.position.attach.body.experienced": (
        "Attach the opposite-cross exit so the isolated paper position is monitored automatically."
    ),
    "step.position.attach.expected": "The exit strategy is attached to the position.",
    "lesson.sandbox.title": "Replay bars in the Sandbox",
    "lesson.sandbox.summary": "Start an isolated 5-minute replay, advance a bar, and end the session.",
    "step.sandbox.date.title": "Choose a replay date",
    "step.sandbox.date.body": (
        "Tutorial data and 5m are already selected. Choose Random eligible date. Replay "
        "will hide future bars so you can practice one decision at a time."
    ),
    "step.sandbox.date.body.experienced": (
        "Choose a random eligible date for a 5-minute blind-forward replay."
    ),
    "step.sandbox.date.expected": "An eligible replay date is selected.",
    "step.sandbox.start.title": "Start the 5-minute replay",
    "step.sandbox.start.body": "Select Start to open the isolated replay panel.",
    "step.sandbox.start.body.experienced": (
        "Start the replay; hidden future bars preserve decision realism."
    ),
    "step.sandbox.start.expected": "A Sandbox session is active.",
    "step.sandbox.advance.title": "Advance one bar",
    "step.sandbox.advance.body": (
        "Select Next bar (→), or press Right Arrow once. Replay reveals one closed bar at a time."
    ),
    "step.sandbox.advance.body.experienced": (
        "Advance one closed bar with Next bar (→) and observe how the setup evolves without look-ahead."
    ),
    "step.sandbox.advance.expected": "The replay clock advanced.",
    "step.sandbox.end.title": "End the replay",
    "step.sandbox.end.body": "Select End session in the replay panel to finish the isolated replay.",
    "step.sandbox.end.body.experienced": "End the replay from the panel when the practice sequence is complete.",
    "step.sandbox.end.expected": "The Sandbox session is no longer active.",
    "lesson.ema_test.title": "Test the 3/8 EMA intraday strategy",
    "lesson.ema_test.summary": "Run the long-only, one-share strategy on 5-minute tutorial data.",
    "step.ema_test.entry.title": "Choose the intraday entry",
    "step.ema_test.entry.body": (
        "Choose Tutorial - 3/8 EMA cross (long) for Entry. EMA means exponential moving "
        "average; EMA(3) reacts faster than EMA(8). Long means the test buys first and "
        "later exits. Intraday means the bars are within one trading day."
    ),
    "step.ema_test.entry.body.experienced": (
        "Select Tutorial - 3/8 EMA cross (long); the short lookbacks react quickly "
        "to 5-minute momentum."
    ),
    "step.ema_test.entry.expected": "The 3/8 EMA long entry is selected.",
    "step.ema_test.exit.title": "Choose the intraday exit",
    "step.ema_test.exit.body": (
        "Choose Tutorial - 3/8 EMA opposite cross for Exit. The bearish cross closes the "
        "whole one-share position rather than opening a short."
    ),
    "step.ema_test.exit.body.experienced": (
        "Select Tutorial - 3/8 EMA opposite cross to flatten, not reverse, the long."
    ),
    "step.ema_test.exit.expected": "The 3/8 EMA opposite-cross exit is selected.",
    "step.ema_test.symbol.title": "Choose the intraday symbol",
    "step.ema_test.symbol.body": "Use Symbols list and enter TUT-EMA.",
    "step.ema_test.symbol.body.experienced": "Set the test universe to TUT-EMA.",
    "step.ema_test.symbol.expected": "TUT-EMA is the configured symbol.",
    "step.ema_test.interval.title": "Choose the intraday interval",
    "step.ema_test.interval.body": (
        "Choose 5m. A shorter interval gives more signals, but also more noise than a daily swing test."
    ),
    "step.ema_test.interval.body.experienced": "Choose 5m to test the responsive, higher-noise intraday signal.",
    "step.ema_test.interval.expected": "The interval is 5m.",
    "step.ema_test.run.title": "Run the intraday test",
    "step.ema_test.run.body": "Select Run and wait for the status to report completion.",
    "step.ema_test.run.body.experienced": "Run the 5-minute test and wait for the completed trade sample.",
    "step.ema_test.run.expected": "The intraday Strategy Tester run completes with trades.",
    "step.ema_test.results.title": "Interpret the intraday result",
    "step.ema_test.results.body": (
        "Read the headline, then select I reviewed these results. P&L is profit or loss. Max drawdown "
        "is the largest peak-to-trough decline. Profit factor is gross gains divided by gross "
        "losses; \u221e means there were no losing trades. Sharpe and Sortino compare return with "
        "variability, and confidence intervals show uncertainty. These synthetic results are "
        "UI practice, not a prediction."
    ),
    "step.ema_test.results.body.experienced": (
        "Inspect trade count, win rate, P&L, and drawdown, then select I reviewed these results. "
        "Treat the synthetic sample as UI practice, never predictive evidence."
    ),
    "step.ema_test.results.expected": "The result summary was inspected.",
    "lesson.sma_test.title": "Test the 20/50 SMA swing strategy",
    "lesson.sma_test.summary": "Run the long-only, one-share strategy on daily tutorial data.",
    "step.sma_test.entry.title": "Choose the swing entry",
    "step.sma_test.entry.body": (
        "Choose Tutorial - 20/50 SMA cross (long) for Entry. SMA means simple moving average. "
        "The 20-day average crossing above the 50-day average is slower than 3/8 EMA and is "
        "suited to a swing horizon of days or weeks."
    ),
    "step.sma_test.entry.body.experienced": (
        "Select Tutorial - 20/50 SMA cross (long); its slower daily cross targets "
        "swing trends, not intraday noise."
    ),
    "step.sma_test.entry.expected": "The 20/50 SMA long entry is selected.",
    "step.sma_test.exit.title": "Choose the swing exit",
    "step.sma_test.exit.body": (
        "Choose Tutorial - 20/50 SMA opposite cross for Exit. The strategy remains long until "
        "SMA(20) crosses back below SMA(50)."
    ),
    "step.sma_test.exit.body.experienced": (
        "Select Tutorial - 20/50 SMA opposite cross as the full-position exit."
    ),
    "step.sma_test.exit.expected": "The 20/50 SMA opposite-cross exit is selected.",
    "step.sma_test.symbol.title": "Choose the swing symbol",
    "step.sma_test.symbol.body": "Use Symbols list and enter TUT-SMA.",
    "step.sma_test.symbol.body.experienced": "Set the test universe to TUT-SMA.",
    "step.sma_test.symbol.expected": "TUT-SMA is the configured symbol.",
    "step.sma_test.interval.title": "Choose the swing interval",
    "step.sma_test.interval.body": "Choose 1d so each candle represents one trading day.",
    "step.sma_test.interval.body.experienced": "Choose 1d to match the slower swing horizon.",
    "step.sma_test.interval.expected": "The interval is 1d.",
    "step.sma_test.run.title": "Run the swing test",
    "step.sma_test.run.body": "Select Run and wait for the status to report completion.",
    "step.sma_test.run.body.experienced": "Run the daily test and wait for the completed swing sample.",
    "step.sma_test.run.expected": "The swing Strategy Tester run completes with trades.",
    "step.sma_test.results.title": "Interpret the swing result",
    "step.sma_test.results.body": (
        "Read the headline, then select I reviewed these results. P&L is profit or loss; "
        "Max drawdown is the "
        "largest peak-to-trough decline; profit factor compares gross gains with gross losses; "
        "Sharpe and Sortino are risk-adjusted return measures. Confidence intervals show "
        "uncertainty. A three-trade sample is far too small for a conclusion, and synthetic "
        "results are not predictive."
    ),
    "step.sma_test.results.body.experienced": (
        "Inspect the slower sample's trade count, win rate, P&L, and drawdown, then select "
        "I reviewed these results; synthetic performance demonstrates reporting only."
    ),
    "step.sma_test.results.expected": "The result summary was inspected.",
    "lesson.journal.title": "Review results and write a reflection",
    "lesson.journal.summary": "Load a completed run, inspect its evidence, and save one isolated note.",
    "step.journal.select.title": "Select a completed run",
    "step.journal.select.body": (
        "In Recent runs, select a completed tutorial run. A journal is most useful when you "
        "review the setup, result, and repeated mistakes rather than only profit."
    ),
    "step.journal.select.body.experienced": (
        "Select a completed tutorial run; review process and repeatability, not only P&L."
    ),
    "step.journal.select.expected": "A completed tutorial run is selected.",
    "step.journal.load.title": "Load the run report",
    "step.journal.load.body": "Select Load, then review the headline and per-symbol results.",
    "step.journal.load.body.experienced": "Load the selected report and confirm the intended run is visible.",
    "step.journal.load.expected": "The selected report is loaded.",
    "step.journal.reflect.title": "Write one reflection",
    "step.journal.reflect.body": (
        "Write one sentence about the setup, result, and what you would repeat or change. "
        "A useful journal turns outcomes into a specific next action."
    ),
    "step.journal.reflect.body.experienced": (
        "Write one process-focused observation and one repeat/change decision."
    ),
    "step.journal.reflect.expected": "A non-empty reflection is written.",
    "step.journal.save.title": "Save the isolated reflection",
    "step.journal.save.body": (
        "Select Save reflection. The note exists only in Tutorial Mode and is deleted with "
        "the isolated workspace."
    ),
    "step.journal.save.body.experienced": "Save the isolated process note.",
    "step.journal.save.expected": "The reflection is saved.",
    "lesson.config.title": "Change isolated settings",
    "lesson.config.summary": "Change display settings without affecting normal TradingLab data.",
    "step.config.theme.title": "Change the theme",
    "step.config.theme.body": "Toggle Dark mode in Settings. Tutorial Mode stores this only in its isolated workspace.",
    "step.config.theme.body.experienced": (
        "Toggle Dark mode to confirm display settings apply live inside the isolated workspace."
    ),
    "step.config.theme.expected": "Dark mode differs from the lesson's starting state.",
    "step.config.save.title": "Save and close Settings",
    "step.config.save.body": "Select Save and Close to apply the isolated setting.",
    "step.config.save.body.experienced": (
        "Save and close; the setting persists only for this Tutorial Mode workspace."
    ),
    "step.config.save.expected": "Settings is closed and the theme change is active.",
    "ref.category.chart": "Charting",
    "ref.category.trade": "Trading workflow",
    "ref.category.research": "Research",
    "ref.category.data": "Data and application",
}


def text(key: str, track: str = TRACK_BEGINNER) -> str:
    """Return English text, using a condensed experienced-track override."""
    if track == TRACK_EXPERIENCED:
        override = _ENGLISH.get(f"{key}.experienced")
        if override is not None:
            return override
    return _ENGLISH.get(key, key)


def _step(
    step_id: str,
    target: str,
    validator: str,
    *,
    setup: str = "",
) -> Step:
    prefix = f"step.{step_id}"
    return Step(
        id=step_id,
        title_key=f"{prefix}.title",
        body_key=f"{prefix}.body",
        target=target,
        validator=validator,
        setup=setup,
        expected_key=f"{prefix}.expected",
    )


LESSONS: tuple[Lesson, ...] = (
    Lesson(
        "chart-basics", 3, "lesson.chart.title", "lesson.chart.summary",
        ("navigation-chart-basics",),
        (
            _step("chart.symbol", "chart.canvas", "ticker:tut-ema", setup="chart:start"),
            _step(
                "chart.interval", "toolbar.interval", "interval:5m",
                setup="chart:ensure-symbol",
            ),
            _step(
                "chart.extended", "toolbar.extended", "extended:on",
                setup="chart:ensure-5m",
            ),
        ),
    ),
    Lesson(
        "candles-sessions", 2, "lesson.candles.title", "lesson.candles.summary",
        ("navigation-chart-basics",),
        (
            _step("candles.inspect", "chart.canvas", "event:chart-click", setup="candles:start"),
            _step(
                "candles.rth", "toolbar.extended", "extended:off",
                setup="candles:start",
            ),
        ),
    ),
    Lesson(
        "data-credentials", 3, "lesson.credentials.title", "lesson.credentials.summary",
        ("data-credentials",),
        (
            _step(
                "credentials.provider", "credentials.provider",
                "credentials:provider", setup="credentials:open",
            ),
            _step(
                "credentials.key", "credentials.key", "credentials:key",
                setup="credentials:ensure",
            ),
            _step(
                "credentials.test", "credentials.test", "credentials:tested",
                setup="credentials:ensure-key",
            ),
            _step(
                "credentials.save", "credentials.save", "credentials:saved",
                setup="credentials:ensure-tested",
            ),
        ),
    ),
    Lesson(
        "moving-averages", 5, "lesson.indicators.title", "lesson.indicators.summary",
        ("indicators",),
        (
            _step(
                "indicators.add3", "indicator.add", "indicator:count:1",
                setup="indicators:open",
            ),
            _step(
                "indicators.kind3", "indicator.kind:first", "indicator:kind:first:ema",
                setup="indicators:ensure-one",
            ),
            _step(
                "indicators.length3", "indicator.length:first", "indicator:length:first:3",
                setup="indicators:ensure-first-kind",
            ),
            _step(
                "indicators.apply3", "indicator.save", "event:indicator-save",
                setup="indicators:ensure-first-length",
            ),
            _step(
                "indicators.add8", "indicator.add", "indicator:count:2",
                setup="indicators:ensure-ema3",
            ),
            _step(
                "indicators.kind8", "indicator.kind:last", "indicator:kind:last:ema",
                setup="indicators:ensure-two",
            ),
            _step(
                "indicators.length8", "indicator.length:last", "indicator:length:last:8",
                setup="indicators:ensure-last-kind",
            ),
            _step(
                "indicators.apply8", "indicator.save", "event:indicator-save",
                setup="indicators:ensure-last-length",
            ),
        ),
    ),
    Lesson(
        "drawings", 2, "lesson.drawings.title", "lesson.drawings.summary",
        ("drawings",),
        (
            _step("drawings.line", "chart.canvas", "drawing:new", setup="drawings:start"),
        ),
    ),
    Lesson(
        "watchlists", 2, "lesson.watchlists.title", "lesson.watchlists.summary",
        ("watchlists",),
        (
            _step(
                "watchlists.create", "watchlist.new", "watchlist:exists",
                setup="watchlist:open",
            ),
            _step(
                "watchlists.ema", "watchlist.add", "watchlist:ema",
                setup="watchlist:ensure",
            ),
            _step(
                "watchlists.sma", "watchlist.add", "watchlist:symbols",
                setup="watchlist:ensure-ema",
            ),
            _step(
                "watchlists.save", "watchlist.save", "watchlist:closed",
                setup="watchlist:ensure-symbols",
            ),
        ),
    ),
    Lesson(
        "scanner", 4, "lesson.scanner.title", "lesson.scanner.summary",
        ("scanner",),
        (
            _step("scanner.tab", "scanner.tab", "tab:scanner", setup="scanner:select"),
            _step(
                "scanner.select", "scanner.template-list", "scanner:template-selected",
                setup="scanner:open-picker",
            ),
            _step(
                "scanner.load", "scanner.template-load", "scanner:ema-trend",
                setup="scanner:ensure-picker-selection",
            ),
        ),
    ),
    Lesson(
        "entry-exit-rules", 5, "lesson.rules.title", "lesson.rules.summary",
        ("entries-exits",),
        (
            _step(
                "rules.select", "entries.tree", "entry:selected",
                setup="entries:ensure-selected",
            ),
            _step(
                "rules.arm", "entries.arm", "entry:armed",
                setup="entries:ensure-selected",
            ),
            _step(
                "rules.exit", "exits.edit", "exit-editor:open",
                setup="entries:ensure-armed-and-exits",
            ),
        ),
    ),
    Lesson(
        "paper-position", 5, "lesson.position.title", "lesson.position.summary",
        ("paper-positions", "entries-exits"),
        (
            _step(
                "position.select", "position.exit-combo", "position:exit-selected",
                setup="position:start",
            ),
            _step(
                "position.attach", "position.attach", "position:exit-attached",
                setup="position:ensure-selected",
            ),
        ),
    ),
    Lesson(
        "sandbox-replay", 4, "lesson.sandbox.title", "lesson.sandbox.summary",
        ("sandbox-replay",),
        (
            _step(
                "sandbox.date", "sandbox.random-date", "sandbox:date",
                setup="sandbox:start",
            ),
            _step(
                "sandbox.start", "sandbox.start", "sandbox:active",
                setup="sandbox:ensure-date",
            ),
            _step(
                "sandbox.advance", "sandbox.next", "sandbox:advanced",
                setup="sandbox:ensure-active",
            ),
            _step(
                "sandbox.end", "sandbox.end", "sandbox:inactive",
                setup="sandbox:ensure-active",
            ),
        ),
    ),
    Lesson(
        "strategy-test-ema", 6, "lesson.ema_test.title", "lesson.ema_test.summary",
        ("strategy-tester",),
        (
            _step(
                "ema_test.entry", "strategy.entry", "strategy:ema-entry",
                setup="strategy:open",
            ),
            _step(
            "ema_test.exit", "strategy.exit", "strategy:ema-exit",
            setup="strategy:ensure-ema-entry",
            ),
            _step(
            "ema_test.symbol", "strategy.symbols", "strategy:ema-symbol",
            setup="strategy:ensure-ema-rules",
            ),
            _step(
            "ema_test.interval", "strategy.interval", "strategy:interval:5m",
            setup="strategy:ensure-ema-symbol",
            ),
            _step(
            "ema_test.run", "strategy.run", "strategy:ema-complete",
            setup="strategy:ensure-ema-config",
            ),
            _step(
            "ema_test.results", "strategy.review-button", "strategy:reviewed",
            setup="strategy:ensure-ema-result",
            ),
        ),
    ),
    Lesson(
        "strategy-test-sma", 6, "lesson.sma_test.title", "lesson.sma_test.summary",
        ("strategy-tester",),
        (
            _step(
                "sma_test.entry", "strategy.entry", "strategy:sma-entry",
                setup="strategy:open",
            ),
            _step(
                "sma_test.exit", "strategy.exit", "strategy:sma-exit",
                setup="strategy:ensure-sma-entry",
            ),
            _step(
                "sma_test.symbol", "strategy.symbols", "strategy:sma-symbol",
                setup="strategy:ensure-sma-rules",
            ),
            _step(
                "sma_test.interval", "strategy.interval", "strategy:interval:1d",
                setup="strategy:ensure-sma-symbol",
            ),
            _step(
                "sma_test.run", "strategy.run", "strategy:sma-complete",
                setup="strategy:ensure-sma-config",
            ),
            _step(
                "sma_test.results", "strategy.review-button", "strategy:reviewed",
                setup="strategy:ensure-sma-result",
            ),
        ),
    ),
    Lesson(
        "journal-review", 4, "lesson.journal.title", "lesson.journal.summary",
        ("journal-review",),
        (
            _step(
                "journal.select", "strategy.recent", "journal:selected",
                setup="strategy:ensure-review-run",
            ),
            _step(
                "journal.load", "strategy.load", "event:journal-load",
                setup="strategy:ensure-review-selection",
            ),
            _step(
                "journal.reflect", "reflection.text", "reflection:text",
                setup="reflection:open",
            ),
            _step(
                "journal.save", "reflection.save", "reflection:saved",
                setup="reflection:ensure",
            ),
        ),
    ),
    Lesson(
        "configuration", 2, "lesson.config.title", "lesson.config.summary",
        ("configuration",),
        (
            _step("config.theme", "settings.dark", "settings:theme-changed", setup="settings:open"),
            _step(
                "config.save", "settings.save", "settings:closed",
                setup="settings:ensure-changed",
            ),
        ),
    ),
)


REFERENCE_ENTRIES: tuple[ReferenceEntry, ...] = (
    ReferenceEntry(
        "chart-navigation", "ref.category.chart", "Chart navigation",
        "Load symbols by typing on the chart, switch intervals, pan, zoom, reset the view, "
        "and drill down by double-clicking a candle.",
        lesson_id="chart-basics", keywords=("ticker", "interval", "zoom", "drilldown"),
    ),
    ReferenceEntry(
        "candles-sessions", "ref.category.chart", "Candles and market sessions",
        "Read OHLCV candles, distinguish regular and extended sessions, and control extended-hours visibility.",
        lesson_id="candles-sessions", keywords=("ohlcv", "extended", "premarket", "postmarket"),
    ),
    ReferenceEntry(
        "compare-ratios", "ref.category.chart", "Compare and ratio charts",
        "Overlay a comparison symbol or type a quotient such as AMD/NVDA. Scaled symbols use BASE/NUMBER.",
        menu_path="Help > Guides > Ratio Charts Guide", keywords=("compare", "ratio", "scaled"),
    ),
    ReferenceEntry(
        "indicators", "ref.category.chart", "Indicators and presets",
        "Add, edit, duplicate, hide, reorder, and save indicator presets. Custom indicators support conditions, "
        "expressions, and explicitly confirmed Python.",
        menu_path="Indicators", lesson_id="moving-averages",
        keywords=("ema", "sma", "rsi", "vwap", "custom"),
    ),
    ReferenceEntry(
        "drawings", "ref.category.chart", "Drawings and chart snapshots",
        "Place and edit horizontal lines, use the chart context menu, and save PNG snapshots.",
        lesson_id="drawings", keywords=("line", "ctrl+h", "snapshot"),
    ),
    ReferenceEntry(
        "events", "ref.category.research", "Corporate and chart events",
        "TradingLab can display earnings, dividends, splits, and other event glyphs when the source provides them.",
        keywords=("earnings", "dividend", "split", "events"),
    ),
    ReferenceEntry(
        "watchlists", "ref.category.research", "Watchlists",
        "Create, import, export, pin, rename, and cycle through watchlists; configure displayed columns per list.",
        menu_path="Watchlists", lesson_id="watchlists", keywords=("symbols", "pin", "columns"),
    ),
    ReferenceEntry(
        "scanner", "ref.category.research", "Scanner",
        "Build condition trees, choose intervals and ranking fields, save scans, and inspect new versus active matches.",
        lesson_id="scanner", keywords=("scan", "rank", "conditions"),
    ),
    ReferenceEntry(
        "heatmaps-quant", "ref.category.research", "Heatmaps and Quant",
        "View live or browser heatmaps and open the Quant tab for volatility, breadth, credit, and ratio context.",
        menu_path="View", keywords=("heatmap", "quant", "vix", "breadth"),
    ),
    ReferenceEntry(
        "entries", "ref.category.trade", "Entry strategies",
        "Create, import, export, arm, disarm, and audit entry strategies driven by prices, indicators, or scanner alerts.",
        menu_path="Strategies", lesson_id="entry-exit-rules", keywords=("entry", "arm", "trigger"),
    ),
    ReferenceEntry(
        "exits", "ref.category.trade", "Exit strategies",
        "Attach market, limit, stop, trailing, time, indicator, or Chandelier exits to paper positions.",
        menu_path="Strategies", lesson_id="paper-position", keywords=("exit", "stop", "target", "attach"),
    ),
    ReferenceEntry(
        "positions", "ref.category.trade", "Paper positions",
        "Entries create paper positions; the Exits tab shows quantity, entry price, attached protection, and panic flatten.",
        lesson_id="paper-position", keywords=("position", "paper", "quantity"),
    ),
    ReferenceEntry(
        "sandbox", "ref.category.trade", "Sandbox bar replay",
        "Replay cached historical bars without future leakage, manage positions, journal decisions, save sessions, "
        "and review performance.",
        menu_path="Sandbox", lesson_id="sandbox-replay", keywords=("replay", "practice", "journal"),
    ),
    ReferenceEntry(
        "strategy-tester", "ref.category.trade", "Strategy Tester",
        "Pair entry and exit strategies, choose a universe and date range, run mechanical tests, inspect reports, "
        "and export CSV, HTML, or PDF.",
        menu_path="Strategies > Strategy Tester", lesson_id="strategy-test-ema",
        keywords=("backtest", "report", "export"),
    ),
    ReferenceEntry(
        "journal", "ref.category.trade", "Journal and review",
        "Review trade evidence, per-symbol results, screenshots, setup tags, and post-trade observations.",
        lesson_id="journal-review", keywords=("journal", "review", "performance"),
    ),
    ReferenceEntry(
        "data", "ref.category.data", "Data sources and credentials",
        "Configure vendor credentials or local data roots. Auto chooses among available providers; Tutorial Mode "
        "derives its display bars locally from AMD/NVDA through yfinance when online and falls back to "
        "deterministic offline data. Source bars are not bundled.",
        menu_path="Tools", lesson_id="data-credentials",
        keywords=("credentials", "source", "alpaca", "schwab", "polygon", "local"),
    ),
    ReferenceEntry(
        "configuration", "ref.category.data", "Settings and configuration files",
        "Change appearance, startup parameters, worker count, sandbox behavior, and explicitly load or save JSON "
        "configuration files.",
        menu_path="File", lesson_id="configuration", keywords=("settings", "theme", "config"),
    ),
    ReferenceEntry(
        "diagnostics", "ref.category.data", "Updates, diagnostics, and data folder",
        "Check for updates, inspect status history, reveal the data folder, export a diagnostic bundle, or reset the install.",
        menu_path="Help", keywords=("updates", "logs", "diagnostics", "reset"),
    ),
)


def lesson_by_id(lesson_id: str) -> Lesson | None:
    return next((lesson for lesson in LESSONS if lesson.id == lesson_id), None)


def reference_matches(query: str) -> tuple[ReferenceEntry, ...]:
    needle = (query or "").strip().casefold()
    if not needle:
        return REFERENCE_ENTRIES
    matches = []
    for entry in REFERENCE_ENTRIES:
        haystack = " ".join(
            (entry.id, entry.category_key, entry.title_key, entry.body_key, entry.menu_path, *entry.keywords)
        ).casefold()
        if needle in haystack:
            matches.append(entry)
    return tuple(matches)


def validate_catalog() -> tuple[str, ...]:
    errors: list[str] = []
    lesson_ids: set[str] = set()
    step_ids: set[str] = set()
    for lesson in LESSONS:
        if lesson.id in lesson_ids:
            errors.append(f"duplicate lesson id: {lesson.id}")
        lesson_ids.add(lesson.id)
        if lesson.version < 1:
            errors.append(f"lesson {lesson.id} has invalid version")
        for key in (lesson.title_key, lesson.summary_key):
            if key not in _ENGLISH:
                errors.append(f"missing English text: {key}")
        for step in lesson.steps:
            if step.id in step_ids:
                errors.append(f"duplicate step id: {step.id}")
            step_ids.add(step.id)
            for key in (step.title_key, step.body_key, step.expected_key):
                if key not in _ENGLISH:
                    errors.append(f"missing English text: {key}")
    ref_ids: set[str] = set()
    for entry in REFERENCE_ENTRIES:
        if entry.id in ref_ids:
            errors.append(f"duplicate reference id: {entry.id}")
        ref_ids.add(entry.id)
        if entry.lesson_id and entry.lesson_id not in lesson_ids:
            errors.append(f"reference {entry.id} has unknown lesson {entry.lesson_id}")
    return tuple(errors)


__all__ = [
    "LESSONS",
    "REFERENCE_ENTRIES",
    "TRACK_BEGINNER",
    "TRACK_EXPERIENCED",
    "TRACKS",
    "Lesson",
    "ReferenceEntry",
    "Step",
    "lesson_by_id",
    "reference_matches",
    "text",
    "validate_catalog",
]
