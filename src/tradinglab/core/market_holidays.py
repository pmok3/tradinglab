"""External U.S. equity market holiday calendar with local disk caching.

Market holidays and early-close days are subject to change (e.g. national
days of mourning, newly observed federal holidays, or exchange schedule
updates), so TradingLab fetches them at low frequency from an authoritative
public exchange schedule rather than hardcoding static holiday formulas.

Authoritative source
--------------------
Primary public source: NYSE's official U.S. equity holiday & trading-hours
page (``https://www.nyse.com/markets/hours-calendars``). U.S. national
equity exchanges (NYSE, NYSE Arca, Nasdaq, Cboe EDGX, MEMX, 24X) share one
consolidated U.S. equity holiday and early-close schedule. The NYSE page
publishes a 3-year holiday table plus explicit ``1:00 p.m.`` early-close
footnotes over unauthenticated HTTPS without bot-blocking non-browser
clients.

Lifecycle & resilience
----------------------
* Startup calls :func:`get_holiday_calendar`, which reads the local JSON
  cache (``%LOCALAPPDATA%\\TradingLab\\market_holidays.json`` via
  :mod:`tradinglab.paths`) synchronously and **never** performs network I/O.
* :func:`refresh_if_needed_async` spawns at most one daemon background
  thread when the cache is missing, older than :data:`CACHE_MAX_AGE_DAYS`,
  or does not cover the current calendar year.
* On any network or parse failure, the existing cached calendar (or
  :data:`EMPTY_CALENDAR`, yielding weekday-only 23/5 rules) is preserved
  untouched — a malformed response can never clobber a valid cache.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from types import MappingProxyType
from typing import Any
from urllib.parse import urlparse

from .timezones import utc_now_iso

logger = logging.getLogger(__name__)

DEFAULT_HOLIDAY_URL: str = "https://www.nyse.com/markets/hours-calendars"
CACHE_FILENAME: str = "market_holidays.json"
CACHE_MAX_AGE_DAYS: int = 7

_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) TradingLab"

_MONTHS: dict[str, int] = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}
_MONTH_PATTERN = "|".join(_MONTHS.keys())
_YEAR_RE = re.compile(r"\b(20\d{2})\b")
_MONTH_DAY_RE = re.compile(
    rf"\b({_MONTH_PATTERN})\s+(\d{{1,2}})\b",
    re.IGNORECASE,
)
_MONTH_DAY_YEAR_RE = re.compile(
    rf"\b({_MONTH_PATTERN})\s+(\d{{1,2}}),\s*(20\d{{2}})\b",
    re.IGNORECASE,
)
_EARLY_CLOSE_RE = re.compile(
    r"close\s+early\s+at\s+(\d{1,2}):(\d{2})\s*(a\.?m\.?|p\.?m\.?)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class HolidayCalendar:
    """Immutable snapshot of U.S. equity full-day closures and early closes."""

    closed_dates: frozenset[date] = field(default_factory=frozenset)
    early_closes: Mapping[date, time] = field(
        default_factory=lambda: MappingProxyType({}),
    )
    fetched_at_utc: str = ""
    source: str = ""
    years: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.closed_dates, frozenset):
            object.__setattr__(self, "closed_dates", frozenset(self.closed_dates))
        if not isinstance(self.early_closes, MappingProxyType):
            object.__setattr__(
                self, "early_closes", MappingProxyType(dict(self.early_closes)),
            )
        if not isinstance(self.years, tuple):
            object.__setattr__(self, "years", tuple(sorted(int(y) for y in self.years)))

    def is_holiday(self, day: date) -> bool:
        """True if ``day`` is a full-day U.S. equity market holiday."""
        return day in self.closed_dates

    def early_close_time(self, day: date) -> time | None:
        """Return the ET early RTH close time for ``day``, or ``None``."""
        return self.early_closes.get(day)

    def is_stale(
        self,
        now_utc: datetime | None = None,
        *,
        max_age_days: int = CACHE_MAX_AGE_DAYS,
    ) -> bool:
        """True when this calendar should be refreshed in the background."""
        if not self.fetched_at_utc or not self.closed_dates or not self.years:
            return True
        now = datetime.now(timezone.utc) if now_utc is None else now_utc
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        if now.year not in self.years:
            return True
        try:
            raw = self.fetched_at_utc
            if raw.endswith("Z"):
                raw = raw[:-1] + "+00:00"
            fetched = datetime.fromisoformat(raw)
            if fetched.tzinfo is None:
                fetched = fetched.replace(tzinfo=timezone.utc)
        except ValueError:
            return True
        return (now - fetched) > timedelta(days=max_age_days)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dictionary."""
        return {
            "version": 1,
            "source": self.source,
            "fetched_at_utc": self.fetched_at_utc,
            "years": list(self.years),
            "closed_dates": sorted(d.isoformat() for d in self.closed_dates),
            "early_closes": {
                d.isoformat(): t.strftime("%H:%M")
                for d, t in sorted(self.early_closes.items())
            },
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> HolidayCalendar:
        """Deserialize from :meth:`to_dict` payload; raises ValueError on bad shape."""
        if not isinstance(data, Mapping):
            raise ValueError("Holiday calendar payload must be a mapping")
        raw_closed = data.get("closed_dates")
        if not isinstance(raw_closed, list):
            raise ValueError("closed_dates must be a list")
        closed = frozenset(date.fromisoformat(str(item)) for item in raw_closed)

        raw_early = data.get("early_closes") or {}
        if not isinstance(raw_early, Mapping):
            raise ValueError("early_closes must be a mapping")
        early: dict[date, time] = {}
        for day_str, hm_str in raw_early.items():
            d = date.fromisoformat(str(day_str))
            parts = str(hm_str).split(":")
            if len(parts) != 2:
                raise ValueError(f"Invalid early-close time: {hm_str!r}")
            early[d] = time(int(parts[0]), int(parts[1]))

        raw_years = data.get("years") or []
        if not isinstance(raw_years, list):
            raise ValueError("years must be a list")
        years = tuple(sorted({int(y) for y in raw_years}))
        return cls(
            closed_dates=closed,
            early_closes=early,
            fetched_at_utc=str(data.get("fetched_at_utc") or ""),
            source=str(data.get("source") or ""),
            years=years,
        )


EMPTY_CALENDAR: HolidayCalendar = HolidayCalendar()


class _NyseHtmlExtractor(HTMLParser):
    """Extract HTML tables and block-level text snippets without external deps."""

    _BLOCK_TAGS = frozenset({"p", "li", "div", "tr", "br", "section", "article"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._table_depth = 0
        self._in_tr = False
        self._in_cell = False
        self._skip_depth = 0
        self.tables: list[list[list[str]]] = []
        self._cur_table: list[list[str]] = []
        self._cur_row: list[str] = []
        self._cur_cell: list[str] = []
        self.blocks: list[str] = []
        self._cur_block: list[str] = []

    def _flush_block(self) -> None:
        if self._cur_block:
            text = " ".join("".join(self._cur_block).split())
            if text:
                self.blocks.append(text)
            self._cur_block = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in ("script", "style"):
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag in self._BLOCK_TAGS:
            self._flush_block()
        if tag == "table":
            self._table_depth += 1
            if self._table_depth == 1:
                self._cur_table = []
        elif tag == "tr" and self._table_depth == 1:
            self._in_tr = True
            self._cur_row = []
        elif tag in ("td", "th") and self._in_tr:
            self._in_cell = True
            self._cur_cell = []

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in ("script", "style"):
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if tag in ("td", "th") and self._in_cell:
            self._in_cell = False
            self._cur_row.append(" ".join("".join(self._cur_cell).split()))
        elif tag == "tr" and self._in_tr:
            self._in_tr = False
            if self._cur_row:
                self._cur_table.append(self._cur_row)
        elif tag == "table" and self._table_depth > 0:
            self._table_depth -= 1
            if self._table_depth == 0:
                self.tables.append(self._cur_table)
        if tag in self._BLOCK_TAGS:
            self._flush_block()

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._in_cell:
            self._cur_cell.append(data)
        self._cur_block.append(data)

    def finish(self) -> None:
        self._flush_block()


def _parse_ampm_time(hour_s: str, minute_s: str, mer_s: str) -> time:
    hour = int(hour_s)
    minute = int(minute_s)
    mer = mer_s.replace(".", "").lower()
    if mer == "pm" and hour != 12:
        hour += 12
    elif mer == "am" and hour == 12:
        hour = 0
    return time(hour, minute)


def parse_nyse_holiday_html(
    html: str,
    *,
    fetched_at_utc: str | None = None,
    source: str = DEFAULT_HOLIDAY_URL,
) -> HolidayCalendar:
    """Parse NYSE's public ``hours-calendars`` HTML into a :class:`HolidayCalendar`.

    Raises :class:`ValueError` when no recognizable U.S. equity holiday table
    or dates are found so an error/bot-challenge response can never overwrite
    a valid cache.
    """
    extractor = _NyseHtmlExtractor()
    extractor.feed(html)
    extractor.finish()

    closed: set[date] = set()
    years_found: set[int] = set()

    for table in extractor.tables:
        if len(table) < 2:
            continue
        header = table[0]
        year_cols: dict[int, int] = {}
        for idx, cell in enumerate(header):
            m = _YEAR_RE.search(cell)
            if m:
                year_cols[idx] = int(m.group(1))
        if not year_cols:
            continue
        for row in table[1:]:
            for idx, year in year_cols.items():
                if idx >= len(row):
                    continue
                cell = row[idx]
                m_md = _MONTH_DAY_RE.search(cell)
                if not m_md:
                    continue
                month = _MONTHS[m_md.group(1).lower()]
                day = int(m_md.group(2))
                try:
                    closed.add(date(year, month, day))
                    years_found.add(year)
                except ValueError:
                    continue
        if closed:
            break

    if not closed or not years_found:
        raise ValueError("No U.S. equity holiday table found in HTML response")

    early_closes: dict[date, time] = {}
    for block in extractor.blocks:
        m_ec = _EARLY_CLOSE_RE.search(block)
        if not m_ec:
            continue
        close_t = _parse_ampm_time(m_ec.group(1), m_ec.group(2), m_ec.group(3))
        for m_d in _MONTH_DAY_YEAR_RE.finditer(block):
            month = _MONTHS[m_d.group(1).lower()]
            day = int(m_d.group(2))
            year = int(m_d.group(3))
            try:
                d = date(year, month, day)
            except ValueError:
                continue
            if d not in closed:
                early_closes[d] = close_t
                years_found.add(year)

    return HolidayCalendar(
        closed_dates=frozenset(closed),
        early_closes=early_closes,
        fetched_at_utc=fetched_at_utc if fetched_at_utc is not None else utc_now_iso(),
        source=source,
        years=tuple(sorted(years_found)),
    )


def fetch_holiday_calendar(
    *,
    url: str = DEFAULT_HOLIDAY_URL,
    timeout: float = 10.0,
    opener: Callable[..., Any] | None = None,
) -> HolidayCalendar:
    """Fetch and parse the authoritative U.S. market holiday schedule over HTTPS."""
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise ValueError(f"Holiday calendar URL must use https://, got {url!r}")
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    open_fn = urllib.request.urlopen if opener is None else opener
    with open_fn(req, timeout=timeout) as resp:
        raw = resp.read()
    html = raw.decode("utf-8", errors="replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
    return parse_nyse_holiday_html(html, fetched_at_utc=utc_now_iso(), source=url)


def cache_path() -> Path:
    """Return the path to the cached holiday calendar JSON file."""
    from ..paths import app_data_dir

    return app_data_dir() / CACHE_FILENAME


_DISK_LOCK = threading.Lock()


def load_cached_calendar(path: Path | None = None) -> HolidayCalendar | None:
    """Load the cached holiday calendar from disk, or ``None`` if absent/corrupt."""
    target = cache_path() if path is None else path
    with _DISK_LOCK:
        if not target.is_file():
            return None
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
            return HolidayCalendar.from_dict(data)
        except (OSError, ValueError, TypeError) as exc:
            logger.debug("Ignoring unreadable holiday cache %s: %s", target, exc)
            return None


def save_cached_calendar(cal: HolidayCalendar, path: Path | None = None) -> bool:
    """Atomically write ``cal`` to disk; returns False if empty or I/O fails."""
    if not cal.closed_dates:
        return False
    target = cache_path() if path is None else path
    payload = json.dumps(cal.to_dict(), indent=2, sort_keys=True)
    with _DISK_LOCK:
        tmp_name: str | None = None
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(target.parent),
                prefix=".market_holidays.",
                suffix=".tmp",
                delete=False,
            ) as fh:
                tmp_name = fh.name
                fh.write(payload)
            for attempt in range(5):
                try:
                    os.replace(tmp_name, target)
                    tmp_name = None
                    return True
                except PermissionError:
                    if attempt == 4:
                        raise
                    import time as _time
                    _time.sleep(0.01 * (attempt + 1))
            return False
        except OSError as exc:
            logger.debug("Failed to persist holiday cache %s: %s", target, exc)
            return False
        finally:
            if tmp_name is not None:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass


# ---------------------------------------------------------------------------
# Process-level cached calendar + coalesced background refresh
# ---------------------------------------------------------------------------
_LOCK = threading.Lock()
_LOADED = False
_ACTIVE_CALENDAR: HolidayCalendar = EMPTY_CALENDAR
_REFRESH_THREAD: threading.Thread | None = None


def get_holiday_calendar() -> HolidayCalendar:
    """Return the active holiday calendar (local disk load once; never HTTP)."""
    global _LOADED, _ACTIVE_CALENDAR
    with _LOCK:
        if not _LOADED:
            loaded = load_cached_calendar()
            _ACTIVE_CALENDAR = loaded if loaded is not None else EMPTY_CALENDAR
            _LOADED = True
        return _ACTIVE_CALENDAR


def set_holiday_calendar(cal: HolidayCalendar | None) -> None:
    """Explicitly install an active holiday calendar (e.g. in tests)."""
    global _LOADED, _ACTIVE_CALENDAR
    with _LOCK:
        _ACTIVE_CALENDAR = cal if cal is not None else EMPTY_CALENDAR
        _LOADED = True


def reset_holiday_calendar() -> None:
    """Reset the in-memory holiday cache so the next call re-reads from disk."""
    global _LOADED, _ACTIVE_CALENDAR, _REFRESH_THREAD
    with _LOCK:
        _LOADED = False
        _ACTIVE_CALENDAR = EMPTY_CALENDAR
        _REFRESH_THREAD = None


def refresh_if_needed_async(
    *,
    fetcher: Callable[[], HolidayCalendar] | None = None,
    path: Path | None = None,
    now_utc: datetime | None = None,
) -> threading.Thread | None:
    """Spawn a daemon refresh thread if the cached calendar is missing or stale.

    Returns the spawned thread (useful for joining in tests) or ``None`` when
    the active calendar is already fresh or a refresh is already running.
    Never raises into callers; network or parse failures leave the existing
    cached calendar intact.
    """
    global _REFRESH_THREAD
    current = get_holiday_calendar()
    if not current.is_stale(now_utc):
        return None

    fetch_fn = fetch_holiday_calendar if fetcher is None else fetcher

    def _worker() -> None:
        global _LOADED, _ACTIVE_CALENDAR, _REFRESH_THREAD
        try:
            fresh = fetch_fn()
            if fresh.closed_dates:
                save_cached_calendar(fresh, path=path)
                with _LOCK:
                    _ACTIVE_CALENDAR = fresh
                    _LOADED = True
        except Exception as exc:  # noqa: BLE001
            logger.debug("Background market-holiday refresh failed: %s", exc)
        finally:
            with _LOCK:
                if _REFRESH_THREAD is threading.current_thread():
                    _REFRESH_THREAD = None

    with _LOCK:
        if _REFRESH_THREAD is not None and _REFRESH_THREAD.is_alive():
            return _REFRESH_THREAD
        thread = threading.Thread(
            target=_worker,
            name="TradingLabHolidayRefresh",
            daemon=True,
        )
        _REFRESH_THREAD = thread
        thread.start()
        return thread


__all__ = [
    "CACHE_FILENAME",
    "CACHE_MAX_AGE_DAYS",
    "DEFAULT_HOLIDAY_URL",
    "EMPTY_CALENDAR",
    "HolidayCalendar",
    "cache_path",
    "fetch_holiday_calendar",
    "get_holiday_calendar",
    "load_cached_calendar",
    "parse_nyse_holiday_html",
    "refresh_if_needed_async",
    "reset_holiday_calendar",
    "save_cached_calendar",
    "set_holiday_calendar",
]
