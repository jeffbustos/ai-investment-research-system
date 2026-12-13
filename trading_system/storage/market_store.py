"""Versioned market data store (Stage 2 contracts C1 and C2; ADR-029, ADR-031, ADR-039).

C1, feed and adjustment isolation: every series is keyed by feed (sip, iex, yahoo, synthetic) and adjustment
(raw, split, unknown). Every read names both; there is no fallback to another feed or adjustment.

C2, immutable revisions and pinned snapshots: each write publishes an immutable revision of a symbol-day
partition, named by a fingerprint of its normalized content. The current-revision pointer switches atomically
inside a SQLite write transaction, which also serializes concurrent writers so no update is lost. Every
pointer change is kept with its visibility time, so a snapshot for any cutoff selects, per partition, the
latest revision visible at that cutoff. Quality decisions (admit, warn, quarantine) are append-only records
bound to revision IDs; new snapshots refuse quarantined revisions, while audit replay of a stored manifest
reproduces the original inputs and reports later quarantines.

Layout:
  <market_dir>/v2/feed=<f>/adjustment=<a>/timeframe=<tf>/symbol=<SYM>/date=<YYYY-MM-DD>/<fingerprint>.parquet
  <market_dir>/market_index.sqlite   (revisions, pointer history, current pointers, quality decisions,
                                      ingest checkpoints, corporate actions)
Legacy Stage 1 files under <market_dir>/bars/ are migrated by `migrate_legacy` (C1).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import duckdb
import numpy as np
import pandas as pd

if TYPE_CHECKING:
    from ..data.calendar import MarketCalendar

NY = ZoneInfo("America/New_York")
FEEDS = ("sip", "iex", "yahoo", "synthetic")
ADJUSTMENTS = ("raw", "split", "unknown")
# bar_vwap is the provider's VWAP for the minute (Alpaca `vw`), kept apart from the indicator engine's session VWAP.
BAR_COLUMNS = ["ts", "symbol", "feed", "adjustment", "open", "high", "low", "close", "volume", "trade_count",
               "bar_vwap", "session", "source", "classification"]
FINGERPRINT_FLOATS = ["open", "high", "low", "close", "volume", "trade_count", "bar_vwap"]
QUALITY_DECISIONS = ("admit", "warn", "quarantine")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS revisions (
    revision_id TEXT PRIMARY KEY, feed TEXT NOT NULL, adjustment TEXT NOT NULL, timeframe TEXT NOT NULL,
    symbol TEXT NOT NULL, day TEXT NOT NULL, path TEXT NOT NULL, rows INTEGER NOT NULL, first_ts TEXT,
    last_ts TEXT, classification TEXT, source TEXT, retrieved_at TEXT NOT NULL, request_json TEXT,
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pointer_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT, feed TEXT NOT NULL, adjustment TEXT NOT NULL, timeframe TEXT NOT NULL,
    symbol TEXT NOT NULL, day TEXT NOT NULL, revision_id TEXT NOT NULL, visible_from TEXT NOT NULL,
    reason TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS pointer_lookup ON pointer_history (feed, adjustment, timeframe, symbol, day,
    visible_from);
CREATE TABLE IF NOT EXISTS current (
    feed TEXT NOT NULL, adjustment TEXT NOT NULL, timeframe TEXT NOT NULL, symbol TEXT NOT NULL, day TEXT NOT NULL,
    revision_id TEXT NOT NULL, visible_from TEXT NOT NULL,
    PRIMARY KEY (feed, adjustment, timeframe, symbol, day));
CREATE TABLE IF NOT EXISTS quality_decisions (
    decision_id INTEGER PRIMARY KEY AUTOINCREMENT, revision_id TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('admit', 'warn', 'quarantine')), reason TEXT, decided_by TEXT,
    decided_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS quality_lookup ON quality_decisions (revision_id, decided_at);
CREATE TABLE IF NOT EXISTS ingest_checkpoints (
    feed TEXT NOT NULL, adjustment TEXT NOT NULL, symbol TEXT NOT NULL, chunk_start TEXT NOT NULL,
    chunk_end TEXT NOT NULL, completed_at TEXT NOT NULL,
    PRIMARY KEY (feed, adjustment, symbol, chunk_start, chunk_end));
CREATE TABLE IF NOT EXISTS corporate_actions (
    row_id INTEGER PRIMARY KEY AUTOINCREMENT, action_key TEXT NOT NULL, symbol TEXT NOT NULL,
    action_type TEXT NOT NULL, ex_date TEXT, record_date TEXT, payable_date TEXT, process_date TEXT,
    details_json TEXT NOT NULL, content_hash TEXT NOT NULL, source TEXT NOT NULL, retrieved_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS corporate_actions_lookup ON corporate_actions (symbol, action_key, retrieved_at);
CREATE TABLE IF NOT EXISTS corporate_action_coverage (
    row_id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, process_start TEXT NOT NULL,
    process_end TEXT NOT NULL, actions INTEGER NOT NULL, source TEXT NOT NULL, retrieved_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS corporate_action_coverage_lookup ON corporate_action_coverage (symbol, retrieved_at);
"""
_APPEND_ONLY = ("revisions", "pointer_history", "quality_decisions", "corporate_actions",
                "corporate_action_coverage")


