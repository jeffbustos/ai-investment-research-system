"""Exchange-aware trading calendar (R18): sessions, early closes, DST and extended hours, via exchange_calendars."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import exchange_calendars as xcals
import numpy as np
import pandas as pd

NY = ZoneInfo("America/New_York")
PRE_OPEN = time(4, 0)
POST_CLOSE = time(20, 0)


@dataclass(frozen=True)
class SessionBounds:
    day: date
    pre_open: pd.Timestamp     # UTC
    open: pd.Timestamp         # UTC
    close: pd.Timestamp        # UTC
    post_close: pd.Timestamp   # UTC
    early_close: bool

    @property
    def regular_minutes(self) -> int:
        return int((self.close - self.open).total_seconds() // 60)


def to_ny_date(value: date | datetime | pd.Timestamp | str) -> date:
    ts = pd.Timestamp(value)
    if ts.tzinfo is not None:
        ts = ts.tz_convert(NY)
    return ts.date()


class MarketCalendar:
    def __init__(self, name: str = "XNYS"):
        self.name = name
        self.cal = _calendar(name)

    def is_session(self, day: date | datetime | pd.Timestamp | str) -> bool:
        try:
            return bool(self.cal.is_session(pd.Timestamp(to_ny_date(day))))
        except Exception:  # outside the calendar's range
            return False

    def sessions(self, start: date | str, end: date | str) -> list[date]:
        rng = self.cal.sessions_in_range(pd.Timestamp(to_ny_date(start)), pd.Timestamp(to_ny_date(end)))
        return [ts.date() for ts in rng]

    def previous_session(self, day: date | str) -> date:
        d = to_ny_date(day)
        if self.is_session(d):
            return self.cal.previous_session(pd.Timestamp(d)).date()
        return self.cal.date_to_session(pd.Timestamp(d), direction="previous").date()

    def bounds(self, day: date | str) -> SessionBounds:
        return _bounds(self.name, to_ny_date(day))

    def classify(self, ts: pd.Timestamp) -> str:
        ts = pd.Timestamp(ts)
        ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
        d = ts.tz_convert(NY).date()
        if not self.is_session(d):
            return "closed"
        b = self.bounds(d)
        if b.pre_open <= ts < b.open:
            return "pre"
        if b.open <= ts < b.close:
            return "regular"
        if b.close <= ts < b.post_close:
            return "post"
        return "closed"

    def classify_series(self, ts: pd.Series) -> pd.Series:
        ts = pd.to_datetime(ts, utc=True)
        days = ts.dt.tz_convert(NY).dt.date
        out = np.full(len(ts), "closed", dtype=object)
        values = ts.dt.tz_localize(None).to_numpy(dtype="datetime64[ns]")  # naive UTC

        def naive(t: pd.Timestamp) -> np.datetime64:
            return np.datetime64(t.tz_convert("UTC").tz_localize(None).to_datetime64(), "ns")

        for d in pd.unique(days):
            if not self.is_session(d):
                continue
            b = self.bounds(d)
            mask = (days == d).to_numpy()
            v = values[mask]
            pre, op, cl, post = naive(b.pre_open), naive(b.open), naive(b.close), naive(b.post_close)
            seg = np.full(mask.sum(), "closed", dtype=object)
            seg[(v >= pre) & (v < op)] = "pre"
            seg[(v >= op) & (v < cl)] = "regular"
            seg[(v >= cl) & (v < post)] = "post"
            out[mask] = seg
        return pd.Series(out, index=ts.index, dtype=object)

    def minute_of_session(self, ts: pd.Series) -> pd.Series:
        """Whole minutes since the regular open for each timestamp (NaN outside the regular session)."""
        ts = pd.to_datetime(ts, utc=True)
        days = ts.dt.tz_convert(NY).dt.date
        opens = days.map(lambda d: self.bounds(d).open if self.is_session(d) else pd.NaT)
        lengths = days.map(lambda d: self.bounds(d).regular_minutes if self.is_session(d) else np.nan)
        minutes = (ts - pd.to_datetime(opens, utc=True)).dt.total_seconds() / 60.0
        inside = (minutes >= 0) & (minutes < lengths.astype(float))
        return minutes.where(inside).floordiv(1)


@lru_cache(maxsize=4)
def _calendar(name: str):
    return xcals.get_calendar(name)


@lru_cache(maxsize=8192)
def _bounds(name: str, d: date) -> SessionBounds:
    cal = _calendar(name)
    session = pd.Timestamp(d)
    open_ = cal.session_open(session).tz_convert("UTC")
    close = cal.session_close(session).tz_convert("UTC")
    pre = pd.Timestamp(datetime.combine(d, PRE_OPEN, NY)).tz_convert("UTC")
    post_cap = pd.Timestamp(datetime.combine(d, POST_CLOSE, NY)).tz_convert("UTC")
    post = min(post_cap, close + timedelta(hours=4))
    early = close.tz_convert(NY).time() < time(16, 0)
    return SessionBounds(day=d, pre_open=pre, open=open_, close=close, post_close=post, early_close=early)
