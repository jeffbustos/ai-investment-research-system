"""Provider interface and standardization of 1-minute bars (R13.2, R13.11, ADR-012).

Every bar carries its feed and adjustment (contract C1). A bar's timestamp is its label, the start of the
minute; it completes one minute later. The bar stamped exactly at a session's close (16:00, or the early-close
time) is labeled `close_boundary` and kept out of the regular-minute count.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Protocol

import numpy as np
import pandas as pd

from ..calendar import NY, MarketCalendar


class Classification(str, Enum):
    TEST_ONLY = "test_only"
    PRELIMINARY = "preliminary"
    VALIDATION = "validation"
    EXECUTION = "execution"


TIER_ORDER = {Classification.TEST_ONLY: 0, Classification.PRELIMINARY: 1, Classification.VALIDATION: 2,
              Classification.EXECUTION: 3}

STANDARD_COLUMNS = ["ts", "symbol", "feed", "adjustment", "open", "high", "low", "close", "volume", "trade_count",
                    "bar_vwap", "session", "source", "classification"]


class ProviderUnavailable(RuntimeError):
    """The provider cannot be used right now (missing keys, network refusal). Never silently substituted."""


@dataclass(frozen=True)
class ProviderInfo:
    id: str
    name: str
    classification: Classification
    real_time: bool
    consolidated: bool
    notes: str
    feed: str = "synthetic"
    adjustments: tuple[str, ...] = ("raw",)
    delay_seconds: int = 0            # data newer than this is refused by the provider on this account


class BarProvider(Protocol):
    info: ProviderInfo

    def fetch_bars(self, symbol: str, start: datetime, end: datetime, *, include_extended: bool = True,
                   adjustment: str | None = None) -> pd.DataFrame: ...


def safe_request_end(info: ProviderInfo, end: datetime, now: datetime | None = None,
                     margin_seconds: int = 60) -> datetime:
    """The latest request end this account may ask for (C3 "SIP request window"): never inside the provider's
    restricted recent window. Real-time feeds return `end` unchanged."""
    if info.delay_seconds <= 0:
        return end
    now = now or datetime.now(timezone.utc)
    limit = now - timedelta(seconds=info.delay_seconds + margin_seconds)
    return min(end, limit)


def label_sessions(ts: pd.Series, calendar: MarketCalendar) -> pd.Series:
    """pre / regular / post / closed from the exchange calendar, plus `close_boundary` for the bar stamped at the
    session close."""
    ts = pd.to_datetime(ts, utc=True)
    labels = calendar.classify_series(ts).astype(str).to_numpy(dtype=object)
    if len(ts):
        days = ts.dt.tz_convert(NY).dt.date
        closes = {d: calendar.bounds(d).close for d in set(days) if calendar.is_session(d)}
        at_close = np.array([closes.get(d) is not None and t == closes[d] for d, t in zip(days, ts)], dtype=bool)
        labels = np.where(at_close, "close_boundary", labels)
    return pd.Series(labels, index=ts.index, dtype=object)


def standardize(raw: pd.DataFrame, symbol: str, info: ProviderInfo, calendar: MarketCalendar,
                adjustment: str | None = None) -> pd.DataFrame:
    """Normalize provider output to the stored bar schema. Rows without prices are dropped (no trade that minute).

    Duplicates and misaligned timestamps are kept here and reported by the integrity checks; ingestion
    de-duplicates explicitly and records an incident (never a silent repair)."""
    adjustment = adjustment or info.adjustments[0]
    if adjustment not in info.adjustments:
        raise ValueError(f"{info.id} does not provide adjustment {adjustment!r} (has {info.adjustments})")
    if raw.empty:
        return pd.DataFrame({c: pd.Series(dtype="object") for c in STANDARD_COLUMNS})
    df = raw.dropna(subset=["open", "high", "low", "close"]).copy()
    if "vwap" in df.columns and "bar_vwap" not in df.columns:      # provider's per-bar VWAP (Alpaca `vw`)
        df = df.rename(columns={"vwap": "bar_vwap"})
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    for c in ("open", "high", "low", "close"):
        df[c] = df[c].astype(float)
    df["volume"] = df["volume"].fillna(0).astype(float)
    for c in ("trade_count", "bar_vwap"):
        df[c] = pd.to_numeric(df[c], errors="coerce").astype(float) if c in df.columns else np.nan
    df["symbol"] = symbol.upper()
    df["feed"] = info.feed
    df["adjustment"] = adjustment
    df["session"] = label_sessions(df["ts"], calendar)
    df["source"] = info.id
    df["classification"] = info.classification.value
    return df[STANDARD_COLUMNS].sort_values("ts", kind="stable").reset_index(drop=True)
