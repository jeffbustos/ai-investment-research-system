"""Yahoo Finance chart endpoint: free 1-minute bars for preliminary research only (ADR-012, ADR-023)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd
import requests

from ..calendar import MarketCalendar
from .base import Classification, ProviderInfo, ProviderUnavailable, standardize

CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
MAX_WINDOW = timedelta(days=7)
MAX_HISTORY = timedelta(days=29)      # Yahoo serves 1-minute bars for about the last 30 days only


class YahooChartProvider:
    info = ProviderInfo(
        id="yahoo_chart", name="Yahoo Finance chart endpoint (unofficial)",
        classification=Classification.PRELIMINARY, real_time=False, consolidated=True,
        notes="Unofficial, personal research use; ~30 days of 1-minute history; not for validation or execution. "
              "Volume is overstated against consolidated data (ADR-029); adjustment convention undocumented.",
        feed="yahoo", adjustments=("unknown",), delay_seconds=0)

    def __init__(self, session: requests.Session | None = None, calendar: MarketCalendar | None = None,
                 timeout: float = 20.0):
        self.http = session or requests.Session()
        self.calendar = calendar or MarketCalendar()
        self.timeout = timeout

    def _fetch_window(self, symbol: str, start: datetime, end: datetime, include_extended: bool) -> pd.DataFrame:
        params = {"interval": "1m", "period1": int(start.timestamp()), "period2": int(end.timestamp()),
                  "includePrePost": "true" if include_extended else "false", "events": "div,splits"}
        try:
            resp = self.http.get(CHART_URL.format(symbol=symbol), params=params, timeout=self.timeout,
                                 headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
        except requests.RequestException as exc:
            raise ProviderUnavailable(f"yahoo: network error: {exc}") from exc
        if resp.status_code != 200:
            raise ProviderUnavailable(f"yahoo: HTTP {resp.status_code} for {symbol}")
        chart = resp.json().get("chart", {})
        if chart.get("error"):
            raise ProviderUnavailable(f"yahoo: {chart['error'].get('description', chart['error'])}")
        results = chart.get("result") or []
        if not results or not results[0].get("timestamp"):
            return pd.DataFrame(columns=["ts", "open", "high", "low", "close", "volume"])
        r = results[0]
        q = r["indicators"]["quote"][0]
        return pd.DataFrame({"ts": pd.to_datetime(r["timestamp"], unit="s", utc=True), "open": q.get("open"),
                             "high": q.get("high"), "low": q.get("low"), "close": q.get("close"),
                             "volume": q.get("volume")})

    def fetch_bars(self, symbol: str, start: datetime, end: datetime, *, include_extended: bool = True,
                   adjustment: str | None = None) -> pd.DataFrame:
        start = start.astimezone(timezone.utc)
        end = end.astimezone(timezone.utc)
        limit = datetime.now(timezone.utc) - MAX_HISTORY
        if start < limit < end:       # a window reaching past Yahoo's history starts at its limit instead of failing
            start = limit
        frames, cursor = [], start
        while cursor < end:
            window_end = min(cursor + MAX_WINDOW, end)
            frames.append(self._fetch_window(symbol, cursor, window_end, include_extended))
            cursor = window_end
        raw = pd.concat([f for f in frames if not f.empty], ignore_index=True) if any(
            not f.empty for f in frames) else pd.DataFrame(columns=["ts", "open", "high", "low", "close", "volume"])
        return standardize(raw, symbol, self.info, self.calendar, adjustment or "unknown")
