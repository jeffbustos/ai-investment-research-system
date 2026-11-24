"""Composition root: builds the configured system from config/ and the environment."""

from __future__ import annotations

from dataclasses import dataclass
from logging import Logger
from pathlib import Path

from dotenv import load_dotenv

from .agents.adapters.trader_skills import TraderSkillsAdapter
from .agents.adapters.tradingagents_adapter import TradingAgentsAdapter
from .agents.llm import LLMProvider, make_provider
from .agents.modules import default_modules
from .config import ConfigBundle, load_config
from .costs import CostTracker
from .data.calendar import MarketCalendar
from .logging_setup import setup_logging
from .orchestration.orchestrator import Orchestrator
from .paths import project_root
from .registry import AgentRegistry
from .storage.market_store import MarketStore
from .storage.ops_db import OpsDB


@dataclass
class System:
    bundle: ConfigBundle
    registry: AgentRegistry
    db: OpsDB
    costs: CostTracker
    store: MarketStore
    calendar: MarketCalendar
    llm: LLMProvider
    orchestrator: Orchestrator
    logger: Logger

    @property
    def services(self) -> dict:
        return self.orchestrator.services


def build_system(llm: LLMProvider | None = None, services: dict | None = None, modules: dict | None = None,
                 console_logs: bool = False) -> System:
    root = project_root()
    import os
    if not os.environ.get("TS_SKIP_DOTENV"):
        load_dotenv(root / ".env", override=False)  # secrets stay in the environment, never in config files
    bundle = load_config()
    registry = AgentRegistry.load()
    s = bundle.settings
    logger = setup_logging(s.data_path("logs_dir"), console=console_logs)
    db = OpsDB(s.data_path("ops_db"))
    db.init_schema()
    costs = CostTracker(db, bundle.cost_register, bundle.ai_pricing, s.ai.monthly_budget_usd)
    store = MarketStore(s.data_path("market_dir"), s.data_path("market_db"))
    calendar = MarketCalendar()
    llm = llm or make_provider(s.ai.default_provider, s.ai.providers, bundle.ai_pricing)
    ta = s.ai.providers.get("tradingagents")
    default_services = {
        "llm": llm,
        "trader_skills": TraderSkillsAdapter(project_root=root, state_dir=s.data_path("skills_state_dir")),
        "tradingagents": TradingAgentsAdapter(
            launcher=root / (ta.launcher if ta and ta.launcher else "bin/tradingagents"),
            reports_dir=root / (ta.reports_dir if ta and ta.reports_dir else "data/tradingagents/logs/reports"),
            project_root=root, timeout=float(ta.timeout_seconds or 900) if ta else 900.0),
    }
    default_services.update(services or {})
    orch = Orchestrator(bundle, registry, db, costs, store, calendar, default_services, modules or default_modules(),
                        logger)
    return System(bundle, registry, db, costs, store, calendar, llm, orch, logger)


def initialize(system: System) -> dict:
    """Register all roles and record configuration versions (configuration change log, R25.2)."""
    for agent in system.registry:
        system.db.upsert_agent(agent)
    changed = []
    for kind, (version, sha) in system.bundle.fingerprints().items():
        content = getattr(system.bundle, kind).model_dump(mode="json")
        if system.db.record_config_version(kind, version, sha, content):
            changed.append(kind)
    agents_sha = {a.id: a.fingerprint() for a in system.registry}
    from .config import fingerprint
    if system.db.record_config_version("agents", 1, fingerprint(agents_sha), agents_sha):
        changed.append("agents")
    system.db.audit("system", "initialized", "system", None, {"config_changed": changed})
    return {"agents": len(system.registry), "config_changed": changed,
            "ops_db": str(system.bundle.settings.data_path("ops_db"))}


def data_root() -> Path:
    return load_config().settings.data_root()
