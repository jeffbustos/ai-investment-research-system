"""Deterministic indicator engine (role 09; R10.4; ADR-015, ADR-017).

Conventions:
- EMA: alpha = 2/(n+1), seeded with the simple average of the first n values (NaN before).
- RSI and ATR: Wilder smoothing (alpha = 1/n), seeded with the simple average of the first n values.
- Session VWAP: cumulative typical-price VWAP per session, anchored at the regular open by default; bands use the
  volume-weighted standard deviation of typical price.
- Relative volume: cumulative session volume up to each minute divided by the average cumulative volume at the same
  minute over the prior N sessions (time-of-day adjusted).
- No look-ahead: a 1-minute bar stamped t is complete at t+1min. Higher-timeframe values join 1-minute rows by
  their bin END time, and only completed bins are used. Opening-range values exist from the close of the range's
  last bar.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

import numpy as np
import pandas as pd

from ..config import IndicatorConfig
from ..data.calendar import NY, MarketCalendar

ONE_MIN = pd.Timedelta(minutes=1)
NS_UTC = "datetime64[ns, UTC]"


# --- core smoothing ------------------------------------------------------------------------------
def _seeded(values: np.ndarray, n: int, alpha: float) -> np.ndarray:
    if n <= 0:
        raise ValueError("period must be positive")
    out = np.full(len(values), np.nan)
    valid = np.flatnonzero(~np.isnan(values))
    if len(valid) < n:
        return out
    start = valid[0]
    window = values[start:start + n]
    if np.isnan(window).any():
        raise ValueError("the seed window must be contiguous (no gaps in the first n values)")
    prev = window.mean()
    out[start + n - 1] = prev
    for i in range(start + n, len(values)):
        v = values[i]
        if not np.isnan(v):
            prev = alpha * v + (1.0 - alpha) * prev
        out[i] = prev
    return out


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return pd.Series(_seeded(s.to_numpy(dtype=float), n, 2.0 / (n + 1)), index=s.index)


def rma(s: pd.Series, n: int) -> pd.Series:
    return pd.Series(_seeded(s.to_numpy(dtype=float), n, 1.0 / n), index=s.index)


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    avg_gain = rma(delta.clip(lower=0), n)
    avg_loss = rma((-delta).clip(lower=0), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
    out = out.where(avg_loss != 0, 100.0)  # no losses in the window -> 100 (common charting convention)
    return out.where(avg_gain.notna() & avg_loss.notna())


def true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    prev = close.shift(1)
    return pd.concat([high - low, (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1, skipna=True)


def atr(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 14) -> pd.Series:
    return rma(true_range(high, low, close), n)


# --- session helpers -------------------------------------------------------------------------------
def annotate(bars: pd.DataFrame, calendar: MarketCalendar) -> pd.DataFrame:
    df = bars.copy()
    df["ts"] = pd.to_datetime(df["ts"], utc=True).astype(NS_UTC)
    df = df.sort_values("ts", kind="stable").reset_index(drop=True)
    df["session_date"] = df["ts"].dt.tz_convert(NY).dt.date
    df["minute"] = calendar.minute_of_session(df["ts"])
    return df


def session_vwap(df: pd.DataFrame, multipliers: list[float]) -> pd.DataFrame:
    tp = (df["high"] + df["low"] + df["close"]) / 3.0
    v = df["volume"].astype(float)
    g = df["session_date"]
    cum_v = v.groupby(g).cumsum().replace(0, np.nan)
    vwap = (tp * v).groupby(g).cumsum() / cum_v
    var = ((tp * tp * v).groupby(g).cumsum() / cum_v - vwap ** 2).clip(lower=0)
    sd = np.sqrt(var)
    out = pd.DataFrame({"vwap": vwap, "vwap_sd": sd}, index=df.index)
    for k in multipliers:
        out[f"vwap_upper_{k:g}"] = vwap + k * sd
        out[f"vwap_lower_{k:g}"] = vwap - k * sd
    return out


def relative_volume_tod(reg: pd.DataFrame, calendar: MarketCalendar, lookback: int = 20,
                        min_sessions: int = 5) -> pd.Series:
    """Time-of-day adjusted cumulative relative volume for regular-session rows."""
    if reg.empty:
        return pd.Series(dtype=float)
    minute = reg["minute"].astype(int)
    cum = reg["volume"].astype(float).groupby(reg["session_date"]).cumsum()
    table = (pd.DataFrame({"d": reg["session_date"], "m": minute, "c": cum})
             .pivot_table(index="d", columns="m", values="c", aggfunc="last").sort_index().sort_index(axis=1))
    full_cols = range(0, int(table.columns.max()) + 1)
    table = table.reindex(columns=full_cols).ffill(axis=1).fillna(0.0)
    lengths = np.array([calendar.bounds(d).regular_minutes for d in table.index])
    arr = table.to_numpy(dtype=float, copy=True)
    arr[np.asarray(table.columns)[None, :] >= lengths[:, None]] = np.nan  # minutes after an early close
    table = pd.DataFrame(arr, index=table.index, columns=table.columns)
    baseline = table.shift(1).rolling(lookback, min_periods=min_sessions).mean()
    ratio = (table / baseline.replace(0, np.nan)).to_numpy()
    r = table.index.get_indexer(reg["session_date"])
    c = table.columns.get_indexer(minute)
    return pd.Series(ratio[r, c], index=reg.index)


def opening_range(reg: pd.DataFrame, minutes_list: list[int]) -> pd.DataFrame:
    out = pd.DataFrame(index=reg.index)
    g = reg["session_date"]
    for m in minutes_list:
        inside = reg["minute"] < m
        hi = reg["high"].where(inside).groupby(g).transform("max")
        lo = reg["low"].where(inside).groupby(g).transform("min")
        known = reg["minute"] >= (m - 1)  # known at the close of the range's last bar
        out[f"or_high_{m}"] = hi.where(known)
        out[f"or_low_{m}"] = lo.where(known)
    return out


def prior_session_levels(reg: pd.DataFrame, calendar: MarketCalendar) -> pd.DataFrame:
    daily = reg.groupby("session_date").agg(high=("high", "max"), low=("low", "min"), close=("close", "last"))
    prev = reg["session_date"].map({d: calendar.previous_session(d) for d in daily.index})
    return pd.DataFrame({"prev_high": prev.map(daily["high"]), "prev_low": prev.map(daily["low"]),
                         "prev_close": prev.map(daily["close"])}, index=reg.index)


def premarket_levels(df: pd.DataFrame) -> pd.DataFrame:
    """Running premarket high/low during premarket; the final premarket range from the open onward."""
    pre = df["session"] == "pre"
    g = df["session_date"]
    hi, lo = df["high"].where(pre), df["low"].where(pre)
    run_hi, run_lo = hi.groupby(g).cummax(), lo.groupby(g).cummin()
    fin_hi, fin_lo = hi.groupby(g).transform("max"), lo.groupby(g).transform("min")
    later = df["session"].isin(["regular", "post"])
    return pd.DataFrame({"pm_high": np.where(pre, run_hi, np.where(later, fin_hi, np.nan)),
                         "pm_low": np.where(pre, run_lo, np.where(later, fin_lo, np.nan))}, index=df.index)


def resample_regular(reg: pd.DataFrame, minutes: int, calendar: MarketCalendar,
                     extra_last: list[str] | None = None) -> pd.DataFrame:
    """Aggregate regular-session 1-minute bars into bins anchored at the session open."""
    cols = ["ts", "bin_end", "session_date", "open", "high", "low", "close", "volume", "bars"] + (extra_last or [])
    if reg.empty:
        return pd.DataFrame(columns=cols)
    work = reg.assign(_bin=(reg["minute"] // minutes).astype(int))
    agg_spec = {"open": ("open", "first"), "high": ("high", "max"), "low": ("low", "min"),
                "close": ("close", "last"), "volume": ("volume", "sum"), "bars": ("close", "size")}
    for c in extra_last or []:
        agg_spec[c] = (c, "last")
    agg = work.groupby(["session_date", "_bin"], sort=True).agg(**agg_spec).reset_index()
    opens = pd.to_datetime(agg["session_date"].map(lambda d: calendar.bounds(d).open), utc=True)
    closes = pd.to_datetime(agg["session_date"].map(lambda d: calendar.bounds(d).close), utc=True)
    agg["ts"] = (opens + pd.to_timedelta(agg["_bin"] * minutes, unit="min")).astype(NS_UTC)
    end = agg["ts"] + pd.Timedelta(minutes=minutes)
    agg["bin_end"] = end.where(end <= closes, closes).astype(NS_UTC)
    return agg[cols].sort_values("ts").reset_index(drop=True)


def _add_trend_indicators(frame: pd.DataFrame, cfg: IndicatorConfig) -> pd.DataFrame:
    if frame.empty:
        return frame
    frame = frame.copy()
    frame["ema_fast"] = ema(frame["close"], cfg.ema.fast)
    frame["ema_intermediate"] = ema(frame["close"], cfg.ema.intermediate)
    frame["ema_slow"] = ema(frame["close"], cfg.ema.slow)
    frame["rsi"] = rsi(frame["close"], cfg.rsi_period)
    frame["atr"] = atr(frame["high"], frame["low"], frame["close"], cfg.atr_period)
    return frame


@dataclass
class IndicatorFrames:
    m1: pd.DataFrame
    m5: pd.DataFrame
    m15: pd.DataFrame
    as_of: pd.Timestamp
    sessions: int


ALIGN_COLS = ["close", "ema_fast", "ema_intermediate", "ema_slow", "rsi", "atr", "vwap"]


def align_completed(m1: pd.DataFrame, higher: pd.DataFrame, prefix: str) -> pd.DataFrame:
    """Attach, to each 1-minute row, the latest higher-timeframe bin completed by that row's close."""
    cols = [c for c in ALIGN_COLS if c in higher.columns]
    names = [f"{prefix}{c}" for c in cols] + [f"{prefix}bin_end"]
    if m1.empty or higher.empty:
        return pd.DataFrame(np.nan, index=m1.index, columns=names)
    left = pd.DataFrame({"decision_ts": (m1["ts"] + ONE_MIN).astype(NS_UTC), "_idx": m1.index})
    right = higher.loc[higher["complete"], ["bin_end"] + cols].copy()
    right["bin_end"] = right["bin_end"].astype(NS_UTC)
    right = right.rename(columns={c: f"{prefix}{c}" for c in cols})
    right[f"{prefix}bin_end"] = right["bin_end"]
    merged = pd.merge_asof(left.sort_values("decision_ts"), right.sort_values("bin_end"), left_on="decision_ts",
                           right_on="bin_end", direction="backward", allow_exact_matches=True)
    return merged.set_index("_idx").reindex(m1.index)[names]


