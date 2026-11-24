"""Indicator values against hand-computed references, plus look-ahead protection (AC 1.8)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from trading_system.indicators import (atr, compute_frames, ema, latest_snapshot, opening_range, premarket_levels,
                                       prior_session_levels, relative_volume_tod, resample_regular, rma, rsi,
                                       session_vwap, annotate)
from tests.conftest import regular_bars


def test_ema_seeded_with_sma():
    out = ema(pd.Series([1, 2, 3, 4, 5, 6], dtype=float), 3)
    assert np.isnan(out[:2]).all()
    assert out[2:].tolist() == pytest.approx([2.0, 3.0, 4.0, 5.0])


def test_rma_wilder():
    out = rma(pd.Series([1, 2, 3, 4, 5, 6], dtype=float), 3)
    assert out[2:].tolist() == pytest.approx([2.0, 2.666667, 3.444444, 4.296296], rel=1e-5)


def test_rsi_wilder_reference():
    out = rsi(pd.Series([10, 11, 12, 11, 13], dtype=float), 3)
    assert np.isnan(out[:3]).all()
    assert out[3] == pytest.approx(66.666667, rel=1e-6)
    assert out[4] == pytest.approx(83.333333, rel=1e-6)


def test_rsi_no_losses_is_100():
    out = rsi(pd.Series([1, 2, 3, 4, 5], dtype=float), 3)
    assert out.dropna().eq(100.0).all()


def test_atr_wilder_reference():
    h = pd.Series([10, 11, 12, 13], dtype=float)
    l = pd.Series([9, 10, 10, 12], dtype=float)
    c = pd.Series([9.5, 10.5, 11.5, 12.5])
    out = atr(h, l, c, 3)
    assert out[2] == pytest.approx(1.5)
    assert out[3] == pytest.approx(1.5)


def test_vwap_and_bands_reference():
    df = pd.DataFrame({"high": [11.0, 13.0], "low": [9.0, 11.0], "close": [10.0, 12.0], "volume": [100.0, 300.0],
                       "session_date": ["d", "d"]})
    out = session_vwap(df, [1.0, 2.0])
    assert out["vwap"].tolist() == pytest.approx([10.0, 11.5])
    assert out["vwap_sd"].iloc[1] == pytest.approx(np.sqrt(0.75))
    assert out["vwap_upper_1"].iloc[1] == pytest.approx(11.5 + np.sqrt(0.75))
    assert out["vwap_lower_2"].iloc[1] == pytest.approx(11.5 - 2 * np.sqrt(0.75))


def test_vwap_resets_each_session():
    df = pd.DataFrame({"high": [11.0, 21.0], "low": [9.0, 19.0], "close": [10.0, 20.0], "volume": [1.0, 1.0],
                       "session_date": ["d1", "d2"]})
    assert session_vwap(df, [1.0])["vwap"].tolist() == pytest.approx([10.0, 20.0])


def test_relative_volume_time_of_day(cal):
    days = ["2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20", "2026-11-23"]
    df = annotate(regular_bars(cal, days, {"2026-11-23": 200.0}), cal)
    rv = relative_volume_tod(df, cal, lookback=20, min_sessions=5)
    first = df["session_date"] == df["session_date"].iloc[0]
    assert rv[first].isna().all()                         # no baseline yet
    last = df["session_date"] == pd.Timestamp("2026-11-23").date()
    assert rv[last].tolist() == pytest.approx([2.0] * int(last.sum()))


def test_relative_volume_handles_early_close(cal):
    days = ["2026-11-19", "2026-11-20", "2026-11-23", "2026-11-24", "2026-11-25", "2026-11-27", "2026-11-30"]
    df = annotate(regular_bars(cal, days), cal)
    rv = relative_volume_tod(df, cal, lookback=20, min_sessions=5)
    late = (df["session_date"] == pd.Timestamp("2026-11-30").date()) & (df["minute"] >= 300)
    assert rv[late].tolist() == pytest.approx([1.0] * int(late.sum()))  # half day excluded at those minutes


def test_opening_range_has_no_lookahead(cal):
    df = annotate(regular_bars(cal, ["2026-11-23"]), cal)
    df.loc[df["minute"] == 2, "high"] = 150.0
    df.loc[df["minute"] == 10, "high"] = 999.0               # after the 5-minute range
    out = opening_range(df, [5, 15])
    assert out.loc[df["minute"] < 4, "or_high_5"].isna().all()
    assert out.loc[df["minute"] >= 4, "or_high_5"].eq(150.0).all()
    assert out.loc[df["minute"] >= 14, "or_high_15"].eq(999.0).all()
    assert out.loc[df["minute"] < 14, "or_high_15"].isna().all()


def test_prior_session_levels_use_calendar(cal):
    df = annotate(regular_bars(cal, ["2026-11-25", "2026-11-27"]), cal)
    df.loc[df.index[389], "close"] = 123.0                    # last bar of Nov 25 (before Thanksgiving)
    out = prior_session_levels(df, cal)
    nov27 = df["session_date"] == pd.Timestamp("2026-11-27").date()
    assert out.loc[nov27, "prev_close"].eq(123.0).all()
    assert out.loc[~nov27, "prev_close"].isna().all()


def test_premarket_running_then_final(cal):
    b = cal.bounds("2026-11-23")
    ts = [b.pre_open, b.pre_open + pd.Timedelta(minutes=1), b.open]
    df = pd.DataFrame({"ts": ts, "high": [10.0, 12.0, 20.0], "low": [9.0, 8.0, 19.0],
                       "session": ["pre", "pre", "regular"]})
    df["session_date"] = pd.to_datetime(df["ts"], utc=True).dt.tz_convert("America/New_York").dt.date
    out = premarket_levels(df)
    assert out["pm_high"].tolist() == [10.0, 12.0, 12.0]
    assert out["pm_low"].tolist() == [9.0, 8.0, 8.0]


def test_resample_aggregation_and_early_close(cal):
    df = annotate(regular_bars(cal, ["2026-11-27"]), cal)
    df["volume"] = 1.0
    df.loc[df["minute"] == 3, "high"] = 200.0
    rs = resample_regular(df, 15, cal)
    assert rs.iloc[0]["high"] == 200.0 and rs.iloc[0]["volume"] == 15.0 and rs.iloc[0]["bars"] == 15
    assert rs["bin_end"].max() == cal.bounds("2026-11-27").close      # 13:00 ET early close
    assert len(rs) == 14


def test_compute_frames_completed_candles_only(cal, bundle):
    df = regular_bars(cal, ["2026-11-20", "2026-11-23"])
    df["close"] = np.linspace(100, 110, len(df))
    cutoff_bar = pd.Timestamp(cal.bounds("2026-11-23").open) + pd.Timedelta(minutes=37)
    as_of = cutoff_bar + pd.Timedelta(seconds=30)                     # bar at 10:07 is still developing
    fr = compute_frames(df, bundle.indicators, cal, as_of=as_of)
    assert fr.m1["ts"].max() == cutoff_bar - pd.Timedelta(minutes=1)
    assert (fr.m5["bin_end"][fr.m5["complete"]] <= as_of).all()
    decision = fr.m1["ts"] + pd.Timedelta(minutes=1)
    for prefix in ("tf5_", "tf15_"):
        known = fr.m1[f"{prefix}bin_end"].notna()
        assert (fr.m1.loc[known, f"{prefix}bin_end"] <= decision[known]).all()


def test_higher_timeframe_value_appears_exactly_at_bin_close(cal, bundle):
    df = regular_bars(cal, ["2026-11-23"])
    df["close"] = np.arange(len(df), dtype=float) + 100
    fr = compute_frames(df, bundle.indicators, cal)
    m1 = fr.m1.set_index("minute")
    assert m1.loc[13, "tf15_close"] != 114.0       # 9:43 bar closes at 9:44: first 15-min bin not done
    assert m1.loc[14, "tf15_close"] == 114.0        # 9:44 bar closes at 9:45: bin complete, close = minute 14


def test_snapshot_values_come_from_frames(synthetic_bars, cal, bundle):
    fr = compute_frames(synthetic_bars, bundle.indicators, cal)
    snap = latest_snapshot(fr, bundle.indicators)
    last = fr.m1.iloc[-1]
    assert snap["price"] == pytest.approx(last["close"])
    assert snap["vwap"] == pytest.approx(last["vwap"])
    assert snap["sessions_available"] == fr.sessions
    assert set(["or_high_5", "or_high_15", "or_high_30", "vwap_upper_1", "vwap_lower_2"]) <= set(snap)


def test_indicator_calculation_is_deterministic(synthetic_bars, cal, bundle):
    a = compute_frames(synthetic_bars, bundle.indicators, cal).m1
    b = compute_frames(synthetic_bars, bundle.indicators, cal).m1
    pd.testing.assert_frame_equal(a, b)