def utc_iso(value: datetime | pd.Timestamp | str | None = None) -> str:
    """Fixed-width UTC ISO timestamps, so lexicographic order equals time order in the index."""
    ts = pd.Timestamp.now(tz="UTC") if value is None else pd.Timestamp(value)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    return ts.strftime("%Y-%m-%dT%H:%M:%S.%f+00:00")


def _check_key(feed: str, adjustment: str) -> None:
    if feed not in FEEDS:
        raise ValueError(f"unknown feed {feed!r}; expected one of {FEEDS}")
    if adjustment not in ADJUSTMENTS:
        raise ValueError(f"unknown adjustment {adjustment!r}; expected one of {ADJUSTMENTS}")


def _utc(value) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def _empty_bars() -> pd.DataFrame:
    df = pd.DataFrame({c: pd.Series(dtype="float64") for c in BAR_COLUMNS})
    df["ts"] = pd.Series(dtype="datetime64[ns, UTC]")
    for c in ("symbol", "feed", "adjustment", "session", "source", "classification"):
        df[c] = pd.Series(dtype="object")
    return df


def normalize_bars(df: pd.DataFrame, feed: str, adjustment: str) -> pd.DataFrame:
    """Validate and order a bar frame for storage. Missing optional columns (trade_count, bar_vwap) become NaN."""
    _check_key(feed, adjustment)
    required = ["ts", "symbol", "open", "high", "low", "close", "volume", "session", "source", "classification"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"bars missing columns: {missing}")
    out = df.copy()
    for col, value in (("feed", feed), ("adjustment", adjustment)):
        if col in out.columns and not out.empty and set(out[col].astype(str)) != {value}:
            raise ValueError(f"bars carry {col}={sorted(set(out[col].astype(str)))} but were written as {value!r}")
        out[col] = value
    for col in ("trade_count", "bar_vwap"):
        if col not in out.columns:
            out[col] = np.nan
    out["ts"] = pd.to_datetime(out["ts"], utc=True)
    for col in FINGERPRINT_FLOATS:
        out[col] = pd.to_numeric(out[col], errors="coerce").astype("float64")
    out["symbol"] = out["symbol"].astype(str).str.upper()
    return out[BAR_COLUMNS].sort_values("ts", kind="stable").reset_index(drop=True)


def content_fingerprint(df: pd.DataFrame) -> str:
    """SHA-256 over normalized bar content only: symbol, feed, adjustment, timestamp, OHLCV, trade count, bar VWAP.

    Retrieval metadata is deliberately excluded, so identical data always yields the same fingerprint."""
    d = df.sort_values("ts", kind="stable")
    h = hashlib.sha256(b"bars-v2|")
    for col in ("symbol", "feed", "adjustment"):
        h.update("\x1f".join(d[col].astype(str).tolist()).encode())
        h.update(b"|")
    ts = pd.to_datetime(d["ts"], utc=True).dt.tz_convert(None).to_numpy(dtype="datetime64[ns]").astype("int64")
    h.update(ts.tobytes())
    for col in FINGERPRINT_FLOATS:
        values = d[col].to_numpy(dtype="float64", na_value=np.nan)
        mask = np.isnan(values)
        h.update(mask.tobytes())
        h.update(np.where(mask, 0.0, values).tobytes())
    return h.hexdigest()


@dataclass
class Snapshot:
    """A fixed set of partition revisions for one feed, adjustment and timeframe (C2).

    Readers see exactly these revisions; nothing published later can change a run's inputs."""

    store: "MarketStore"
    feed: str
    adjustment: str
    timeframe: str
    as_of: str                                  # visibility cutoff used to select revisions (UTC ISO)
    revisions: dict[tuple[str, str], tuple[str, str]]  # (symbol, day) -> (revision_id, relative path)
    admitted: dict[str, int | None] = field(default_factory=dict)   # revision_id -> admitting decision id
    excluded: list[dict] = field(default_factory=list)            # quarantined revisions left out
    mode: str = "current"

    def symbols(self) -> list[str]:
        return sorted({s for s, _ in self.revisions})

    def days(self, symbol: str) -> list[str]:
        return sorted(d for s, d in self.revisions if s == symbol.upper())

    def load_bars(self, symbol: str, start: pd.Timestamp | None = None, end: pd.Timestamp | None = None,
                  sessions: list[str] | None = None, columns: list[str] | None = None) -> pd.DataFrame:
        symbol = symbol.upper()
        start = _utc(start) if start is not None else None
        end = _utc(end) if end is not None else None
        paths = []
        for (sym, day), (_, rel) in sorted(self.revisions.items()):
            if sym != symbol:
                continue
            if start is not None and day < start.tz_convert(NY).strftime("%Y-%m-%d"):
                continue
            if end is not None and day > end.tz_convert(NY).strftime("%Y-%m-%d"):
                continue
            paths.append(str(self.store.market_dir / rel))
        if not paths:
            empty = _empty_bars()
            return empty[columns] if columns else empty
        if columns and "ts" not in columns:
            columns = ["ts", *columns]
        select = ", ".join(f'"{c}"' for c in columns) if columns else "*"
        sql = f"SELECT {select} FROM read_parquet(?, union_by_name=true) WHERE 1=1"
        params: list = [paths]
        if start is not None:
            sql += " AND ts >= ?"
            params.append(start.to_pydatetime())
        if end is not None:
            sql += " AND ts < ?"
            params.append(end.to_pydatetime())
        if sessions:
            sql += f" AND session IN ({', '.join('?' * len(sessions))})"
            params.extend(sessions)
        sql += " ORDER BY ts"
        con = MarketStore._duck()
        try:
            df = con.execute(sql, params).df()
        finally:
            con.close()
        df["ts"] = pd.to_datetime(df["ts"], utc=True)
        return df.reset_index(drop=True)

    def to_manifest(self) -> dict:
        return {"feed": self.feed, "adjustment": self.adjustment, "timeframe": self.timeframe, "as_of": self.as_of,
                "mode": self.mode,
                "revisions": [{"symbol": s, "day": d, "revision_id": r, "path": p}
                              for (s, d), (r, p) in sorted(self.revisions.items())],
                "admitted": self.admitted, "excluded": self.excluded}


