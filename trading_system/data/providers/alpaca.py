"""Alpaca historical bars (ADR-012, ADR-028, ADR-029).

SIP is consolidated across all US exchanges and is the primary research feed. On the free plan it is delayed:
requests ending inside the most recent 15 minutes are refused (verified 2026-11-24), so every request ends at
`safe_request_end`. IEX is a single venue, real time on the free plan, and preliminary.
"""

from __future__ import annotations

import os
import time
from dataclasses import replace
from datetime import datetime

import pandas as pd

from ..calendar import MarketCalendar
from .base import Classification, ProviderInfo, ProviderUnavailable, safe_request_end, standardize

_INFO = {
    "iex": ProviderInfo(id="alpaca_iex", name="Alpaca IEX feed", classification=Classification.PRELIMINARY,
                        real_time=True, consolidated=False,
                        notes="Single venue (IEX). VWAP and relative volume from it are distorted.",
                        feed="iex", adjustments=("raw", "split"), delay_seconds=0),
    "sip": ProviderInfo(id="alpaca_sip", name="Alpaca SIP feed", classification=Classification.VALIDATION,
                        real_time=False, consolidated=True,
                        notes="Consolidated history. The free plan refuses the most recent 15 minutes.",
                        feed="sip", adjustments=("raw", "split"), delay_seconds=900),
}


class AlpacaBarsProvider:
    def __init__(self, feed: str = "iex", calendar: MarketCalendar | None = None,
                 key_env: str = "ALPACA_API_KEY", secret_env: str = "ALPACA_SECRET_KEY", client=None,
                 margin_seconds: int = 60, max_retries: int = 5, retry_wait: float = 2.0,
                 delay_seconds: int | None = None):
        if feed not in _INFO:
            raise ValueError("feed must be 'iex' or 'sip'")
        self.feed = feed
        # The delay is an account entitlement (settings.data.feed_delay_seconds); the built-in default is the
        # free plan's, so an unconfigured caller never asks for the restricted window.
        self.info = _INFO[feed] if delay_seconds is None else replace(_INFO[feed], delay_seconds=int(delay_seconds))
        self.calendar = calendar or MarketCalendar()
        self.key_env, self.secret_env = key_env, secret_env
        self._client = client
        self.margin_seconds = margin_seconds
        self.max_retries, self.retry_wait = max_retries, retry_wait

    def _get_client(self):
        if self._client is not None:
            return self._client
        key, secret = os.environ.get(self.key_env), os.environ.get(self.secret_env)
        if not key or not secret:
            raise ProviderUnavailable("alpaca: API keys not configured (owner action: create paper keys and set "
                                      f"{self.key_env}/{self.secret_env} in the environment or .env)")
        from alpaca.data.historical import StockHistoricalDataClient
        self._client = StockHistoricalDataClient(key, secret)
        return self._client

    def request_end(self, end: datetime, now: datetime | None = None) -> datetime:
        return safe_request_end(self.info, end, now, self.margin_seconds)

    def build_request(self, symbol: str, start: datetime, end: datetime, adjustment: str = "raw"):
        from alpaca.data.enums import Adjustment, DataFeed
        from alpaca.data.requests import StockBarsRequest
        from alpaca.data.timeframe import TimeFrame
        adj = {"raw": Adjustment.RAW, "split": Adjustment.SPLIT}[adjustment]
        return StockBarsRequest(symbol_or_symbols=symbol, timeframe=TimeFrame.Minute, start=start,
                                end=self.request_end(end), feed=DataFeed.IEX if self.feed == "iex" else DataFeed.SIP,
                                adjustment=adj)

    def fetch_bars(self, symbol: str, start: datetime, end: datetime, *, include_extended: bool = True,
                   adjustment: str | None = None) -> pd.DataFrame:
        adjustment = adjustment or "raw"
        empty = standardize(pd.DataFrame(columns=["ts", "open", "high", "low", "close", "volume"]), symbol,
                            self.info, self.calendar, adjustment)
        if self.request_end(end) <= start:
            return empty
        client = self._get_client()
        request = self.build_request(symbol, start, end, adjustment)
        for attempt in range(self.max_retries + 1):
            try:
                bars = client.get_stock_bars(request)
                break
            except Exception as exc:  # rate limits back off; other errors surface as unavailability
                text = str(exc).lower()
                if ("429" in text or "rate limit" in text or "too many requests" in text) and \
                        attempt < self.max_retries:
                    time.sleep(self.retry_wait * (2 ** attempt))
                    continue
                raise ProviderUnavailable(f"alpaca: {type(exc).__name__}: {exc}") from exc
        df = bars.df
        if df is None or len(df) == 0:
            return empty
        df = df.reset_index().rename(columns={"timestamp": "ts"})
        if "symbol" in df.columns:
            df = df[df["symbol"].astype(str).str.upper() == symbol.upper()]
        cols = ["ts", "open", "high", "low", "close", "volume"] + [c for c in ("trade_count", "vwap") if c in df]
        out = standardize(df[cols], symbol, self.info, self.calendar, adjustment)
        if not include_extended:
            out = out[out["session"] == "regular"].reset_index(drop=True)
        return out

    def fetch_trades(self, symbol: str, start: datetime, end: datetime) -> pd.DataFrame:
        """Individual trades in [start, end): ts (UTC), price, size, conditions (tuple of codes), exchange.

        Used to investigate coverage shortfalls (2.A): whether a minute without a bar had trades at all. Trades
        are evidence for the coverage report only; they are not stored in the market store."""
        cols = ["ts", "price", "size", "conditions", "exchange"]
        end = self.request_end(end)
        if end <= start:
            return pd.DataFrame(columns=cols)
        from alpaca.data.enums import DataFeed
        from alpaca.data.requests import StockTradesRequest
        client = self._get_client()
        request = StockTradesRequest(symbol_or_symbols=symbol, start=start, end=end,
                                     feed=DataFeed.IEX if self.feed == "iex" else DataFeed.SIP)
        for attempt in range(self.max_retries + 1):
            try:
                result = client.get_stock_trades(request)
                break
            except Exception as exc:
                text = str(exc).lower()
                if ("429" in text or "rate limit" in text or "too many requests" in text) and \
                        attempt < self.max_retries:
                    time.sleep(self.retry_wait * (2 ** attempt))
                    continue
                raise ProviderUnavailable(f"alpaca: {type(exc).__name__}: {exc}") from exc
        data = getattr(result, "data", None) or {}
        rows = [{"ts": t.timestamp, "price": float(t.price), "size": float(t.size),
                 "conditions": tuple(str(c) for c in (t.conditions or [])), "exchange": str(t.exchange)}
                for t in data.get(symbol, data.get(symbol.upper(), []))]
        out = pd.DataFrame(rows, columns=cols)
        if len(out):
            out["ts"] = pd.to_datetime(out["ts"], utc=True)
            out = out[(out["ts"] >= pd.Timestamp(start)) & (out["ts"] < pd.Timestamp(end))].reset_index(drop=True)
        return out
