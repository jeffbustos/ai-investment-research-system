"""Calendar, providers and integrity checks (AC 1.7)."""

from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import pytest

from trading_system.data.integrity import CHECKS, check_bars
from trading_system.data.providers import Classification, ProviderUnavailable, get_provider
from trading_system.data.providers.alpaca import AlpacaBarsProvider
from trading_system.data.providers.yahoo import YahooChartProvider
from tests.conftest import regular_bars


def test_calendar_holiday_early_close_and_dst(cal):
    assert not cal.is_session("2026-11-26")                       # Thanksgiving
    b = cal.bounds("2026-11-27")
    assert b.early_close and b.regular_minutes == 210             # 13:00 ET close
    summer, winter = cal.bounds("2026-07-15"), cal.bounds("2026-11-23")
    assert summer.open.hour == 13 and winter.open.hour == 14      # 09:30 ET in UTC across DST
    assert cal.previous_session("2026-11-27") == pd.Timestamp("2026-11-25").date()


def test_session_classification(cal):
    b = cal.bounds("2026-11-23")
    assert cal.classify(b.pre_open) == "pre"
    assert cal.classify(b.open) == "regular"
    assert cal.classify(b.close) == "post"
    assert cal.classify(pd.Timestamp("2026-11-26T15:00:00Z")) == "closed"


def test_synthetic_provider_is_deterministic_and_test_only(cal):
    p = get_provider("synthetic", calendar=cal)
    a = p.fetch_bars("X", datetime(2026, 11, 16, tzinfo=timezone.utc), datetime(2026, 11, 20, tzinfo=timezone.utc))
    b = p.fetch_bars("X", datetime(2026, 11, 16, tzinfo=timezone.utc), datetime(2026, 11, 20, tzinfo=timezone.utc))
    pd.testing.assert_frame_equal(a.drop(columns="ingested_at"), b.drop(columns="ingested_at"))
    assert set(a["classification"]) == {"test_only"}


def test_alpaca_without_keys_is_unavailable_not_substituted(cal):
    p = AlpacaBarsProvider(feed="sip", calendar=cal)
    with pytest.raises(ProviderUnavailable, match="keys not configured"):
        p.fetch_bars("AAPL", datetime(2026, 11, 20, tzinfo=timezone.utc), datetime(2026, 11, 21, tzinfo=timezone.utc))
    req = p.build_request("AAPL", datetime(2026, 11, 20, tzinfo=timezone.utc), datetime(2026, 11, 21, tzinfo=timezone.utc))
    assert str(req.feed).lower().endswith("sip")
    assert AlpacaBarsProvider(feed="iex", calendar=cal).info.classification == Classification.PRELIMINARY


def test_yahoo_parser_with_mocked_http(cal):
    b = cal.bounds("2026-11-23")
    t0 = int(b.open.timestamp())

    class Resp:
        status_code = 200

        def json(self):
            return {"chart": {"error": None, "result": [{"timestamp": [t0, t0 + 60, t0 + 120],
                    "indicators": {"quote": [{"open": [1.0, None, 1.2], "high": [1.1, None, 1.3],
                                              "low": [0.9, None, 1.1], "close": [1.05, None, 1.25],
                                              "volume": [100, None, 300]}]}}]}}

    class Session:
        def get(self, *a, **k):
            return Resp()

    df = YahooChartProvider(session=Session(), calendar=cal).fetch_bars(
        "AAPL", b.open.to_pydatetime(), b.open.to_pydatetime() + pd.Timedelta(minutes=3))
    assert len(df) == 2 and set(df["session"]) == {"regular"} and set(df["classification"]) == {"preliminary"}


def test_yahoo_http_error_is_unavailable(cal):
    class Resp:
        status_code = 429

    class Session:
        def get(self, *a, **k):
            return Resp()

    with pytest.raises(ProviderUnavailable, match="HTTP 429"):
        YahooChartProvider(session=Session(), calendar=cal).fetch_bars(
            "AAPL", datetime(2026, 11, 20, tzinfo=timezone.utc), datetime(2026, 11, 21, tzinfo=timezone.utc))


def _good(cal):
    return regular_bars(cal, ["2026-11-20", "2026-11-23"])


AS_OF = datetime(2026, 11, 24, 3, tzinfo=timezone.utc)


def test_clean_data_passes_with_preliminary_note(cal):
    df = _good(cal)
    df["classification"] = "preliminary"
    rep = check_bars(df, "TEST", cal, as_of=AS_OF)
    assert rep.passed
    assert [i.check for i in rep.incidents] == ["source_grade"]
    assert rep.coverage == {"2026-11-20": 1.0, "2026-11-23": 1.0}
    assert len(CHECKS) >= 10


@pytest.mark.parametrize("mutate, check, severity", [
    (lambda d: pd.concat([d, d.head(1)]), "duplicate_timestamps", "critical"),
    (lambda d: d.assign(high=d["low"] - 1), "ohlc_consistency", "critical"),
    (lambda d: d.assign(close=-1.0, low=-2.0, open=-1.0, high=0.0), "non_positive_price", "critical"),
    (lambda d: d.assign(volume=-5.0), "negative_volume", "critical"),
    (lambda d: d.drop(d.index[50:120]), "session_coverage", "warning"),
    (lambda d: d.assign(ts=d["ts"] + pd.Timedelta(seconds=7)), "minute_alignment", "warning"),
    (lambda d: d.iloc[::-1], "non_monotonic", "warning"),
    (lambda d: d.assign(session="closed"), "outside_sessions", "warning"),
])
def test_integrity_detects_problems(cal, mutate, check, severity):
    df = mutate(_good(cal))
    rep = check_bars(df, "TEST", cal, as_of=AS_OF, required_tier=Classification.TEST_ONLY)
    found = {(i.check, i.severity) for i in rep.incidents}
    assert (check, severity) in found
    if severity == "critical":
        assert not rep.passed


def test_abnormal_move_and_stale_data(cal):
    df = _good(cal)
    df.loc[df.index[100], ["close", "high"]] = [150.0, 150.0]
    rep = check_bars(df, "TEST", cal, as_of=AS_OF, required_tier=Classification.TEST_ONLY)
    assert any(i.check == "abnormal_move" for i in rep.incidents)
    in_session = cal.bounds("2026-11-24").open + pd.Timedelta(minutes=30)
    rep = check_bars(df, "TEST", cal, as_of=in_session, required_tier=Classification.TEST_ONLY)
    assert any(i.check == "stale" and i.severity == "critical" for i in rep.incidents)


def test_data_below_required_tier_fails_closed(cal):
    rep = check_bars(_good(cal), "TEST", cal, as_of=AS_OF, required_tier=Classification.PRELIMINARY)
    assert not rep.passed and any(i.check == "source_grade" and i.severity == "critical" for i in rep.incidents)


def test_missing_columns_and_empty(cal):
    assert not check_bars(pd.DataFrame({"ts": []}), "X", cal).passed
    empty = _good(cal).iloc[0:0]
    rep = check_bars(empty, "X", cal)
    assert not rep.passed and rep.incidents[0].check == "empty"
