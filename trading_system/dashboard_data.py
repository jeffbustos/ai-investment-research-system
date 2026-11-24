"""Read-only data access for the dashboard (presentation layer only, R17.2/R19.2). Never writes, never shows secrets."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import yaml

from .config import ConfigBundle, load_config
from .data.calendar import MarketCalendar
from .indicators import compute_frames
from .paths import project_root
from .registry import AgentRegistry
from .storage.market_store import MarketStore
from .storage.ops_db import OpsDB


@dataclass
class DashboardData:
    bundle: ConfigBundle
    registry: AgentRegistry
    db: OpsDB | None
    store: MarketStore
    calendar: MarketCalendar

    @classmethod
    def load(cls) -> "DashboardData":
        bundle = load_config()
        s = bundle.settings
        db_path = s.data_path("ops_db")
        db = OpsDB(db_path, read_only=True) if db_path.exists() else None
        return cls(bundle, AgentRegistry.load(), db, MarketStore(s.data_path("market_dir")), MarketCalendar())

    @property
    def ready(self) -> bool:
        return self.db is not None

    def q(self, sql: str, params: tuple = ()) -> pd.DataFrame:
        if not self.db:
            return pd.DataFrame()
        return pd.DataFrame(self.db.query(sql, params))

    # --- system ------------------------------------------------------------------------------------
    def latest_run(self) -> dict | None:
        return self.db.latest_run() if self.db else None

    def runs(self, limit: int = 50) -> pd.DataFrame:
        return self.q("SELECT run_id, workflow, status, mode, started_at, finished_at, error FROM workflow_runs "
                      "ORDER BY started_at DESC LIMIT ?", (limit,))

    def findings(self, run_id: str | None = None) -> list[dict]:
        if not self.db:
            return []
        if run_id:
            rows = self.db.query("SELECT body FROM findings WHERE run_id=? ORDER BY created_at", (run_id,))
        else:
            rows = self.db.query("SELECT body FROM findings ORDER BY created_at DESC LIMIT 500")
        return [json.loads(r["body"]) for r in rows]

    def tasks(self, run_id: str) -> pd.DataFrame:
        return self.q("SELECT task_id, agent_id, status, depth, created_at, started_at, finished_at, duration_ms, "
                      "error FROM tasks WHERE run_id=? ORDER BY created_at", (run_id,))

    def incidents(self, run_id: str | None = None) -> pd.DataFrame:
        if run_id:
            return self.q("SELECT symbol, source, check_name, severity, detail, detected_at FROM "
                          "data_quality_incidents WHERE run_id=? ORDER BY incident_id", (run_id,))
        return self.q("SELECT run_id, symbol, source, check_name, severity, detail, detected_at FROM "
                      "data_quality_incidents ORDER BY incident_id DESC LIMIT 500")

    def agent_stats(self) -> pd.DataFrame:
        base = pd.DataFrame([{"id": a.id, "role": a.name, "department": a.department.value,
                              "implementation": a.implementation.value, "ai_mode": a.ai_mode.value,
                              "status": a.status.value, "stage": a.stage} for a in self.registry])
        stats = self.q("SELECT agent_id AS id, COUNT(*) AS tasks, SUM(status='failed') AS failed, "
                       "SUM(status='succeeded') AS succeeded, SUM(status='skipped') AS skipped, "
                       "MAX(finished_at) AS last_task FROM tasks GROUP BY agent_id")
        costs = self.q("SELECT agent_id AS id, COALESCE(SUM(usd),0) AS ai_cost_usd FROM cost_events "
                       "WHERE category='ai_inference' GROUP BY agent_id")
        for extra in (stats, costs):
            if not extra.empty:
                base = base.merge(extra, on="id", how="left")
        return base

    def costs_report(self) -> dict:
        from .costs import CostTracker
        if not self.db:
            return {}
        return CostTracker(self.db, self.bundle.cost_register, self.bundle.ai_pricing,
                           self.bundle.settings.ai.monthly_budget_usd).monthly_report()

    def audit_ok(self) -> tuple[bool, int | None]:
        return self.db.verify_audit_chain() if self.db else (False, None)

    # --- market data --------------------------------------------------------------------------------
    def coverage(self) -> pd.DataFrame:
        return self.store.coverage()

    def frames(self, symbol: str):
        bars = self.store.load_bars(symbol)
        return compute_frames(bars, self.bundle.indicators, self.calendar) if not bars.empty else None

    # --- configuration ------------------------------------------------------------------------------
    def strategies(self) -> list[dict]:
        d = project_root() / "config" / "strategies"
        return [yaml.safe_load(p.read_text()) for p in sorted(d.glob("*.yaml"))]

    def provider_status(self) -> dict[str, bool]:
        """Booleans only: whether credentials exist. Values are never read into the UI."""
        def has(name: str) -> bool:
            return bool(os.environ.get(name))
        cfg = project_root() / "trader" / "config.json"
        try:
            sec = bool(json.loads(cfg.read_text()).get("sec_user_agent")) or has("SEC_USER_AGENT")
        except (OSError, json.JSONDecodeError):
            sec = has("SEC_USER_AGENT")
        return {"Anthropic API key": has("ANTHROPIC_API_KEY"), "Alpaca keys": has("ALPACA_API_KEY") and
                has("ALPACA_SECRET_KEY"), "SEC identity": sec, "FRED API key": has("FRED_API_KEY"),
                "TradingAgents installed": (project_root() / "vendor" / "TradingAgents" / ".venv").exists(),
                "STOP file present": (project_root() / "STOP").exists()}

    def config_text(self, name: str) -> str:
        from .logging_setup import redact
        path = project_root() / "config" / name
        return redact(path.read_text()) if path.is_file() else ""

    @staticmethod
    def stop_file() -> Path:
        return project_root() / "STOP"
