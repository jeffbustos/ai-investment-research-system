from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import pytest

from trading_system.config import load_config
from trading_system.data.calendar import MarketCalendar
from trading_system.data.providers import get_provider


@pytest.fixture(autouse=True)
def isolated_data_root(tmp_path, monkeypatch):
    """Every test writes to its own data root; real project data is never touched."""
    root = tmp_path / "data"
    monkeypatch.setenv("TS_DATA_ROOT", str(root))
    monkeypatch.setenv("TS_SKIP_DOTENV", "1")
    for var in ("ANTHROPIC_API_KEY", "ALPACA_API_KEY", "ALPACA_SECRET_KEY", "SEC_USER_AGENT"):
        monkeypatch.delenv(var, raising=False)
    return root


@pytest.fixture(scope="session")
def cal() -> MarketCalendar:
    return MarketCalendar()


@pytest.fixture
def bundle():
    return load_config()


@pytest.fixture(scope="session")
def synthetic_bars(cal) -> pd.DataFrame:
    p = get_provider("synthetic", calendar=cal)
    return p.fetch_bars("TEST", datetime(2026, 10, 20, tzinfo=timezone.utc), datetime(2026, 11, 24, tzinfo=timezone.utc))


def regular_bars(cal: MarketCalendar, days: list[str], volume_per_min: dict[str, float] | None = None,
                 price: float = 100.0, symbol: str = "TEST") -> pd.DataFrame:
    """Flat regular-session bars, one per minute, for exact-value tests."""
    rows = []
    for d in days:
        b = cal.bounds(d)
        vol = (volume_per_min or {}).get(d, 100.0)
        for ts in pd.date_range(b.open, b.close - pd.Timedelta(minutes=1), freq="1min"):
            rows.append({"ts": ts, "symbol": symbol, "open": price, "high": price + 1, "low": price - 1,
                         "close": price, "volume": vol, "session": "regular", "source": "synthetic",
                         "classification": "test_only", "ingested_at": "x"})
    return pd.DataFrame(rows)
