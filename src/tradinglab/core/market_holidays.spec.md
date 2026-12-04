# core/market_holidays.py — Spec

Last updated: 2026-12-04

## Purpose
External U.S. equity market holiday and early-close calendar with local disk
caching and non-blocking background refresh. Replaces static hardcoded holiday
tables because market closures are subject to change (national days of
mourning, newly observed holidays, exchange schedule adjustments).

## Public API
- `DEFAULT_HOLIDAY_URL = "https://www.nyse.com/markets/hours-calendars"` —
  authoritative unauthenticated HTTPS schedule published by NYSE (shared across
  U.S. national equity exchanges: NYSE, NYSE Arca, Nasdaq, Cboe EDGX, MEMX, 24X).
- `CACHE_FILENAME = "market_holidays.json"` / `CACHE_MAX_AGE_DAYS = 7`.
- `HolidayCalendar` (frozen dataclass):
  - `closed_dates: frozenset[date]`
  - `early_closes: Mapping[date, time]` (immutable `MappingProxyType`)
  - `fetched_at_utc: str`, `source: str`, `years: tuple[int, ...]`
  - `is_holiday(day: date) -> bool`
  - `early_close_time(day: date) -> time | None`
  - `is_stale(now_utc=None, *, max_age_days=7) -> bool` — true when empty,
    unparseable timestamp, older than `max_age_days`, or `now_utc.year` is not
    covered by `years`.
  - `to_dict() -> dict` / `from_dict(data) -> HolidayCalendar`.
- `EMPTY_CALENDAR: HolidayCalendar` — offline/uninitialized fallback (weekday-only).
- `parse_nyse_holiday_html(html, *, fetched_at_utc=None, source=DEFAULT_HOLIDAY_URL) -> HolidayCalendar` —
  parses the multi-year holiday `<table>` and `close early at HH:MM p.m.`
  footnotes using stdlib `html.parser`. Raises `ValueError` if no holiday table
  or dates are extracted.
- `fetch_holiday_calendar(*, url=DEFAULT_HOLIDAY_URL, timeout=10.0, opener=None) -> HolidayCalendar` —
  HTTPS-only fetch + parse.
- `cache_path() -> Path` — `paths.app_data_dir() / "market_holidays.json"`.
- `load_cached_calendar(path=None) -> HolidayCalendar | None` — serialized by
  `_DISK_LOCK`; corrupt/missing cache returns `None` without raising.
- `save_cached_calendar(cal, path=None) -> bool` — atomic temp-file +
  `os.replace` serialized by `_DISK_LOCK` with bounded Windows
  `PermissionError` retry; refuses to persist an empty calendar.
- `get_holiday_calendar() -> HolidayCalendar` — lazy local disk load once per
  process; never performs network I/O synchronously.
- `set_holiday_calendar(cal)` / `reset_holiday_calendar()` — deterministic test hooks.
- `refresh_if_needed_async(*, fetcher=None, path=None, now_utc=None) -> threading.Thread | None` —
  coalesced single daemon background thread that fetches, atomically persists,
  and updates the in-memory calendar only when stale.

## Dependencies
- Internal: `core.timezones.utc_now_iso`, `paths.app_data_dir` (lazy).
- External: stdlib only (`datetime`, `html.parser`, `json`, `os`, `re`,
  `tempfile`, `threading`, `urllib.request`, `urllib.parse`). Zero new packages.

## Invariants
- `get_holiday_calendar()` NEVER performs network I/O (preserves fast, offline-safe startup).
- Failed or malformed fetches NEVER overwrite a valid on-disk or in-memory calendar.
- Non-HTTPS URLs are rejected by `fetch_holiday_calendar`.
- All disk writes respect `TRADINGLAB_DATA_DIR` / `paths.app_data_dir()`.

## Testing
- `tests/core/test_market_holidays.py` covers HTML parsing (multi-year closures,
  observed suffixes, unobserved Saturday holidays, multi-date `1:00 p.m.` early
  closes, bad HTML rejection), JSON round-trip, staleness TTL + year coverage,
  atomic disk cache under `TRADINGLAB_DATA_DIR`, zero-network startup read,
  coalesced async refresh, and offline error preservation.
