"""Operational database (SQLite): workflow state, findings, audit trail and later-stage records (R14).

Append-only tables are enforced with triggers (ADR-018). The audit log is hash-chained so tampering is detectable.
Concurrency: WAL mode, a busy timeout, one in-process writer lock; dashboards open read-only connections.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA_VERSION = 1

_CORE = """
CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS config_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, version INTEGER NOT NULL, sha256 TEXT NOT NULL,
    content TEXT NOT NULL, recorded_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agents (
    agent_id TEXT PRIMARY KEY, name TEXT NOT NULL, department TEXT NOT NULL, implementation TEXT NOT NULL,
    ai_mode TEXT NOT NULL, status TEXT NOT NULL, stage INTEGER NOT NULL, config_version INTEGER NOT NULL,
    config_sha256 TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, definition TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS workflow_runs (
    run_id TEXT PRIMARY KEY, workflow TEXT NOT NULL, status TEXT NOT NULL, mode TEXT NOT NULL,
    started_at TEXT NOT NULL, finished_at TEXT, params TEXT NOT NULL, summary TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES workflow_runs(run_id), agent_id TEXT NOT NULL,
    parent_task_id TEXT, depth INTEGER NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
    started_at TEXT, finished_at TEXT, input TEXT NOT NULL, output TEXT, error TEXT, duration_ms INTEGER);
CREATE INDEX IF NOT EXISTS idx_tasks_run ON tasks(run_id);
CREATE TABLE IF NOT EXISTS messages (
    message_id TEXT PRIMARY KEY, run_id TEXT, task_id TEXT, message_type TEXT NOT NULL, sender TEXT NOT NULL,
    recipients TEXT NOT NULL, symbol TEXT, created_at TEXT NOT NULL, expires_at TEXT, payload TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_messages_run ON messages(run_id);
CREATE TABLE IF NOT EXISTS findings (
    finding_id TEXT PRIMARY KEY, run_id TEXT, task_id TEXT NOT NULL, agent_id TEXT NOT NULL, symbol TEXT,
    created_at TEXT NOT NULL, expires_at TEXT, availability TEXT NOT NULL, direction TEXT NOT NULL,
    recommended_action TEXT NOT NULL, body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_findings_run ON findings(run_id);
CREATE INDEX IF NOT EXISTS idx_findings_symbol ON findings(symbol);
CREATE TABLE IF NOT EXISTS data_quality_incidents (
    incident_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, symbol TEXT, source TEXT, check_name TEXT NOT NULL,
    severity TEXT NOT NULL, detail TEXT NOT NULL, detected_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS data_ingestions (
    ingestion_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, provider TEXT NOT NULL, classification TEXT NOT NULL,
    symbol TEXT NOT NULL, timeframe TEXT NOT NULL, start_ts TEXT, end_ts TEXT, rows INTEGER NOT NULL, path TEXT,
    sha256 TEXT, ingested_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cost_events (
    cost_id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, category TEXT NOT NULL, provider TEXT, model TEXT,
    agent_id TEXT, run_id TEXT, task_id TEXT, strategy_id TEXT, opportunity_id TEXT, input_tokens INTEGER,
    output_tokens INTEGER, usd REAL, note TEXT);
CREATE TABLE IF NOT EXISTS run_manifests (
    manifest_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, mode TEXT NOT NULL, cutoff TEXT NOT NULL,
    feed TEXT NOT NULL, adjustment TEXT NOT NULL, manifest TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_manifests_run ON run_manifests(run_id);
CREATE TABLE IF NOT EXISTS audit_log (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
    entity TEXT NOT NULL, entity_id TEXT, detail TEXT NOT NULL, prev_hash TEXT NOT NULL, hash TEXT NOT NULL);
"""

# Entities used from Stage 2 onward (R14.1). Created now so the schema is complete; bodies are JSON.
_LATER = ["securities", "fundamental_snapshots", "corporate_actions", "news_events", "economic_events",
          "opportunities", "signals", "trade_proposals", "risk_decisions", "orders", "executions", "positions",
          "account_snapshots", "strategy_definitions", "strategy_versions", "backtest_results",
          "validation_results", "performance_metrics", "system_incidents", "approvals"]

APPEND_ONLY = ["audit_log", "messages", "findings", "cost_events", "config_versions", "data_quality_incidents",
               "data_ingestions", "risk_decisions", "executions", "approvals", "run_manifests"]

GENESIS = "0" * 64


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _dumps(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


class OpsDB:
    def __init__(self, path: Path, read_only: bool = False):
        self.path = Path(path)
        self.read_only = read_only
        self._lock = threading.RLock()
        if read_only:
            uri = f"file:{self.path}?mode=ro"
            self.conn = sqlite3.connect(uri, uri=True, check_same_thread=False, timeout=10)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(self.path, check_same_thread=False, timeout=10)
            self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA busy_timeout=10000")
        self.conn.execute("PRAGMA foreign_keys=ON")

    # --- schema ---------------------------------------------------------------------------
    def init_schema(self) -> None:
        with self._lock:
            self.conn.executescript(_CORE)
            for table in _LATER:
                self.conn.execute(
                    f"CREATE TABLE IF NOT EXISTS {table} (id TEXT PRIMARY KEY, symbol TEXT, status TEXT, "
                    f"created_at TEXT NOT NULL, body TEXT NOT NULL)")
            for table in APPEND_ONLY:
                for op in ("UPDATE", "DELETE"):
                    self.conn.execute(
                        f"CREATE TRIGGER IF NOT EXISTS {table}_no_{op.lower()} BEFORE {op} ON {table} "
                        f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END")
            self.conn.execute("INSERT OR IGNORE INTO schema_migrations VALUES (?, ?)", (SCHEMA_VERSION, _now()))
            self.conn.commit()

    def tables(self) -> list[str]:
        rows = self.query("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        return [r["name"] for r in rows]

    # --- primitives -------------------------------------------------------------------------
    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        if self.read_only:
            raise PermissionError("read-only connection")
        with self._lock:
            try:
                yield self.conn
                self.conn.commit()
            except Exception:
                self.conn.rollback()
                raise

    def execute(self, sql: str, params: tuple | list = ()) -> int:
        with self.transaction() as c:
            cur = c.execute(sql, params)
            return cur.lastrowid

    def query(self, sql: str, params: tuple | list = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def close(self) -> None:
        self.conn.close()

    # --- audit trail --------------------------------------------------------------------------
    @staticmethod
    def _audit_hash(prev_hash: str, ts: str, actor: str, action: str, entity: str, entity_id: str | None,
                    detail: str) -> str:
        payload = _dumps([prev_hash, ts, actor, action, entity, entity_id, detail])
        return hashlib.sha256(payload.encode()).hexdigest()

    def audit(self, actor: str, action: str, entity: str, entity_id: str | None = None,
              detail: dict | None = None) -> None:
        with self.transaction() as c:
            row = c.execute("SELECT hash FROM audit_log ORDER BY audit_id DESC LIMIT 1").fetchone()
            prev = row["hash"] if row else GENESIS
            ts, body = _now(), _dumps(detail or {})
            h = self._audit_hash(prev, ts, actor, action, entity, entity_id, body)
            c.execute("INSERT INTO audit_log (ts, actor, action, entity, entity_id, detail, prev_hash, hash) "
                      "VALUES (?,?,?,?,?,?,?,?)", (ts, actor, action, entity, entity_id, body, prev, h))

    def verify_audit_chain(self) -> tuple[bool, int | None]:
        prev = GENESIS
        for r in self.query("SELECT * FROM audit_log ORDER BY audit_id"):
            expected = self._audit_hash(prev, r["ts"], r["actor"], r["action"], r["entity"], r["entity_id"],
                                        r["detail"])
            if r["prev_hash"] != prev or r["hash"] != expected:
                return False, r["audit_id"]
            prev = r["hash"]
        return True, None

    # --- records --------------------------------------------------------------------------------
    def record_config_version(self, kind: str, version: int, sha256: str, content: dict) -> bool:
        """Store a configuration version if it changed. Returns True when a new version was recorded."""
        last = self.query("SELECT sha256 FROM config_versions WHERE kind=? ORDER BY id DESC LIMIT 1", (kind,))
        if last and last[0]["sha256"] == sha256:
            return False
        self.execute("INSERT INTO config_versions (kind, version, sha256, content, recorded_at) VALUES (?,?,?,?,?)",
                     (kind, version, sha256, _dumps(content), _now()))
        self.audit("system", "config_recorded", "config", kind, {"version": version, "sha256": sha256})
        return True

    def upsert_agent(self, a: Any) -> None:
        d = a.model_dump(mode="json")
        self.execute(
            "INSERT INTO agents (agent_id, name, department, implementation, ai_mode, status, stage, config_version, "
            "config_sha256, definition, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(agent_id) DO UPDATE SET name=excluded.name, department=excluded.department, "
            "implementation=excluded.implementation, ai_mode=excluded.ai_mode, status=excluded.status, "
            "stage=excluded.stage, config_version=excluded.config_version, config_sha256=excluded.config_sha256, "
            "definition=excluded.definition, updated_at=excluded.updated_at",
            (a.id, a.name, d["department"], d["implementation"], d["ai_mode"], d["status"], a.stage,
             a.config_version, a.fingerprint(), _dumps(d), _now()))

    def insert_run(self, run_id: str, workflow: str, mode: str, params: dict) -> None:
        self.execute("INSERT INTO workflow_runs (run_id, workflow, status, mode, started_at, params) "
                     "VALUES (?,?,?,?,?,?)", (run_id, workflow, "running", mode, _now(), _dumps(params)))

    def finish_run(self, run_id: str, status: str, summary: dict | None = None, error: str | None = None) -> None:
        self.execute("UPDATE workflow_runs SET status=?, finished_at=?, summary=?, error=? WHERE run_id=?",
                     (status, _now(), _dumps(summary or {}), error, run_id))

    def insert_task(self, task_id: str, run_id: str, agent_id: str, parent: str | None, depth: int,
                    inputs: dict) -> None:
        self.execute("INSERT INTO tasks (task_id, run_id, agent_id, parent_task_id, depth, status, created_at, input) "
                     "VALUES (?,?,?,?,?,?,?,?)", (task_id, run_id, agent_id, parent, depth, "queued", _now(),
                                                  _dumps(inputs)))

    def update_task(self, task_id: str, **fields: Any) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        vals = [(_dumps(v) if isinstance(v, (dict, list)) else v) for v in fields.values()]
        self.execute(f"UPDATE tasks SET {cols} WHERE task_id=?", (*vals, task_id))

    def insert_message(self, env: Any) -> None:
        d = env.model_dump(mode="json")
        self.execute("INSERT INTO messages (message_id, run_id, task_id, message_type, sender, recipients, symbol, "
                     "created_at, expires_at, payload) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (d["message_id"], d["run_id"], d["task_id"], d["message_type"], d["sender"],
                      _dumps(d["recipients"]), d["symbol"], d["created_at"], d["expires_at"], _dumps(d["payload"])))

    def insert_finding(self, f: Any) -> None:
        d = f.model_dump(mode="json")
        self.execute("INSERT INTO findings (finding_id, run_id, task_id, agent_id, symbol, created_at, expires_at, "
                     "availability, direction, recommended_action, body) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (d["finding_id"], d["run_id"], d["task_id"], d["agent_id"], d["symbol"], d["analysis_ts"],
                      d["expires_at"], d["availability"], d["direction"], d["recommended_action"], _dumps(d)))

    def insert_incident(self, run_id: str | None, symbol: str | None, source: str | None, check: str,
                        severity: str, detail: str) -> None:
        self.execute("INSERT INTO data_quality_incidents (run_id, symbol, source, check_name, severity, detail, "
                     "detected_at) VALUES (?,?,?,?,?,?,?)", (run_id, symbol, source, check, severity, detail, _now()))

    def insert_ingestion(self, run_id: str | None, provider: str, classification: str, symbol: str,
                         timeframe: str, start_ts: str | None, end_ts: str | None, rows: int, path: str | None,
                         sha256: str | None) -> None:
        self.execute("INSERT INTO data_ingestions (run_id, provider, classification, symbol, timeframe, start_ts, "
                     "end_ts, rows, path, sha256, ingested_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (run_id, provider, classification, symbol, timeframe, start_ts, end_ts, rows, path, sha256,
                      _now()))

    def insert_cost(self, **row: Any) -> None:
        row.setdefault("ts", _now())
        cols = ", ".join(row)
        self.execute(f"INSERT INTO cost_events ({cols}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))

    # --- reads -------------------------------------------------------------------------------------
    def findings_for_run(self, run_id: str) -> list[dict]:
        return [json.loads(r["body"]) for r in
                self.query("SELECT body FROM findings WHERE run_id=? ORDER BY created_at", (run_id,))]

    def insert_run_manifest(self, run_id: str, mode: str, cutoff: str, feed: str, adjustment: str,
                            manifest: dict) -> int:
        """The frozen input manifest of a run (contract C3): its pinned snapshot, mode and cutoff."""
        return self.execute("INSERT INTO run_manifests (run_id, mode, cutoff, feed, adjustment, manifest, created_at) "
                            "VALUES (?,?,?,?,?,?,?)", (run_id, mode, cutoff, feed, adjustment,
                                                       json.dumps(manifest, sort_keys=True, default=str), _now()))

    def run_manifest(self, run_id: str) -> dict | None:
        rows = self.query("SELECT * FROM run_manifests WHERE run_id=? ORDER BY manifest_id DESC LIMIT 1", (run_id,))
        if not rows:
            return None
        row = rows[0]
        return {**row, "manifest": json.loads(row["manifest"])}

    def latest_run(self, workflow: str | None = None) -> dict | None:
        sql = "SELECT * FROM workflow_runs"
        params: tuple = ()
        if workflow:
            sql += " WHERE workflow=?"
            params = (workflow,)
        rows = self.query(sql + " ORDER BY started_at DESC LIMIT 1", params)
        return rows[0] if rows else None