class MarketStore:
    def __init__(self, market_dir: Path, catalog_path: Path | None = None):
        self.market_dir = Path(market_dir)
        self.catalog_path = Path(catalog_path) if catalog_path else None
        self.market_dir.mkdir(parents=True, exist_ok=True)
        self.index_path = self.market_dir / "market_index.sqlite"
        with self._index() as con:
            con.executescript(_SCHEMA)
            for table in _APPEND_ONLY:
                for op in ("UPDATE", "DELETE"):
                    con.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_{op.lower()} BEFORE {op} ON {table} "
                                f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END")

    # --- connections ------------------------------------------------------------------------------
    def _index(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.index_path, timeout=60, isolation_level=None)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA busy_timeout=60000")
        return con

    @staticmethod
    def _duck() -> duckdb.DuckDBPyConnection:
        con = duckdb.connect()
        con.execute("SET TimeZone='UTC'")
        return con

    def _partition_dir(self, feed: str, adjustment: str, timeframe: str, symbol: str, day: str) -> Path:
        return (self.market_dir / "v2" / f"feed={feed}" / f"adjustment={adjustment}" / f"timeframe={timeframe}"
                / f"symbol={symbol}" / f"date={day}")

    # --- writes -----------------------------------------------------------------------------------
    def write_bars(self, df: pd.DataFrame, *, feed: str, adjustment: str, timeframe: str = "1min",
                   retrieved_at: str | None = None, request: dict | None = None,
                   replace_days: Iterable[str] | None = None, reason: str = "ingest") -> list[dict]:
        """Publish one revision per symbol-day partition in `df`.

        Days in `replace_days` hold the provider's complete answer, so their new content replaces the current
        revision (provider corrections and removals take effect). Other days are partial windows, so new rows are
        merged into the current revision by timestamp. Identical content publishes nothing new."""
        frame = normalize_bars(df, feed, adjustment)
        if frame.empty:
            return []
        replace = set(replace_days or ())
        retrieved = retrieved_at or utc_iso()
        request_json = json.dumps(request or {}, sort_keys=True, default=str)
        frame["_day"] = frame["ts"].dt.tz_convert(NY).dt.strftime("%Y-%m-%d")
        results = []
        for (symbol, day), part in frame.groupby(["symbol", "_day"], sort=True):
            part = part.drop(columns="_day").reset_index(drop=True)
            results.append(self._publish(str(symbol), str(day), part, feed, adjustment, timeframe, retrieved,
                                         request_json, merge=day not in replace, reason=reason))
        return results

    def _publish(self, symbol: str, day: str, part: pd.DataFrame, feed: str, adjustment: str, timeframe: str,
                 retrieved: str, request_json: str, merge: bool, reason: str) -> dict:
        con = self._index()
        try:
            con.execute("BEGIN IMMEDIATE")   # serializes writers: the read-merge-switch below can't lose updates
            row = con.execute("SELECT c.revision_id, r.path FROM current c JOIN revisions r USING (revision_id) "
                              "WHERE c.feed=? AND c.adjustment=? AND c.timeframe=? AND c.symbol=? AND c.day=?",
                              (feed, adjustment, timeframe, symbol, day)).fetchone()
            content = part
            if merge and row is not None:
                old = pd.read_parquet(self.market_dir / row["path"])
                old["ts"] = pd.to_datetime(old["ts"], utc=True)
                content = pd.concat([old[~old["ts"].isin(part["ts"])], part], ignore_index=True)
            content = content[BAR_COLUMNS].sort_values("ts", kind="stable").reset_index(drop=True)
            fingerprint = content_fingerprint(content)
            base = {"symbol": symbol, "date": day, "rows": len(content), "sha256": fingerprint,
                    "revision_id": fingerprint, "start_ts": content["ts"].iloc[0].isoformat(),
                    "end_ts": content["ts"].iloc[-1].isoformat()}
            if row is not None and row["revision_id"] == fingerprint:
                con.execute("COMMIT")
                return {**base, "status": "unchanged", "path": str(self.market_dir / row["path"])}
            target_dir = self._partition_dir(feed, adjustment, timeframe, symbol, day)
            target_dir.mkdir(parents=True, exist_ok=True)
            final = target_dir / f"{fingerprint}.parquet"
            if not final.exists():
                tmp = target_dir / f".tmp-{uuid.uuid4().hex}.parquet"   # unique name: no writer collisions
                content.to_parquet(tmp, index=False)
                os.replace(tmp, final)
            rel = str(final.relative_to(self.market_dir))
            classes = ",".join(sorted(set(content["classification"].astype(str))))
            sources = ",".join(sorted(set(content["source"].astype(str))))
            now = utc_iso()
            last = con.execute("SELECT max(visible_from) AS v FROM pointer_history WHERE feed=? AND adjustment=? "
                               "AND timeframe=? AND symbol=? AND day=?",
                               (feed, adjustment, timeframe, symbol, day)).fetchone()["v"]
            if last is not None and now <= last:                # keep visibility strictly increasing
                now = utc_iso(pd.Timestamp(last) + pd.Timedelta(microseconds=1))
            con.execute("INSERT OR IGNORE INTO revisions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (fingerprint, feed, adjustment, timeframe, symbol, day, rel, len(content),
                         base["start_ts"], base["end_ts"], classes, sources, retrieved, request_json, now))
            con.execute("INSERT INTO pointer_history (feed, adjustment, timeframe, symbol, day, revision_id, "
                        "visible_from, reason) VALUES (?,?,?,?,?,?,?,?)",
                        (feed, adjustment, timeframe, symbol, day, fingerprint, now, reason))
            con.execute("INSERT OR REPLACE INTO current VALUES (?,?,?,?,?,?,?)",
                        (feed, adjustment, timeframe, symbol, day, fingerprint, now))
            con.execute("COMMIT")
            return {**base, "status": "new" if row is None else "revised", "path": str(final), "visible_from": now,
                    "previous_revision": row["revision_id"] if row is not None else None}
        except BaseException:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise
        finally:
            con.close()

    # --- snapshots and quality decisions --------------------------------------------------------
    def snapshot(self, *, feed: str, adjustment: str, cutoff: datetime | pd.Timestamp | str | None = None,
                 symbols: Iterable[str] | None = None, timeframe: str = "1min", enforce_quality: bool = True,
                 start_day: str | None = None, end_day: str | None = None) -> Snapshot:
        """Pin, per partition, the latest revision visible at `cutoff` (default: now). Quarantined revisions are
        left out (and listed) unless `enforce_quality` is False. `start_day`/`end_day` (NY dates, inclusive)
        limit the pinned partitions to the window a run needs."""
        _check_key(feed, adjustment)
        as_of = utc_iso(cutoff)
        wanted = {s.upper() for s in symbols} if symbols is not None else None
        day_sql, day_params = "", []
        if start_day:
            day_sql += " AND p.day >= ?"
            day_params.append(str(start_day))
        if end_day:
            day_sql += " AND p.day <= ?"
            day_params.append(str(end_day))
        con = self._index()
        try:
            rows = con.execute(
                "SELECT p.symbol, p.day, p.revision_id, r.path FROM pointer_history p "
                "JOIN revisions r ON r.revision_id = p.revision_id "
                "WHERE p.feed=? AND p.adjustment=? AND p.timeframe=? AND p.visible_from <= ?" + day_sql +
                " AND p.id = ("
                "  SELECT p2.id FROM pointer_history p2 WHERE p2.feed=p.feed AND p2.adjustment=p.adjustment "
                "  AND p2.timeframe=p.timeframe AND p2.symbol=p.symbol AND p2.day=p.day AND p2.visible_from <= ? "
                "  ORDER BY p2.visible_from DESC, p2.id DESC LIMIT 1)",
                (feed, adjustment, timeframe, as_of, *day_params, as_of)).fetchall()
            decisions = self._latest_decisions(con, [r["revision_id"] for r in rows], utc_iso())
        finally:
            con.close()
        revisions: dict[tuple[str, str], tuple[str, str]] = {}
        admitted: dict[str, int | None] = {}
        excluded: list[dict] = []
        for r in rows:
            if wanted is not None and r["symbol"] not in wanted:
                continue
            dec = decisions.get(r["revision_id"])
            if enforce_quality and dec and dec["decision"] == "quarantine":
                excluded.append({"symbol": r["symbol"], "day": r["day"], "revision_id": r["revision_id"],
                                 "decision_id": dec["decision_id"], "reason": dec["reason"]})
                continue
            revisions[(r["symbol"], r["day"])] = (r["revision_id"], r["path"])
            admitted[r["revision_id"]] = dec["decision_id"] if dec else None
        return Snapshot(self, feed, adjustment, timeframe, as_of, revisions, admitted, excluded,
                        mode="current" if cutoff is None else "as_of")

    def snapshot_from_manifest(self, manifest: dict) -> Snapshot:
        """Audit replay: the exact revisions a run used, regardless of later quality decisions."""
        revisions = {(r["symbol"], r["day"]): (r["revision_id"], r["path"]) for r in manifest["revisions"]}
        return Snapshot(self, manifest["feed"], manifest["adjustment"], manifest["timeframe"], manifest["as_of"],
                        revisions, dict(manifest.get("admitted", {})), list(manifest.get("excluded", [])),
                        mode="audit_replay")

    def vintage(self, snapshot: Snapshot) -> dict:
        """Archive vintage of a snapshot (C3): when its revisions were retrieved and became visible."""
        ids = sorted({rev for rev, _ in snapshot.revisions.values()})
        if not ids:
            return {"revisions": 0}
        con = self._index()
        try:
            out = {"revisions": len(ids), "retrieved_min": None, "retrieved_max": None, "visible_min": None,
                   "visible_max": None}
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                r = con.execute(f"SELECT min(retrieved_at) a, max(retrieved_at) b, min(created_at) c, "
                                f"max(created_at) d FROM revisions WHERE revision_id IN ({','.join('?' * len(chunk))})",
                                chunk).fetchone()
                for key, val, pick in (("retrieved_min", r["a"], min), ("retrieved_max", r["b"], max),
                                       ("visible_min", r["c"], min), ("visible_max", r["d"], max)):
                    out[key] = val if out[key] is None else pick(out[key], val)
        finally:
            con.close()
        return out

    def later_quarantines(self, snapshot: Snapshot, since: str) -> list[dict]:
        """Quarantine decisions made after `since` for revisions in the snapshot (reported, never applied)."""
        ids = [rev for rev, _ in snapshot.revisions.values()]
        if not ids:
            return []
        con = self._index()
        try:
            rows = con.execute(f"SELECT * FROM quality_decisions WHERE decision='quarantine' AND decided_at > ? "
                               f"AND revision_id IN ({','.join('?' * len(ids))}) ORDER BY decision_id",
                               [since, *ids]).fetchall()
        finally:
            con.close()
        return [dict(r) for r in rows]

    def record_quality_decision(self, revision_ids: Iterable[str], decision: str, reason: str,
                                decided_by: str) -> list[int]:
        if decision not in QUALITY_DECISIONS:
            raise ValueError(f"decision must be one of {QUALITY_DECISIONS}")
        now = utc_iso()
        ids = []
        con = self._index()
        try:
            con.execute("BEGIN IMMEDIATE")
            for rev in revision_ids:
                cur = con.execute("INSERT INTO quality_decisions (revision_id, decision, reason, decided_by, "
                                  "decided_at) VALUES (?,?,?,?,?)", (rev, decision, reason, decided_by, now))
                ids.append(int(cur.lastrowid))
            con.execute("COMMIT")
        except BaseException:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise
        finally:
            con.close()
        return ids

    @staticmethod
    def _latest_decisions(con: sqlite3.Connection, revision_ids: list[str], at: str) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for i in range(0, len(revision_ids), 500):
            chunk = revision_ids[i:i + 500]
            rows = con.execute(
                f"SELECT q.* FROM quality_decisions q WHERE q.decided_at <= ? AND q.revision_id IN "
                f"({','.join('?' * len(chunk))}) ORDER BY q.decision_id", [at, *chunk]).fetchall()
            for r in rows:
                out[r["revision_id"]] = dict(r)     # later rows overwrite earlier: the latest decision wins
        return out

    # --- checkpoints (resumable backfills) ------------------------------------------------------
    def checkpoint_done(self, feed: str, adjustment: str, symbol: str, start: str, end: str) -> bool:
        con = self._index()
        try:
            return con.execute("SELECT 1 FROM ingest_checkpoints WHERE feed=? AND adjustment=? AND symbol=? AND "
                               "chunk_start=? AND chunk_end=?", (feed, adjustment, symbol, start, end)).fetchone() \
                is not None
        finally:
            con.close()

    def record_checkpoint(self, feed: str, adjustment: str, symbol: str, start: str, end: str) -> None:
        con = self._index()
        try:
            con.execute("INSERT OR IGNORE INTO ingest_checkpoints VALUES (?,?,?,?,?,?)",
                        (feed, adjustment, symbol, start, end, utc_iso()))
        finally:
            con.close()

    # --- catalog reads ----------------------------------------------------------------------------
    def feeds(self, timeframe: str = "1min") -> list[tuple[str, str]]:
        con = self._index()
        try:
            rows = con.execute("SELECT DISTINCT feed, adjustment FROM current WHERE timeframe=? ORDER BY feed, "
                               "adjustment", (timeframe,)).fetchall()
        finally:
            con.close()
        return [(r["feed"], r["adjustment"]) for r in rows]

    def symbols(self, *, feed: str, adjustment: str, timeframe: str = "1min") -> list[str]:
        _check_key(feed, adjustment)
        con = self._index()
        try:
            rows = con.execute("SELECT DISTINCT symbol FROM current WHERE feed=? AND adjustment=? AND timeframe=? "
                               "ORDER BY symbol", (feed, adjustment, timeframe)).fetchall()
        finally:
            con.close()
        return [r["symbol"] for r in rows]

    def coverage(self, *, feed: str, adjustment: str, timeframe: str = "1min") -> pd.DataFrame:
        """Per-symbol summary of the current revisions (rows and date span). See `coverage_report` for gaps."""
        _check_key(feed, adjustment)
        con = self._index()
        try:
            rows = con.execute(
                "SELECT c.symbol, min(r.first_ts) AS first_ts, max(r.last_ts) AS last_ts, sum(r.rows) AS rows, "
                "count(*) AS days, group_concat(DISTINCT r.source) AS sources, "
                "group_concat(DISTINCT r.classification) AS classifications "
                "FROM current c JOIN revisions r USING (revision_id) "
                "WHERE c.feed=? AND c.adjustment=? AND c.timeframe=? GROUP BY c.symbol ORDER BY c.symbol",
                (feed, adjustment, timeframe)).fetchall()
        finally:
            con.close()
        cols = ["symbol", "first_ts", "last_ts", "rows", "days", "sources", "classifications"]
        df = pd.DataFrame([dict(r) for r in rows], columns=cols)
        if not df.empty:
            df.insert(1, "feed", feed)
            df.insert(2, "adjustment", adjustment)
        return df

    def coverage_report(self, calendar: "MarketCalendar", *, feed: str, adjustment: str, symbols: Iterable[str],
                        start: str, end: str, snapshot: Snapshot | None = None, halt_block_minutes: int = 5,
                        shared_symbols: int = 3, liquid_trades_per_minute: float = 100.0) -> pd.DataFrame:
        """Coverage per symbol and expected session, sessions with zero rows included (2.A).

        The denominator is the session's regular minutes (390, or fewer on an early close, flagged). The
        close-boundary bar is reported separately. Each shortfall is classified from the evidence available:
        - `zero_rows`: nothing for the whole session (provider gap, or the instrument wasn't trading);
        - `provider_outage_likely`: most missing minutes are also missing for at least `shared_symbols` symbols
          (no market-wide halt occurred in the five-year window, so simultaneous gaps point at the provider);
        - `possible_halt`: a contiguous block of at least `halt_block_minutes` missing for this symbol alone
          (a trading halt or a provider gap; confirming a halt needs the exchanges' halt history);
        - `provider_gap_likely`: scattered missing minutes in an instrument trading at least
          `liquid_trades_per_minute` trades a minute (a minute without any trade is implausible);
        - `inactivity_or_gap`: scattered missing minutes in a thinner instrument (no trade that minute, or a gap).
        """
        symbols = [s.upper() for s in symbols]
        snap = snapshot or self.snapshot(feed=feed, adjustment=adjustment, symbols=symbols)
        sessions = calendar.sessions(start, end)
        bounds = {d: calendar.bounds(d) for d in sessions}
        records, missing_by = [], {}
        for symbol in symbols:
            bars = snap.load_bars(symbol, columns=["ts", "session", "trade_count"])
            by_day: dict[str, pd.DataFrame] = {}
            if not bars.empty:
                bars = bars.assign(_day=bars["ts"].dt.tz_convert(NY).dt.strftime("%Y-%m-%d"))
                by_day = {str(k): g for k, g in bars.groupby("_day")}
            for d in sessions:
                b, key = bounds[d], d.strftime("%Y-%m-%d")
                expected = b.regular_minutes
                g = by_day.get(key)
                if g is None or g.empty:
                    present = np.array([], dtype=np.int64)
                    reg = None
                else:
                    reg = g[g["session"] == "regular"]
                    offs = ((reg["ts"] - b.open).dt.total_seconds() // 60).astype(np.int64).to_numpy()
                    present = np.unique(offs[(offs >= 0) & (offs < expected)])
                missing = np.setdiff1d(np.arange(expected, dtype=np.int64), present)
                longest, blocks = 0, 0
                if len(missing):
                    breaks = np.flatnonzero(np.diff(missing) != 1)
                    lengths = np.diff(np.concatenate(([0], breaks + 1, [len(missing)])))
                    longest, blocks = int(lengths.max()), int(len(lengths))
                trades = float(reg["trade_count"].median()) if reg is not None and len(reg) and \
                    reg["trade_count"].notna().any() else None
                missing_by[(symbol, key)] = missing
                records.append({
                    "symbol": symbol, "session": key, "year": d.year, "early_close": b.early_close,
                    "expected_regular": expected, "present_regular": int(len(present)),
                    "coverage": round(len(present) / expected, 4), "missing_minutes": int(len(missing)),
                    "longest_gap_minutes": longest, "gap_blocks": blocks, "median_trades_per_minute": trades,
                    "close_boundary_present": bool(g is not None and (g["session"] == "close_boundary").any()),
                    "status": "complete" if not len(missing) else ("zero_rows" if g is None or g.empty
                                                                    else "shortfall"),
                    "shared_missing_fraction": None, "evidence": "",
                    # Minute offsets from the open, so a shortfall can be checked against trades later.
                    "missing_offsets": " ".join(str(int(m)) for m in missing)})
        # Cross-symbol evidence: how many symbols miss each minute of each session.
        shared: dict[str, np.ndarray] = {}
        for (symbol, key), missing in missing_by.items():
            counts = shared.setdefault(key, np.zeros(400, dtype=np.int64))
            counts[missing] += 1
        for r in records:
            if r["status"] != "shortfall":
                if r["status"] == "zero_rows":
                    r["evidence"] = "no bars for the session"
                continue
            missing = missing_by[(r["symbol"], r["session"])]
            frac = float((shared[r["session"]][missing] >= shared_symbols).mean())
            r["shared_missing_fraction"] = round(frac, 3)
            trades = r["median_trades_per_minute"]
            if frac >= 0.5:
                r["status"] = "provider_outage_likely"
            elif r["longest_gap_minutes"] >= halt_block_minutes:
                r["status"] = "possible_halt"
            elif trades is not None and trades >= liquid_trades_per_minute:
                r["status"] = "provider_gap_likely"
            else:
                r["status"] = "inactivity_or_gap"
            r["evidence"] = (f"{r['missing_minutes']} missing minute(s) in {r['gap_blocks']} block(s), longest "
                             f"{r['longest_gap_minutes']}; {frac:.0%} also missing for >= {shared_symbols} symbols; "
                             f"median {trades if trades is not None else 'n/a'} trades/minute")
        return pd.DataFrame.from_records(records)

    # --- corporate actions (versioned; read as of a cutoff) ------------------------------------
    def record_corporate_actions(self, actions: list[dict], source: str, retrieved_at: str | None = None,
                                 coverage: dict | None = None) -> int:
        """Store a new version of each action whose content changed, and (with `coverage`, a dict of symbols and
        the process-date window fetched) which windows are now known. Returns the number of new versions."""
        retrieved = retrieved_at or utc_iso()
        added = 0
        con = self._index()
        try:
            con.execute("BEGIN IMMEDIATE")
            if coverage:
                for sym in coverage["symbols"]:
                    n = sum(1 for a in actions if a["symbol"].upper() == sym.upper())
                    con.execute("INSERT INTO corporate_action_coverage (symbol, process_start, process_end, actions, "
                                "source, retrieved_at) VALUES (?,?,?,?,?,?)",
                                (sym.upper(), str(coverage["start"]), str(coverage["end"]), n, source, retrieved))
            for a in actions:
                details = json.dumps(a, sort_keys=True, default=str)
                content_hash = hashlib.sha256(details.encode()).hexdigest()
                latest = con.execute("SELECT content_hash FROM corporate_actions WHERE action_key=? ORDER BY row_id "
                                     "DESC LIMIT 1", (a["action_key"],)).fetchone()
                if latest is not None and latest["content_hash"] == content_hash:
                    continue
                con.execute("INSERT INTO corporate_actions (action_key, symbol, action_type, ex_date, record_date, "
                            "payable_date, process_date, details_json, content_hash, source, retrieved_at) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                            (a["action_key"], a["symbol"].upper(), a["action_type"], a.get("ex_date"),
                             a.get("record_date"), a.get("payable_date"), a.get("process_date"), details,
                             content_hash, source, retrieved))
                added += 1
            con.execute("COMMIT")
        except BaseException:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise
        finally:
            con.close()
        return added

    def corporate_actions_established(self, symbol: str, first_day: str, last_day: str,
                                      cutoff: datetime | pd.Timestamp | str, *, mode: str = "prospective") -> bool:
        """True if fetches cover process dates [first_day, last_day] for the symbol: in prospective runs and audit
        replay, only fetches retrieved by the cutoff count; in archive research, any fetch counts. Splits are
        processed on their ex-date, so this establishes every split with an ex-date in the window."""
        con = self._index()
        try:
            if mode == "archive_research":
                rows = con.execute("SELECT process_start, process_end FROM corporate_action_coverage WHERE symbol=?",
                                   (symbol.upper(),)).fetchall()
            else:
                rows = con.execute("SELECT process_start, process_end FROM corporate_action_coverage WHERE symbol=? "
                                   "AND retrieved_at <= ?", (symbol.upper(), utc_iso(cutoff))).fetchall()
        finally:
            con.close()
        reach = str(first_day)
        for start, end in sorted((r["process_start"], r["process_end"]) for r in rows):
            if start > reach:
                break
            if end >= reach:
                reach = (pd.Timestamp(end) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
            if reach > str(last_day):
                return True
        return reach > str(last_day)

    def corporate_actions_as_of(self, symbol: str, cutoff: datetime | pd.Timestamp | str, *,
                                mode: str = "prospective") -> list[dict]:
        """Actions as of a cutoff (C3). Prospective and audit replay: the latest version retrieved by the cutoff.
        Archive research: the latest version now known, counted only from its ex-date (Alpaca gives no
        declaration date)."""
        at = utc_iso(cutoff)
        con = self._index()
        try:
            if mode == "archive_research":
                rows = con.execute(
                    "SELECT * FROM corporate_actions c WHERE symbol=? AND row_id = (SELECT max(row_id) FROM "
                    "corporate_actions c2 WHERE c2.action_key=c.action_key) AND ex_date IS NOT NULL AND ex_date <= ?",
                    (symbol.upper(), pd.Timestamp(at).tz_convert(NY).strftime("%Y-%m-%d"))).fetchall()
            else:
                rows = con.execute(
                    "SELECT * FROM corporate_actions c WHERE symbol=? AND retrieved_at <= ? AND row_id = (SELECT "
                    "max(row_id) FROM corporate_actions c2 WHERE c2.action_key=c.action_key AND c2.retrieved_at <= ?)",
                    (symbol.upper(), at, at)).fetchall()
        finally:
            con.close()
        return [dict(r) | {"details": json.loads(r["details_json"])} for r in rows]

    # --- legacy migration (C1) -------------------------------------------------------------------
    LEGACY_SOURCE_MAP = {"yahoo_chart": ("yahoo", "unknown"), "alpaca_sip": ("sip", "split"),
                         "alpaca_iex": ("iex", "split"), "synthetic": ("synthetic", "raw")}

    def legacy_inventory(self) -> dict:
        base = self.market_dir / "bars"
        files = sorted(base.glob("timeframe=*/symbol=*/*.parquet")) if base.exists() else []
        counts: dict[str, int] = {}
        for f in files:
            src = pd.read_parquet(f, columns=["source"])["source"].astype(str).value_counts()
            for k, v in src.items():
                counts[k] = counts.get(k, 0) + int(v)
        return {"files": len(files), "rows_by_source": counts}

    def migrate_legacy(self, calendar: "MarketCalendar") -> dict:
        """Move Stage 1 files to a read-only audit archive (with checksums) and import their rows as versioned
        series. Rows from an unknown source raise; Yahoo rows land under adjustment=unknown."""
        base = self.market_dir / "bars"
        inventory = self.legacy_inventory()
        if not inventory["files"]:
            return {"migrated": False, "reason": "no legacy files", **inventory}
        from ..data.providers.base import label_sessions
        unknown = set(inventory["rows_by_source"]) - set(self.LEGACY_SOURCE_MAP)
        if unknown:
            raise ValueError(f"legacy rows from unmapped sources: {sorted(unknown)}")
        archive = self.market_dir / "legacy-v1"
        if archive.exists():
            raise FileExistsError(f"{archive} already exists; migration already ran")
        checksums = {}
        for f in sorted(base.glob("timeframe=*/symbol=*/*.parquet")):
            h = hashlib.sha256(f.read_bytes()).hexdigest()
            checksums[str(f.relative_to(self.market_dir))] = h
        frames = [pd.read_parquet(f) for f in sorted(base.glob("timeframe=1min/symbol=*/*.parquet"))]
        legacy = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        shutil.move(str(base), str(archive / "bars"))
        (archive / "CHECKSUMS.json").write_text(json.dumps(checksums, indent=1, sort_keys=True))
        for f in archive.rglob("*.parquet"):
            f.chmod(0o444)
        imported = {}
        for source, group in legacy.groupby(legacy["source"].astype(str)):
            feed, adjustment = self.LEGACY_SOURCE_MAP[source]
            g = group.drop(columns=[c for c in ("ingested_at",) if c in group.columns])
            g = g.assign(session=label_sessions(pd.to_datetime(g["ts"], utc=True), calendar))
            written = self.write_bars(g, feed=feed, adjustment=adjustment, retrieved_at=utc_iso(),
                                      request={"migration": "legacy-v1", "source": source}, reason="legacy_migration")
            imported[f"{feed}/{adjustment}"] = {"rows": int(len(g)), "revisions": len(written)}
        return {"migrated": True, "archive": str(archive), "checksummed_files": len(checksums), **inventory,
                "imported": imported,
                "unrecoverable": "values the Stage 1 store replaced by timestamp (for example the still-forming bars "
                                 "excluded under ADR-025) cannot be recovered from the legacy files"}

    def refresh_catalog(self) -> None:
        """Optional DuckDB catalog view over the current revisions, for ad-hoc analysis."""
        if not self.catalog_path:
            return
        con = self._index()
        try:
            rows = con.execute("SELECT r.path FROM current c JOIN revisions r USING (revision_id)").fetchall()
        finally:
            con.close()
        if not rows:
            return
        paths = ", ".join("'" + str(self.market_dir / r["path"]).replace("'", "''") + "'" for r in rows)
        duck = duckdb.connect(str(self.catalog_path))
        try:
            duck.execute(f"CREATE OR REPLACE VIEW bars_current AS SELECT * FROM read_parquet([{paths}])")
        finally:
            duck.close()
