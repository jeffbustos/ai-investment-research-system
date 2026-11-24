"""Agent registry and permission enforcement (R5, R6, R7.3, ADR-006, ADR-010)."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

from pydantic import BaseModel, ConfigDict, Field

from .config import fingerprint, load_yaml
from .paths import config_dir, project_root
from .schemas import AIMode, ComponentStatus, Department, Implementation, MessageType

HUMAN = "human"
ORCHESTRATOR = "01"
EXPECTED_IDS = [f"{i:02d}" for i in range(1, 24)]
PRIMARY_AI = {"01", "02", "03", "04", "05", "11"}
MUST_BE_NON_AI = {"07", "08", "09", "10", "12", "16", "17", "18", "21", "22", "23"}
ORDER_ISSUER = "16"
ORDER_EXECUTOR = "17"


class RegistryError(ValueError):
    pass


class PermissionDenied(PermissionError):
    pass


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Budget(_Strict):
    max_calls_per_day: int = 0
    max_usd_per_day: float = 0.0
    max_seconds_per_task: int = 120
    model_tier: str = "none"


class Communication(_Strict):
    may_send: list[MessageType]
    may_message: list[str]


class MemoryAccess(_Strict):
    read: list[str]
    write: list[str]


class AgentDefinition(_Strict):
    """All fields required by the specification (§7) plus governance flags and status."""

    id: str
    name: str
    department: Department
    role: str
    objective: str
    responsibilities: list[str]
    limitations: list[str]
    reports_to: str
    implementation: Implementation
    ai_mode: AIMode
    prompt_file: str | None
    authorized_tools: list[str]
    authorized_data_sources: list[str]
    required_inputs: list[str]
    expected_outputs: list[str]
    output_schema: str
    operating_frequency: str
    activation_triggers: list[str]
    computational_budget: Budget
    communication: Communication
    confidence_method: str
    escalation_conditions: list[str]
    failure_handling: str
    logging: str
    performance_criteria: list[str]
    memory_access: MemoryAccess
    config_version: int
    can_execute_orders: bool = False
    can_modify_risk_limits: bool = False
    can_activate_live_trading: bool = False
    can_expand_permissions: bool = False
    reuses: list[str] = Field(default_factory=list)
    status: ComponentStatus
    status_note: str = ""
    stage: int
    source_file: str = ""

    def prompt_text(self, root: Path | None = None) -> str | None:
        if not self.prompt_file:
            return None
        root = root or project_root()
        shared = (root / "prompts" / "_shared.md").read_text(encoding="utf-8")
        own = (root / self.prompt_file).read_text(encoding="utf-8")
        return f"{shared.strip()}\n\n{own.strip()}\n"

    def fingerprint(self) -> str:
        return fingerprint(self.model_dump(mode="json", exclude={"source_file"}))


def _merge(defaults: dict, override: dict) -> dict:
    merged = dict(defaults)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = {**merged[key], **value}
        else:
            merged[key] = value
    return merged


def validate_agents(agents: dict[str, AgentDefinition], root: Path | None = None) -> list[str]:
    root = root or project_root()
    problems: list[str] = []
    ids = sorted(agents)
    if ids != EXPECTED_IDS:
        problems.append(f"expected roles 01-23, found {ids}")
    for a in agents.values():
        if a.reports_to != HUMAN and a.reports_to not in agents:
            problems.append(f"{a.id}: reports_to {a.reports_to!r} is not a role or 'human'")
        if a.reports_to == a.id:
            problems.append(f"{a.id}: cannot report to itself")
        if a.can_modify_risk_limits or a.can_activate_live_trading or a.can_expand_permissions:
            problems.append(f"{a.id}: no role may modify risk limits, activate live trading or expand permissions")
        if a.can_execute_orders and a.id != ORDER_EXECUTOR:
            problems.append(f"{a.id}: only role {ORDER_EXECUTOR} may execute orders")
        if MessageType.ORDER_INSTRUCTION in a.communication.may_send and a.id != ORDER_ISSUER:
            problems.append(f"{a.id}: only the risk engine ({ORDER_ISSUER}) may issue order instructions")
        if a.id in MUST_BE_NON_AI and (a.implementation in (Implementation.AI, Implementation.HYBRID)
                                       or a.ai_mode != AIMode.NONE):
            problems.append(f"{a.id}: must be deterministic or statistical")
        if (a.id in PRIMARY_AI) != (a.ai_mode == AIMode.PRIMARY):
            problems.append(f"{a.id}: primary AI set must be exactly {sorted(PRIMARY_AI)}")
        if a.ai_mode != AIMode.NONE:
            if not a.prompt_file:
                problems.append(f"{a.id}: AI-enabled roles need a prompt_file")
            elif not (root / a.prompt_file).is_file():
                problems.append(f"{a.id}: prompt file {a.prompt_file} not found")
        for target in a.communication.may_message:
            if target not in ("*", HUMAN) and target not in agents:
                problems.append(f"{a.id}: may_message target {target!r} unknown")
    risk = agents.get(ORDER_ISSUER)
    if risk and risk.implementation != Implementation.DETERMINISTIC:
        problems.append("16: the risk engine must be deterministic")
    return problems


class AgentRegistry:
    def __init__(self, agents: dict[str, AgentDefinition], root: Path | None = None):
        self.root = root or project_root()
        problems = validate_agents(agents, self.root)
        if problems:
            raise RegistryError("; ".join(problems))
        self._agents = agents

    @classmethod
    def load(cls, cfg_dir: Path | None = None) -> "AgentRegistry":
        d = (cfg_dir or config_dir()) / "agents"
        defaults = load_yaml(d / "_defaults.yaml")
        agents: dict[str, AgentDefinition] = {}
        for path in sorted(d.glob("[0-9][0-9]_*.yaml")):
            data = _merge(defaults, load_yaml(path) or {})
            data["source_file"] = str(path.relative_to(d.parent.parent))
            agent = AgentDefinition.model_validate(data)
            if agent.id in agents:
                raise RegistryError(f"duplicate role id {agent.id}")
            agents[agent.id] = agent
        return cls(agents)

    def __iter__(self) -> Iterator[AgentDefinition]:
        return iter(self._agents[k] for k in sorted(self._agents))

    def __len__(self) -> int:
        return len(self._agents)

    def get(self, agent_id: str) -> AgentDefinition:
        try:
            return self._agents[agent_id]
        except KeyError:
            raise KeyError(f"unknown role {agent_id!r}") from None

    def by_ai_mode(self, mode: AIMode) -> list[AgentDefinition]:
        return [a for a in self if a.ai_mode == mode]

    # --- permission checks -------------------------------------------------------------
    def check_send(self, sender: str, message_type: MessageType | str, recipients: list[str]) -> None:
        """Raise PermissionDenied unless the sender may send this message type to every recipient."""
        mtype = MessageType(message_type)
        if sender == HUMAN:
            return
        agent = self.get(sender)
        if mtype not in agent.communication.may_send:
            raise PermissionDenied(f"role {sender} may not send {mtype.value}")
        if mtype == MessageType.ORDER_INSTRUCTION and sender != ORDER_ISSUER:
            raise PermissionDenied("only the risk engine may issue order instructions")
        allowed = set(agent.communication.may_message)
        for r in recipients:
            if "*" in allowed and r != HUMAN:
                continue
            if r not in allowed:
                raise PermissionDenied(f"role {sender} may not message {r}")
            if mtype == MessageType.ORDER_INSTRUCTION and r != ORDER_EXECUTOR:
                raise PermissionDenied("order instructions may only go to the execution role")

    def check_tool(self, agent_id: str, tool: str) -> None:
        entries = [t.split(" ")[0] for t in self.get(agent_id).authorized_tools]
        if not any(tool == e or tool.startswith(e + ".") for e in entries):
            raise PermissionDenied(f"role {agent_id} is not authorized to use {tool}")

    def check_memory(self, agent_id: str, scope: str, write: bool = False) -> None:
        access = self.get(agent_id).memory_access
        allowed = access.write if write else access.read
        if scope not in allowed:
            verb = "write" if write else "read"
            raise PermissionDenied(f"role {agent_id} may not {verb} {scope}")
