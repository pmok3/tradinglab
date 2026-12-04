"""Unit tests for :mod:`tradinglab.core.market_holidays`.

Covers:
* Parsing the official NYSE U.S. equity holiday + early-close HTML table
  (including observed-date annotations, non-observed Saturday holidays
  marked ``—*``, and multi-date ``1:00 p.m.`` early-close footnotes).
* Rejection of empty/error/bot-block HTML so bad responses never clobber
  a valid cached calendar.
* Serialization round-trip and atomic disk caching under
  ``TRADINGLAB_DATA_DIR`` (isolated from real user data).
* Staleness checks (7-day TTL and missing current calendar year).
* Non-blocking startup read (``get_holiday_calendar`` never performs HTTP)
  and graceful offline fallback (cached → ``EMPTY_CALENDAR``).
* Asynchronous background refresh coalescing and error resilience.
"""

from __future__ import annotations

import io
import json
from datetime import date, datetime, time, timezone
from pathlib import Path

import pytest

from tradinglab.core import market_holidays as mh

# Representative excerpt matching https://www.nyse.com/markets/hours-calendars.
_SAMPLE_NYSE_HTML = """<!doctype html>
<html><body>
<h1>Holidays and Trading Hours</h1>
<table>
  <thead>
    <tr><th>Holiday</th><th>2026</th><th>2027</th><th>2028</th></tr>
  </thead>
  <tbody>
    <tr>
      <td>New Year&#8217;s Day</td>
      <td>Thursday, January 1</td>
      <td>Friday, January 1</td>
      <td>&mdash;*</td>
    </tr>
    <tr>
      <td>Martin Luther King, Jr. Day</td>
      <td>Monday, January 19</td>
      <td>Monday, January 18</td>
      <td>Monday, January 17</td>
    </tr>
    <tr>
      <td>Good Friday</td>
      <td>Friday, April 3</td>
      <td>Friday, March 26</td>
      <td>Friday, April 14</td>
    </tr>
    <tr>
      <td>Juneteenth National Independence Day</td>
      <td>Friday, June 19</td>
      <td>Friday, June 18 (Juneteenth National Independence Day observed)</td>
      <td>Monday, June 19</td>
    </tr>
    <tr>
      <td>Independence Day</td>
      <td>Friday, July 3 (Independence Day observed)</td>
      <td>Monday, July 5 (Independence Day observed)</td>
      <td>Tuesday, July 4**</td>
    </tr>
    <tr>
      <td>Thanksgiving Day</td>
      <td>Thursday, November 26***</td>
      <td>Thursday, November 25***</td>
      <td>Thursday, November 23***</td>
    </tr>
    <tr>
      <td>Christmas Day</td>
      <td>Friday, December 25****</td>
      <td>Friday, December 24 (Christmas Day observed)</td>
      <td>Monday, December 25</td>
    </tr>
  </tbody>
</table>
<p>* Because the holiday falls on Saturday, January 1, 2028, no New Year&#8217;s Day holiday is observed.</p>
<p>** Each market will close early at 1:00 p.m. (1:15 p.m. for eligible options) on Monday, July 3, 2028. All times are Eastern Time.</p>
<p>*** Each market will close early at 1:00 p.m. (1:15 p.m. for eligible options) on Friday, November 27, 2026, Friday, November 26, 2027, and Friday, November 24, 2028 (the day after Thanksgiving). All times are Eastern Time.</p>
<p>**** Each market will close early at 1:00 p.m. (1:15 p.m. for eligible options) on Thursday, December 24, 2026. All times are Eastern Time.</p>
</body></html>
"""


@pytest.fixture(autouse=True)
def _isolate_holidays(monkeypatch, tmp_path: Path):
    """Redirect app data dir and reset module-level holiday state per test."""
    monkeypatch.setenv("TRADINGLAB_DATA_DIR", str(tmp_path))
    mh.reset_holiday_calendar()
    yield
    mh.reset_holiday_calendar()


