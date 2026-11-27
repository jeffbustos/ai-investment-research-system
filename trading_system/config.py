"""Configuration loading and validation (R19, R25.4). All parameters come from config/*.yaml."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, model_validator

from .paths import config_dir, project_root


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SystemSettings(_Strict):
    name: str
    timezone: str = "America/New_York"
    mode: Literal["research", "backtest", "paper", "live"] = "research"
    live_trading_enabled: bool = False

    @model_validator(mode="after")
    def _no_live(self) -> "SystemSettings":
        if self.mode == "live" or self.live_trading_enabled:
            raise ValueError("live trading is disabled in this build (ADR-004); it requires explicit owner "
                             "approval and a Stage 7 review")
        return self


class PathSettings(_Strict):
    data_root: str = "data"
    ops_db: str = "ops.sqlite"
    market_dir: str = "market"
    market_db: str = "market.duckdb"
    logs_dir: str = "logs"
    skills_state_dir: str = "skills"


class ProviderSettings(_Strict):
    api_key_env: str | None = None
    quick_model: str | None = None
    deep_model: str | None = None
    quick_effort: str | None = None
    deep_effort: str | None = None
    refusal_fallback: bool = False
    launcher: str | None = None
    reports_dir: str | None = None
    timeout_seconds: int | None = None


class AISettings(_Strict):
    default_provider: Literal["offline", "anthropic"] = "offline"
    monthly_budget_usd: float = 15.0
    providers: dict[str, ProviderSettings] = {}


class DataSettings(_Strict):
    research_provider: str = "alpaca_sip"          # CLI, workflow and dashboard default (C1, ADR-029)
    research_adjustment: str = "raw"               # raw prices; cross-session comparisons use the C3 split basis
    preliminary_intraday_provider: str = "yahoo"
    validation_provider: str = "alpaca_sip"
    execution_provider: str = "alpaca_sip"
    # Data newer than this is refused on the current plan (free plan: SIP is 15 minutes delayed). Requests end
    # before now - delay - margin; a delayed feed's freshness threshold adds the delay (C3).
    feed_delay_seconds: dict[str, int] = {"sip": 900, "iex": 0, "yahoo": 0, "synthetic": 0}
    request_margin_seconds: int = 60
    research_lookback_days: int = 35               # calendar days a research run ingests and pins (~24 sessions)
    backfill_start: str = "2021-11-01"             # five years first (ADR-031); 2016 later
    stale_after_seconds: int = 180                 # real-time feeds; the tolerance on top of a feed's delay
    min_regular_session_coverage: float = 0.98
    max_one_minute_move_pct: float = 10.0

    def delay_for(self, feed: str) -> int:
        return int(self.feed_delay_seconds.get(feed, 0))


class OrchestrationSettings(_Strict):
    max_task_depth: int = 3
    max_tasks_per_run: int = 200
    max_messages_per_run: int = 2000
    max_task_seconds: int = 900
    research_parallelism: int = 4


class Settings(_Strict):
    config_version: int
    system: SystemSettings
    paths: PathSettings
    schedule: dict[str, list[str] | str]
    ai: AISettings
    data: DataSettings
    orchestration: OrchestrationSettings

    def data_root(self) -> Path:
        env = os.environ.get("TS_DATA_ROOT")
        root = Path(env) if env else project_root() / self.paths.data_root
        return root.resolve()

    def data_path(self, key: str) -> Path:
        return self.data_root() / getattr(self.paths, key)


class RiskLimit(_Strict):
    value: float | int | str | bool | None = None
    unit: str | None = None
    approved: bool = False
    note: str | None = None


class RiskConfig(_Strict):
    config_version: int
    account: dict[str, Any]
    limits: dict[str, RiskLimit]

    def pending(self) -> list[str]:
        return sorted(k for k, v in self.limits.items() if not v.approved or v.value is None)

    def value(self, key: str) -> Any:
        limit = self.limits[key]
        if not limit.approved or limit.value is None:
            raise KeyError(f"risk limit {key!r} is pending owner approval")
        return limit.value


class EMAConfig(_Strict):
    fast: int
    intermediate: int
    slow: int
    provisional: list[str] = []
    intermediate_candidates: list[int] = []
    slow_candidates: list[int] = []

    @model_validator(mode="after")
    def _order(self) -> "EMAConfig":
        if not (0 < self.fast < self.intermediate < self.slow):
            raise ValueError("EMA periods must satisfy 0 < fast < intermediate < slow")
        return self


class IndicatorConfig(_Strict):
    config_version: int
    ema: EMAConfig
    rsi_period: int = 14
    atr_period: int = 14
    vwap_anchor: Literal["regular", "extended"] = "regular"
    vwap_band_multipliers: list[float] = [1.0, 2.0]
    rvol_lookback_sessions: int = 20
    rvol_min_sessions: int = 5
    opening_range_minutes: list[int] = [5, 15, 30]
    include_extended_in_indicators: bool = False
    timeframes: dict[str, str] = {}


class UniverseConfig(_Strict):
    config_version: int
    name: str
    symbols: list[str]
    benchmarks: list[str] = []


class DataSource(_Strict):
    id: str
    name: str
    provides: list[str]
    tiers: list[Literal["test_only", "preliminary", "validation", "execution"]]
    coverage: str
    latency: str
    completeness: str
    licensing: str
    history: str
    cost_usd_month: float | int | str
    status: str
    limitations: str


class DataSourceRegistry(_Strict):
    config_version: int
    sources: list[DataSource]

    def get(self, source_id: str) -> DataSource:
        for s in self.sources:
            if s.id == source_id:
                return s
        raise KeyError(source_id)


class CostItem(_Strict):
    name: str
    category: Literal["ai_inference", "market_data", "historical_data", "infrastructure", "brokerage",
                      "storage_monitoring"]
    usd_month: float
    status: str
    approved: bool
    note: str | None = None


class CostRegister(_Strict):
    config_version: int
    recurring: list[CostItem]
    one_off: list[CostItem] = []


class ModelPrice(_Strict):
    input: float
    output: float
    note: str | None = None


class AIPricing(_Strict):
    config_version: int
    models: dict[str, ModelPrice]


def load_yaml(path: Path) -> Any:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def fingerprint(obj: Any) -> str:
    """SHA-256 of canonical JSON, used for configuration version records."""
    if isinstance(obj, BaseModel):
        obj = obj.model_dump(mode="json")
    blob = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


@dataclass
class ConfigBundle:
    settings: Settings
    risk: RiskConfig
    indicators: IndicatorConfig
    universe: UniverseConfig
    data_sources: DataSourceRegistry
    cost_register: CostRegister
    ai_pricing: AIPricing
    root: Path = field(default_factory=project_root)

    def fingerprints(self) -> dict[str, tuple[int, str]]:
        parts = {"settings": self.settings, "risk": self.risk, "indicators": self.indicators,
                 "universe": self.universe, "data_sources": self.data_sources,
                 "cost_register": self.cost_register, "ai_pricing": self.ai_pricing}
        return {k: (v.config_version, fingerprint(v)) for k, v in parts.items()}


def load_config(cfg_dir: Path | None = None) -> ConfigBundle:
    d = cfg_dir or config_dir()
    return ConfigBundle(
        settings=Settings.model_validate(load_yaml(d / "settings.yaml")),
        risk=RiskConfig.model_validate(load_yaml(d / "risk.yaml")),
        indicators=IndicatorConfig.model_validate(load_yaml(d / "indicators.yaml")),
        universe=UniverseConfig.model_validate(load_yaml(d / "universe.yaml")),
        data_sources=DataSourceRegistry.model_validate(load_yaml(d / "data_sources.yaml")),
        cost_register=CostRegister.model_validate(load_yaml(d / "cost_register.yaml")),
        ai_pricing=AIPricing.model_validate(load_yaml(d / "ai_pricing.yaml")),
    )
