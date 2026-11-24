"""Structured communication schemas (R7, R9). Every inter-module exchange uses these models."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = "1.0"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=False)


class Department(str, Enum):
    EXECUTIVE = "executive_management"
    MARKET_INTELLIGENCE = "market_intelligence"
    QUANT_RESEARCH = "quantitative_research"
    INVESTMENT_RESEARCH = "investment_research"
    INVESTMENT_MANAGEMENT = "investment_management"
    RISK = "risk_management"
    TRADING_OPS = "trading_operations"
    PERFORMANCE = "performance_evaluation"
    VALIDATION = "independent_validation"
    DATA_INFRA = "data_and_infrastructure"
    GOVERNANCE = "governance"


class Implementation(str, Enum):
    AI = "ai"
    DETERMINISTIC = "deterministic"
    STATISTICAL = "statistical"
    HYBRID = "hybrid"


class AIMode(str, Enum):
    PRIMARY = "primary"
    ON_DEMAND = "on_demand"
    NONE = "none"


class ComponentStatus(str, Enum):
    PLANNED = "planned"
    IN_DEVELOPMENT = "in_development"
    IMPLEMENTED = "implemented"
    TESTED = "tested"
    VALIDATED = "validated"
    BLOCKED = "blocked"
    DEFERRED = "deferred"


class MessageType(str, Enum):
    TASK_ASSIGNMENT = "task_assignment"
    FINDING = "finding"
    DATA_QUALITY_INCIDENT = "data_quality_incident"
    ESCALATION = "escalation"
    STATUS_REPORT = "status_report"
    RESEARCH_BRIEF = "research_brief"
    TRADE_PROPOSAL = "trade_proposal"
    RISK_DECISION = "risk_decision"
    ORDER_INSTRUCTION = "order_instruction"
    EXECUTION_REPORT = "execution_report"
    POSITION_UPDATE = "position_update"
    PERFORMANCE_REPORT = "performance_report"
    VALIDATION_REPORT = "validation_report"
    APPROVAL_REQUEST = "approval_request"


class EvidenceKind(str, Enum):
    OBSERVED_FACT = "observed_fact"
    CALCULATED_METRIC = "calculated_metric"
    STATISTICAL_PREDICTION = "statistical_prediction"
    AI_INTERPRETATION = "ai_interpretation"
    UNVERIFIED_CLAIM = "unverified_claim"


class Direction(str, Enum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"
    MIXED = "mixed"
    NOT_APPLICABLE = "not_applicable"  # descriptive or deterministic outputs with no market view
    UNAVAILABLE = "unavailable"


class RecommendedAction(str, Enum):
    """Research-level actions. None of them is executable; orders exist only as risk-engine instructions."""

    NO_ACTION = "no_action"
    MONITOR = "monitor"
    RESEARCH_FURTHER = "research_further"
    CANDIDATE_FOR_PROPOSAL = "candidate_for_proposal"
    AVOID = "avoid"


class Availability(str, Enum):
    AVAILABLE = "available"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"


class SourceRef(Strict):
    name: str
    url: str | None = None
    retrieved_at: datetime | None = None
    published_at: datetime | None = None
    event_at: datetime | None = None
    untrusted: bool = True


class Evidence(Strict):
    kind: EvidenceKind
    statement: str
    metric_key: str | None = None
    value: float | int | str | None = None
    sources: list[SourceRef] = Field(default_factory=list)


class Finding(Strict):
    """Analytical output of any module (R7.1). Unavailable findings must say why and carry no direction."""

    schema_version: str = SCHEMA_VERSION
    finding_id: str = Field(default_factory=lambda: new_id("fnd"))
    agent_id: str
    task_id: str
    run_id: str | None = None
    opportunity_id: str | None = None
    symbol: str | None = None
    strategy_id: str | None = None
    analysis_ts: datetime = Field(default_factory=utcnow)
    data_freshness_ts: datetime | None = None
    sources: list[SourceRef] = Field(default_factory=list)
    market_regime: str | None = None
    timeframe: str | None = None
    direction: Direction = Direction.UNAVAILABLE
    summary: str = ""
    supporting_evidence: list[Evidence] = Field(default_factory=list)
    contradictory_evidence: list[Evidence] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    confidence_limitations: list[str] = Field(default_factory=list)
    statistical_evidence: list[Evidence] = Field(default_factory=list)
    estimated_risk: str | None = None
    invalidation_conditions: list[str] = Field(default_factory=list)
    recommended_action: RecommendedAction = RecommendedAction.NO_ACTION
    expires_at: datetime | None = None
    availability: Availability = Availability.AVAILABLE
    unavailable_reason: str | None = None
    metrics: dict[str, float | int | str | bool | None] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _consistency(self) -> "Finding":
        if self.availability == Availability.UNAVAILABLE:
            if not self.unavailable_reason:
                raise ValueError("unavailable findings must state a reason")
            if self.direction != Direction.UNAVAILABLE:
                raise ValueError("unavailable findings cannot carry a direction")
            if self.recommended_action not in (RecommendedAction.NO_ACTION, RecommendedAction.MONITOR):
                raise ValueError("unavailable findings cannot recommend research or proposals")
        return self

    def is_actionable(self, now: datetime | None = None) -> bool:
        """Eligible for downstream decisions only if available and not expired (R7.3)."""
        now = now or utcnow()
        if self.availability == Availability.UNAVAILABLE:
            return False
        return self.expires_at is not None and self.expires_at > now


def unavailable_finding(agent_id: str, task_id: str, reason: str, **kw: Any) -> Finding:
    return Finding(agent_id=agent_id, task_id=task_id, availability=Availability.UNAVAILABLE,
                   unavailable_reason=reason, direction=Direction.UNAVAILABLE,
                   recommended_action=RecommendedAction.NO_ACTION, **kw)


class Envelope(Strict):
    """Message envelope routed by the orchestrator (R7). Payload is validated per message type upstream."""

    schema_version: str = SCHEMA_VERSION
    message_id: str = Field(default_factory=lambda: new_id("msg"))
    message_type: MessageType
    sender: str
    recipients: list[str]
    run_id: str | None = None
    task_id: str | None = None
    opportunity_id: str | None = None
    symbol: str | None = None
    strategy_id: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class EstimateStatus(str, Enum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    UNVALIDATED = "unvalidated"


class Estimate(Strict):
    """A number that may legitimately be unknown. Missing estimates are never manufactured (R9.1)."""

    value: float | None = None
    status: EstimateStatus = EstimateStatus.UNAVAILABLE
    note: str | None = None

    @model_validator(mode="after")
    def _check(self) -> "Estimate":
        if self.status == EstimateStatus.AVAILABLE and self.value is None:
            raise ValueError("available estimates need a value")
        if self.status == EstimateStatus.UNAVAILABLE and self.value is not None:
            raise ValueError("unavailable estimates must not carry a value")
        return self


class ProposalState(str, Enum):
    DRAFT = "draft"
    APPROVED = "approved"
    REJECTED = "rejected"
    DEFERRED = "deferred"
    EXPIRED = "expired"
    CANCELED = "canceled"


class TradeProposal(Strict):
    """Trade proposal schema (R9, used from Stage 4)."""

    schema_version: str = SCHEMA_VERSION
    trade_id: str = Field(default_factory=lambda: new_id("trd"))
    symbol: str
    strategy_id: str
    strategy_version: str
    direction: Literal["long", "short"]
    current_price: float
    market_regime: str | None = None
    catalyst: str | None = None
    entry_trigger: str
    entry_price: Estimate = Field(default_factory=Estimate)
    entry_range_low: Estimate = Field(default_factory=Estimate)
    entry_range_high: Estimate = Field(default_factory=Estimate)
    stop_or_invalidation: str
    profit_taking: str
    position_size: Estimate = Field(default_factory=Estimate)
    capital_allocation: Estimate = Field(default_factory=Estimate)
    max_planned_loss: Estimate = Field(default_factory=Estimate)
    expected_holding_period: str | None = None
    est_transaction_costs: Estimate = Field(default_factory=Estimate)
    est_slippage: Estimate = Field(default_factory=Estimate)
    expected_return: Estimate = Field(default_factory=Estimate)
    expectancy: Estimate = Field(default_factory=Estimate)
    reward_to_risk: Estimate = Field(default_factory=Estimate)
    historical_sample_size: int | None = None
    statistical_uncertainty: str | None = None
    supporting_evidence: list[Evidence] = Field(default_factory=list)
    contradictory_evidence: list[Evidence] = Field(default_factory=list)
    bull_finding_ids: list[str] = Field(default_factory=list)
    bear_finding_ids: list[str] = Field(default_factory=list)
    pm_reasoning: str = ""
    risk_decision_id: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime
    sources: list[SourceRef] = Field(default_factory=list)
    state: ProposalState = ProposalState.DRAFT

    def is_executable_candidate(self, now: datetime | None = None) -> bool:
        now = now or utcnow()
        return self.state == ProposalState.APPROVED and self.expires_at > now and self.risk_decision_id is not None


class RiskCheck(Strict):
    name: str
    passed: bool
    detail: str = ""


class RiskDecision(Strict):
    decision_id: str = Field(default_factory=lambda: new_id("rsk"))
    trade_id: str
    decision: Literal["approved", "rejected", "deferred"]
    checks: list[RiskCheck]
    engine_version: str
    decided_at: datetime = Field(default_factory=utcnow)


class OrderInstruction(Strict):
    """Only the risk engine (16) may issue these, and only for paper or simulated execution (ADR-010)."""

    instruction_id: str = Field(default_factory=lambda: new_id("ord"))
    trade_id: str
    risk_decision_id: str
    symbol: str
    side: Literal["buy", "sell"]
    qty: float | None = None
    notional: float | None = None
    order_type: Literal["market", "limit", "stop", "stop_limit"]
    limit_price: float | None = None
    stop_price: float | None = None
    time_in_force: Literal["day", "gtc", "ioc", "fok"] = "day"
    client_order_id: str
    mode: Literal["paper", "simulated"]
    created_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime

    @model_validator(mode="after")
    def _size(self) -> "OrderInstruction":
        if (self.qty is None) == (self.notional is None):
            raise ValueError("exactly one of qty or notional is required")
        return self