class TestParseNyseHtml:
    def test_parses_closed_dates_and_years(self):
        cal = mh.parse_nyse_holiday_html(
            _SAMPLE_NYSE_HTML,
            fetched_at_utc="2026-12-04T12:00:00Z",
        )
        assert cal.years == (2026, 2027, 2028)
        assert cal.is_holiday(date(2026, 1, 1))
        assert cal.is_holiday(date(2026, 1, 19))
        assert cal.is_holiday(date(2026, 4, 3))
        assert cal.is_holiday(date(2026, 6, 19))
        assert cal.is_holiday(date(2026, 7, 3))
        assert cal.is_holiday(date(2026, 11, 26))
        assert cal.is_holiday(date(2026, 12, 25))
        # Observed 2027 dates with parenthetical suffixes
        assert cal.is_holiday(date(2027, 6, 18))
        assert cal.is_holiday(date(2027, 7, 5))
        assert cal.is_holiday(date(2027, 12, 24))
        # Saturday Jan 1, 2028 ("—*") is not observed
        assert not cal.is_holiday(date(2028, 1, 1))
        assert not cal.is_holiday(date(2026, 12, 7))

    def test_parses_early_close_footnotes(self):
        cal = mh.parse_nyse_holiday_html(
            _SAMPLE_NYSE_HTML,
            fetched_at_utc="2026-12-04T12:00:00Z",
        )
        assert cal.early_close_time(date(2026, 11, 27)) == time(13, 0)
        assert cal.early_close_time(date(2026, 12, 24)) == time(13, 0)
        assert cal.early_close_time(date(2027, 11, 26)) == time(13, 0)
        assert cal.early_close_time(date(2028, 7, 3)) == time(13, 0)
        assert cal.early_close_time(date(2028, 11, 24)) == time(13, 0)
        # Regular trading day and full holidays are not early closes
        assert cal.early_close_time(date(2026, 12, 25)) is None
        assert cal.early_close_time(date(2026, 12, 7)) is None

    def test_rejects_empty_or_non_table_html(self):
        with pytest.raises(ValueError, match="holiday"):
            mh.parse_nyse_holiday_html("<html><body>Access Denied</body></html>")


class TestHolidayCalendarSerializationAndStaleness:
    def test_dict_round_trip(self):
        cal = mh.parse_nyse_holiday_html(
            _SAMPLE_NYSE_HTML,
            fetched_at_utc="2026-12-04T12:00:00Z",
            source="https://www.nyse.com/markets/hours-calendars",
        )
        raw = cal.to_dict()
        # Ensure JSON-serializable
        reloaded = mh.HolidayCalendar.from_dict(json.loads(json.dumps(raw)))
        assert reloaded == cal

    def test_staleness_ttl_and_year_coverage(self):
        cal = mh.HolidayCalendar(
            closed_dates=frozenset({date(2026, 12, 25)}),
            early_closes={date(2026, 12, 24): time(13, 0)},
            fetched_at_utc="2026-12-01T00:00:00Z",
            source="test",
            years=(2026, 2027),
        )
        # 3 days old & year covered → fresh
        assert not cal.is_stale(datetime(2026, 12, 4, 0, 0, tzinfo=timezone.utc))
        # 8 days old (> 7-day TTL) → stale
        assert cal.is_stale(datetime(2026, 12, 9, 0, 0, tzinfo=timezone.utc))
        # Year 2028 not covered → stale even if timestamp were recent
        assert cal.is_stale(datetime(2028, 1, 2, 0, 0, tzinfo=timezone.utc))
        # Empty calendar is always stale
        assert mh.EMPTY_CALENDAR.is_stale(datetime(2026, 12, 4, tzinfo=timezone.utc))