def compute_frames(bars: pd.DataFrame, cfg: IndicatorConfig, calendar: MarketCalendar,
                   as_of: pd.Timestamp | None = None) -> IndicatorFrames:
    df = annotate(bars, calendar)
    if as_of is None:
        as_of = df["ts"].max() + ONE_MIN if not df.empty else pd.Timestamp.now(tz="UTC")
    as_of = pd.Timestamp(as_of)
    as_of = as_of.tz_localize("UTC") if as_of.tzinfo is None else as_of.tz_convert("UTC")
    df = df[df["ts"] + ONE_MIN <= as_of]  # completed candles only

    pm = premarket_levels(df)
    reg = df[df["session"] == "regular"].copy()
    if reg.empty:
        empty = pd.DataFrame()
        return IndicatorFrames(m1=reg, m5=empty, m15=empty, as_of=as_of, sessions=0)

    if cfg.vwap_anchor == "extended":
        ext = df[df["session"].isin(["pre", "regular"])]
        vw = session_vwap(ext, cfg.vwap_band_multipliers).loc[reg.index]
    else:
        vw = session_vwap(reg, cfg.vwap_band_multipliers)
    base = df[df["session"] != "closed"] if cfg.include_extended_in_indicators else reg
    trend = _add_trend_indicators(base[["ts", "open", "high", "low", "close", "volume"]], cfg).loc[reg.index]

    m1 = pd.concat([reg, vw, trend[["ema_fast", "ema_intermediate", "ema_slow", "rsi", "atr"]],
                    opening_range(reg, cfg.opening_range_minutes), prior_session_levels(reg, calendar),
                    pm.loc[reg.index]], axis=1)
    m1["rvol_tod"] = relative_volume_tod(reg, calendar, cfg.rvol_lookback_sessions, cfg.rvol_min_sessions)
    m1["complete"] = True

    vwap_cols = list(vw.columns)
    frames = {}
    for n in (5, 15):
        rs = resample_regular(m1, n, calendar, extra_last=vwap_cols)
        rs = _add_trend_indicators(rs, cfg)
        rs["complete"] = rs["bin_end"] <= as_of
        frames[n] = rs
    m1 = pd.concat([m1, align_completed(m1, frames[5], "tf5_"), align_completed(m1, frames[15], "tf15_")], axis=1)
    return IndicatorFrames(m1=m1, m5=frames[5], m15=frames[15], as_of=as_of,
                           sessions=int(reg["session_date"].nunique()))


