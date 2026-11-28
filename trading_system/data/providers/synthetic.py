"""Seeded synthetic 1-minute bars for tests and offline demos. Classified test_only; never market data."""

from __future__ import annotations

import zlib
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from ..calendar import MarketCalendar
from .base import Classification, ProviderInfo, standardize


class SyntheticProvider:
    info = ProviderInfo(id="synthetic", name="Seeded synthetic generator", classification=Classification.TEST_ONLY,
                        real_time=False, consolidated=False, notes="Generated data for tests only.",
                        feed="synthetic", adjustments=("raw", "split"), delay_seconds=0)

    def __init__(self, seed: int = 7, calendar: MarketCalendar | None = None, base_price: float = 100.0,
                 extended_every: int = 5):
        self.seed = seed
        self.calendar = calendar or MarketCalendar()
        self.base_price = base_price
        self.extended_every = extended_every

    def _session_rows(self, rng: np.random.Generator, d: date, price: float) -> tuple[list, float]:
        b = self.calendar.bounds(d)
        rows = []
        stamps = list(pd.date_range(b.pre_open, b.open - timedelta(minutes=1), freq="1min"))[::self.extended_every]
        reg = list(pd.date_range(b.open, b.close - timedelta(minutes=1), freq="1min"))
        post = list(pd.date_range(b.close, b.post_close - timedelta(minutes=1), freq="1min"))[::self.extended_every]
        n_reg = len(reg)
        for kind, seq in (("pre", stamps), ("regular", reg), ("post", post)):
            for i, ts in enumerate(seq):
                ret = rng.normal(0, 0.0008 if kind == "regular" else 0.0004)
                open_ = price
                close = max(0.5, price * (1 + ret))
                spread = abs(rng.normal(0, 0.0005)) * price
                high = max(open_, close) + spread
                low = max(0.01, min(open_, close) - spread)
                if kind == "regular":
                    u = 1.0 + 2.5 * ((i / max(n_reg - 1, 1)) - 0.5) ** 2 * 4  # U-shaped intraday volume
                    vol = float(max(1, rng.poisson(2000 * u)))
                else:
                    vol = float(max(1, rng.poisson(150)))
                rows.append((ts, open_, high, low, close, vol))
                price = close
        return rows, price

    def fetch_bars(self, symbol: str, start: datetime, end: datetime, *, include_extended: bool = True,
                   adjustment: str | None = None) -> pd.DataFrame:
        start_ts, end_ts = (pd.Timestamp(t) for t in (start, end))
        start_ts = start_ts.tz_localize("UTC") if start_ts.tzinfo is None else start_ts.tz_convert("UTC")
        end_ts = end_ts.tz_localize("UTC") if end_ts.tzinfo is None else end_ts.tz_convert("UTC")
        start, end = start_ts, end_ts
        rng = np.random.default_rng(self.seed + zlib.crc32(symbol.upper().encode()))
        price = self.base_price * (1 + (zlib.crc32(symbol.encode()) % 50) / 100)
        rows: list = []
        for d in self.calendar.sessions(start_ts.tz_convert("America/New_York").date(),
                                        end_ts.tz_convert("America/New_York").date()):
            day_rows, price = self._session_rows(rng, d, price)
            rows.extend(day_rows)
            price *= 1 + rng.normal(0, 0.01)  # overnight gap
        raw = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
        if not raw.empty:
            raw["ts"] = pd.to_datetime(raw["ts"], utc=True)
            raw = raw[(raw["ts"] >= pd.Timestamp(start)) & (raw["ts"] < pd.Timestamp(end))]
        out = standardize(raw, symbol, self.info, self.calendar, adjustment or "raw")
        if not include_extended:
            out = out[out["session"] == "regular"].reset_index(drop=True)
        return out