class TestDiskCacheAndLifecycle:
    def test_save_and_load_cache_in_data_dir(self, tmp_path: Path):
        cal = mh.parse_nyse_holiday_html(
            _SAMPLE_NYSE_HTML,
            fetched_at_utc="2026-12-04T12:00:00Z",
        )
        assert mh.cache_path() == tmp_path / mh.CACHE_FILENAME
        assert mh.save_cached_calendar(cal) is True
        assert mh.cache_path().is_file()
        loaded = mh.load_cached_calendar()
        assert loaded == cal

    def test_load_corrupt_json_returns_none(self):
        mh.cache_path().write_text("{not valid json", encoding="utf-8")
        assert mh.load_cached_calendar() is None

    def test_get_holiday_calendar_never_blocks_on_network_when_cache_missing(self, monkeypatch):
        def _boom(*_args, **_kwargs):
            raise AssertionError("get_holiday_calendar must never perform network I/O")

        monkeypatch.setattr("urllib.request.urlopen", _boom)
        cal = mh.get_holiday_calendar()
        assert cal == mh.EMPTY_CALENDAR

    def test_get_holiday_calendar_reads_existing_disk_cache(self):
        cal = mh.parse_nyse_holiday_html(
            _SAMPLE_NYSE_HTML,
            fetched_at_utc="2026-12-04T12:00:00Z",
        )
        mh.save_cached_calendar(cal)
        mh.reset_holiday_calendar()
        assert mh.get_holiday_calendar() == cal

    def test_fetch_holiday_calendar_uses_opener(self):
        class _Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *_exc):
                self.close()

        seen_urls: list[str] = []

        def _fake_opener(req, timeout=10.0):
            seen_urls.append(req.full_url)
            return _Resp(_SAMPLE_NYSE_HTML.encode("utf-8"))

        cal = mh.fetch_holiday_calendar(opener=_fake_opener)
        assert seen_urls == [mh.DEFAULT_HOLIDAY_URL]
        assert cal.is_holiday(date(2026, 12, 25))
        assert cal.early_close_time(date(2026, 12, 24)) == time(13, 0)
        assert cal.fetched_at_utc.endswith("Z")

    def test_fetch_rejects_non_https_url(self):
        with pytest.raises(ValueError, match="https"):
            mh.fetch_holiday_calendar(url="http://example.com/holidays")

    def test_refresh_if_needed_async_populates_cache_and_memory(self):
        fetched = mh.parse_nyse_holiday_html(
            _SAMPLE_NYSE_HTML,
            fetched_at_utc="2026-12-04T12:00:00Z",
        )
        calls = {"n": 0}

        def _fetcher():
            calls["n"] += 1
            return fetched

        t = mh.refresh_if_needed_async(
            fetcher=_fetcher,
            now_utc=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc),
        )
        assert t is not None
        t.join(timeout=5.0)
        assert calls["n"] == 1
        assert mh.get_holiday_calendar() == fetched
        assert mh.load_cached_calendar() == fetched

        # Second call while fresh is a no-op (no thread spawned)
        t2 = mh.refresh_if_needed_async(
            fetcher=_fetcher,
            now_utc=datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc),
        )
        assert t2 is None
        assert calls["n"] == 1

    def test_refresh_if_needed_async_preserves_stale_cache_on_network_error(self):
        stale = mh.HolidayCalendar(
            closed_dates=frozenset({date(2026, 12, 25)}),
            early_closes={date(2026, 12, 24): time(13, 0)},
            fetched_at_utc="2026-11-01T00:00:00Z",
            source="old",
            years=(2026,),
        )
        mh.save_cached_calendar(stale)
        mh.reset_holiday_calendar()

        def _failing_fetcher():
            raise OSError("network offline")

        t = mh.refresh_if_needed_async(
            fetcher=_failing_fetcher,
            now_utc=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc),
        )
        assert t is not None
        t.join(timeout=5.0)
        # Stale cache survives offline failure untouched
        assert mh.get_holiday_calendar() == stale
        assert mh.load_cached_calendar() == stale

    def test_concurrent_save_and_load_is_thread_safe(self, tmp_path):
        import threading

        cal = mh.HolidayCalendar(
            closed_dates=frozenset({date(2026, 12, 25)}),
            early_closes={date(2026, 12, 24): time(13, 0)},
            fetched_at_utc="2026-12-04T12:00:00Z",
            source="test",
            years=(2026,),
        )
        p = tmp_path / "concurrent_holidays.json"
        errors: list[str] = []

        def _worker(i: int) -> None:
            for _ in range(5):
                try:
                    ok = mh.save_cached_calendar(cal, path=p)
                    assert ok is True
                    loaded = mh.load_cached_calendar(path=p)
                    assert loaded == cal
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"t{i}: {type(exc).__name__}: {exc}")

        threads = [threading.Thread(target=_worker, args=(i,)) for i in range(16)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        assert errors == []
