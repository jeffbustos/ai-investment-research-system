"""Data integrity checks (role 21, R5-21). Problems are reported, never silently repaired; critical ones fail safe."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from .calendar import NY, MarketCalendar
from .providers.base import TIER_ORDER, Classification

REQUIRED = ["ts", "symbol", "open", "high", "low", "close", "volume", "session", "source", "classification"]


@dataclass
class Incident:
    check: str
    severity: str  # info | warning | critical
    detail: str


@dataclass
class IntegrityReport:
    symbol: str
    rows: int
    incidents: list[Incident] = field(default_factory=list)
    coverage: dict[str, float] = field(default_factory=dict)
    last_ts: pd.Timestamp | None = None
    classification: str | None = None

    @property
    def passed(self) -> bool:
        return not any(i.severity == "critical" for i in self.incidents)

    def add(self, check: str, severity: str, detail: str) -> None:
        self.incidents.append(Incident(check, severity, detail))

    def checks_run(self) -> list[str]:
        return CHECKS


CHECKS = ["required_columns", "empty", "duplicate_timestamps", "non_monotonic", "ohlc_consistency",
          "non_positive_price", "negative_volume", "minute_alignment", "outside_sessions", "session_coverage",
          "stale", "abnormal_move", "source_grade", "zero_volume_regular"]


def check_bars(df: pd.DataFrame, symbol: str, calendar: MarketCalendar, *, as_of: datetime | None = None,
               stale_after_s: int = 180, min_coverage: float = 0.98, max_move_pct: float = 10.0,
               required_tier: Classification = Classification.PRELIMINARY) -> IntegrityReport:
    rep = IntegrityReport(symbol=symbol, rows=len(df))
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        rep.add("required_columns", "critical", f"missing columns: {missing}")
        return rep
    if df.empty:
        rep.add("empty", "critical", "no bars")
        return rep

    ts = pd.to_datetime(df["ts"], utc=True)
    rep.last_ts = ts.max()

    dup = int(ts.duplicated().sum())
    if dup:
        rep.add("duplicate_timestamps", "critical", f"{dup} duplicate timestamps")
    if not ts.is_monotonic_increasing:
        rep.add("non_monotonic", "warning", "timestamps not in ascending order")

    o, h, l, c = (df[k].astype(float) for k in ("open", "high", "low", "close"))
    bad_ohlc = int(((h < np.maximum(o, c)) | (l > np.minimum(o, c)) | (l > h)).sum())
    if bad_ohlc:
        rep.add("ohlc_consistency", "critical", f"{bad_ohlc} bars violate low <= open/close <= high")
    non_pos = int(((o <= 0) | (h <= 0) | (l <= 0) | (c <= 0)).sum())
    if non_pos:
        rep.add("non_positive_price", "critical", f"{non_pos} bars with non-positive prices")
    neg_vol = int((df["volume"].astype(float) < 0).sum())
    if neg_vol:
        rep.add("negative_volume", "critical", f"{neg_vol} bars with negative volume")

    misaligned = int(((ts.dt.second != 0) | (ts.dt.microsecond != 0)).sum())
    if misaligned:
        rep.add("minute_alignment", "warning", f"{misaligned} timestamps not on a minute boundary")

    outside = int((df["session"] == "closed").sum())
    if outside:
        rep.add("outside_sessions", "warning", f"{outside} bars outside exchange sessions (holiday/overnight)")

    # Coverage of regular-session minutes per completed session.
    as_of_ts = pd.Timestamp(as_of or datetime.now(timezone.utc))
    as_of_ts = as_of_ts.tz_localize("UTC") if as_of_ts.tzinfo is None else as_of_ts.tz_convert("UTC")
    reg = df[df["session"] == "regular"]
    reg_ts = pd.to_datetime(reg["ts"], utc=True)
    for d, group in reg_ts.groupby(reg_ts.dt.tz_convert(NY).dt.date):
        b = calendar.bounds(d)
        end = min(b.close, as_of_ts.floor("min"))
        expected = int((end - b.open).total_seconds() // 60)
        if expected <= 0:
            continue
        ratio = round(min(1.0, group.dt.floor("min").nunique() / expected), 4)
        rep.coverage[str(d)] = ratio
        if ratio < min_coverage:
            rep.add("session_coverage", "warning",
                    f"{d}: {ratio:.1%} of expected regular-session minutes present (< {min_coverage:.0%})")

    if calendar.is_session(as_of_ts) and calendar.classify(as_of_ts) == "regular":
        age = (as_of_ts - rep.last_ts).total_seconds()
        if age > stale_after_s:
            rep.add("stale", "critical", f"latest bar is {age:.0f}s old during the regular session")

    ordered = df.assign(_ts=ts).sort_values("_ts")
    moves = ordered["close"].astype(float).pct_change().abs() * 100
    gaps = ordered["_ts"].diff().dt.total_seconds()
    jumps = int(((moves > max_move_pct) & (gaps <= 60)).sum())
    if jumps:
        rep.add("abnormal_move", "warning", f"{jumps} one-minute moves above {max_move_pct}% (bad tick or halt?)")

    classes = sorted(set(df["classification"].astype(str)))
    rep.classification = ",".join(classes)
    worst = min(TIER_ORDER[Classification(cl)] for cl in classes)
    if worst < TIER_ORDER[required_tier]:
        rep.add("source_grade", "critical",
                f"data tier {rep.classification} is below the required {required_tier.value} tier")
    elif worst < TIER_ORDER[Classification.EXECUTION]:
        rep.add("source_grade", "info", f"data tier {rep.classification}: not execution-grade; research use only")

    zero = int((reg["volume"].astype(float) == 0).sum())
    if zero:
        rep.add("zero_volume_regular", "info", f"{zero} regular-session bars with zero volume")
    return rep