def _num(v) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if np.isnan(f) else round(f, 6)


def latest_snapshot(frames: IndicatorFrames, cfg: IndicatorConfig) -> dict:
    """Latest completed values per timeframe. Every value here is computed by code (ADR-021)."""
    m1 = frames.m1
    if m1.empty:
        return {"available": False, "reason": "no completed regular-session bars"}
    last = m1.iloc[-1]
    today = m1[m1["session_date"] == last["session_date"]]
    snap: dict = {"available": True, "as_of": frames.as_of.isoformat(), "last_bar_ts": last["ts"].isoformat(),
                  "session_date": str(last["session_date"]), "sessions_available": frames.sessions,
                  "price": _num(last["close"])}
    for key in ["ema_fast", "ema_intermediate", "ema_slow", "rsi", "atr", "vwap", "vwap_sd", "rvol_tod",
                "prev_high", "prev_low", "prev_close", "pm_high", "pm_low"]:
        snap[f"m1_{key}" if key in ("ema_fast", "ema_intermediate", "ema_slow", "rsi", "atr") else key] = \
            _num(last.get(key))
    for k in cfg.vwap_band_multipliers:
        snap[f"vwap_upper_{k:g}"] = _num(last.get(f"vwap_upper_{k:g}"))
        snap[f"vwap_lower_{k:g}"] = _num(last.get(f"vwap_lower_{k:g}"))
    for m in cfg.opening_range_minutes:
        snap[f"or_high_{m}"] = _num(last.get(f"or_high_{m}"))
        snap[f"or_low_{m}"] = _num(last.get(f"or_low_{m}"))
    for name, frame in (("m5", frames.m5), ("m15", frames.m15)):
        done = frame[frame["complete"]] if not frame.empty else frame
        if done.empty:
            continue
        row = done.iloc[-1]
        snap[f"{name}_bin_end"] = row["bin_end"].isoformat()
        for key in ["close", "ema_fast", "ema_intermediate", "ema_slow", "rsi", "atr"]:
            snap[f"{name}_{key}"] = _num(row.get(key))
        e = [row.get("ema_fast"), row.get("ema_intermediate"), row.get("ema_slow")]
        snap[f"{name}_ema_stack_bullish"] = bool(all(pd.notna(e)) and e[0] > e[1] > e[2])
        snap[f"{name}_ema_stack_bearish"] = bool(all(pd.notna(e)) and e[0] < e[1] < e[2])
    first_open, prev_close = _num(today.iloc[0]["open"]), snap.get("prev_close")
    snap["gap_pct"] = _num((first_open / prev_close - 1) * 100) if first_open and prev_close else None
    snap["price_vs_vwap_pct"] = (_num((snap["price"] / snap["vwap"] - 1) * 100)
                                 if snap.get("vwap") else None)
    snap["atr_pct"] = (_num(snap["m1_atr"] / snap["price"] * 100) if snap.get("m1_atr") and snap["price"] else None)
    daily_vol = m1.groupby("session_date")["volume"].sum()
    completed_days = daily_vol.iloc[:-1] if len(daily_vol) > 1 else daily_vol
    snap["avg_daily_volume"] = _num(completed_days.mean())
    snap["avg_daily_volume_sessions"] = int(len(completed_days))
    return snap
