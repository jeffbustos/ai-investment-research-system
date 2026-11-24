"""Historical market data store: Parquet files queried with DuckDB (R19, ADR-013).

Layout: <market_dir>/bars/timeframe=<tf>/symbol=<SYM>/date=<YYYY-MM-DD>.parquet (one file per symbol per
New York trading date). Re-ingesting a day replaces rows with the same timestamp, so ingestion is idempotent.
Queries use in-memory DuckDB connections, so the dashboard and the engine never contend for a database lock.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
import pandas as pd

NY = ZoneInfo("America/New_York")
BAR_COLUMNS = ["ts", "symbol", "open", "high", "low", "close", "volume", "session", "source", "classification",
               "ingested_at"]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _sql_str(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


class MarketStore:
    def __init__(self, market_dir: Path, catalog_path: Path | None = None):
        self.market_dir = Path(market_dir)
        self.catalog_path = Path(catalog_path) if catalog_path else None
        self.market_dir.mkdir(parents=True, exist_ok=True)

    def _bars_dir(self, timeframe: str, symbol: str) -> Path:
        return self.market_dir / "bars" / f"timeframe={timeframe}" / f"symbol={symbol}"

    @staticmethod
    def _connect() -> duckdb.DuckDBPyConnection:
        con = duckdb.connect()
        con.execute("SET TimeZone='UTC'")
        return con

    # --- writes -------------------------------------------------------------------------------
    def write_bars(self, df: pd.DataFrame, timeframe: str = "1min") -> list[dict]:
        missing = [c for c in BAR_COLUMNS if c not in df.columns]
        if missing:
            raise ValueError(f"bars missing columns: {missing}")
        if df.empty:
            return []
        frame = df[BAR_COLUMNS].copy()
        frame["ts"] = pd.to_datetime(frame["ts"], utc=True)
        frame["_date"] = frame["ts"].dt.tz_convert(NY).dt.strftime("%Y-%m-%d")
        written = []
        for (symbol, day), part in frame.groupby(["symbol", "_date"], sort=True):
            part = part.drop(columns="_date").sort_values("ts").reset_index(drop=True)
            target_dir = self._bars_dir(timeframe, str(symbol))
            target_dir.mkdir(parents=True, exist_ok=True)
            path = target_dir / f"date={day}.parquet"
            if path.exists():
                old = pd.read_parquet(path)
                old["ts"] = pd.to_datetime(old["ts"], utc=True)
                part = pd.concat([old[~old["ts"].isin(part["ts"])], part]).sort_values("ts").reset_index(drop=True)
            tmp = path.with_suffix(".parquet.tmp")
            part.to_parquet(tmp, index=False)
            os.replace(tmp, path)
            written.append({"symbol": str(symbol), "date": day, "path": str(path), "rows": len(part),
                            "sha256": _sha256(path), "start_ts": part["ts"].iloc[0].isoformat(),
                            "end_ts": part["ts"].iloc[-1].isoformat()})
        return written

    # --- reads --------------------------------------------------------------------------------
    def symbols(self, timeframe: str = "1min") -> list[str]:
        base = self.market_dir / "bars" / f"timeframe={timeframe}"
        if not base.exists():
            return []
        return sorted(p.name.split("=", 1)[1] for p in base.iterdir() if p.is_dir() and any(p.glob("*.parquet")))

    def load_bars(self, symbol: str, start: pd.Timestamp | None = None, end: pd.Timestamp | None = None,
                  timeframe: str = "1min", sessions: list[str] | None = None) -> pd.DataFrame:
        d = self._bars_dir(timeframe, symbol)
        if not d.exists() or not any(d.glob("*.parquet")):
            return pd.DataFrame(columns=BAR_COLUMNS)
        sql = f"SELECT * FROM read_parquet({_sql_str(str(d / '*.parquet'))}) WHERE 1=1"
        params: list = []
        if start is not None:
            sql += " AND ts >= ?"
            params.append(pd.Timestamp(start).to_pydatetime())
        if end is not None:
            sql += " AND ts < ?"
            params.append(pd.Timestamp(end).to_pydatetime())
        if sessions:
            sql += f" AND session IN ({', '.join('?' * len(sessions))})"
            params.extend(sessions)
        sql += " ORDER BY ts"
        con = self._connect()
        try:
            df = con.execute(sql, params).df()
        finally:
            con.close()
        df["ts"] = pd.to_datetime(df["ts"], utc=True)
        return df.reset_index(drop=True)

    def coverage(self, timeframe: str = "1min") -> pd.DataFrame:
        base = self.market_dir / "bars" / f"timeframe={timeframe}"
        cols = ["symbol", "first_ts", "last_ts", "rows", "days", "sources", "classifications"]
        if not base.exists() or not any(base.glob("symbol=*/*.parquet")):
            return pd.DataFrame(columns=cols)
        glob = _sql_str(str(base / "symbol=*" / "*.parquet"))
        con = self._connect()
        try:
            df = con.execute(
                f"SELECT symbol, min(ts) AS first_ts, max(ts) AS last_ts, count(*) AS rows, "
                f"count(DISTINCT CAST(timezone('America/New_York', ts) AS DATE)) AS days, "
                f"string_agg(DISTINCT source, ',') AS sources, "
                f"string_agg(DISTINCT classification, ',') AS classifications "
                f"FROM read_parquet({glob}) GROUP BY symbol ORDER BY symbol").df()
        finally:
            con.close()
        return df

    def refresh_catalog(self) -> None:
        """Write convenience views into the DuckDB catalog file for ad-hoc analysis (optional)."""
        if not self.catalog_path:
            return
        base = self.market_dir / "bars" / "timeframe=1min"
        if not any(base.glob("symbol=*/*.parquet")):
            return
        con = duckdb.connect(str(self.catalog_path))
        try:
            con.execute("CREATE OR REPLACE VIEW bars_1min AS SELECT * FROM read_parquet("
                        f"{_sql_str(str(base / 'symbol=*' / '*.parquet'))})")
        finally:
            con.close()
