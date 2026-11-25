"""Configuration validation, the 23-role registry and permission boundaries (AC 1.1, 1.4)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from trading_system.config import SystemSettings, fingerprint, load_config
from trading_system.registry import (EXPECTED_IDS, AgentRegistry, PermissionDenied, RegistryError,
                                     validate_agents)
from trading_system.schemas import AIMode, Implementation, MessageType

SPEC_FIELDS = ["id", "name", "department", "role", "objective", "responsibilities", "limitations", "reports_to",
               "authorized_tools", "authorized_data_sources", "required_inputs", "expected_outputs", "output_schema",
               "operating_frequency", "activation_triggers", "computational_budget", "communication",
               "confidence_method", "escalation_conditions", "failure_handling", "logging", "performance_criteria",
               "memory_access", "config_version"]


@pytest.fixture(scope="module")
def reg() -> AgentRegistry:
    return AgentRegistry.load()


def test_config_loads_and_is_stable():
    a, b = load_config(), load_config()
    assert a.fingerprints() == b.fingerprints()
    assert a.settings.system.mode == "research" and not a.settings.system.live_trading_enabled


@pytest.mark.parametrize("data", [{"name": "x", "mode": "live"}, {"name": "x", "live_trading_enabled": True}])
def test_live_trading_is_rejected(data):
    with pytest.raises(ValidationError, match="live trading is disabled"):
        SystemSettings.model_validate(data)


def test_pending_risk_limits_cannot_be_read_as_values(bundle):
    assert "max_weekly_loss_pct" in bundle.risk.pending()
    with pytest.raises(KeyError, match="pending owner approval"):
        bundle.risk.value("max_weekly_loss_pct")
    assert bundle.risk.value("max_risk_per_trade_pct") == 1.0      # provisional owner value (ADR-033)


def test_ema_periods_are_configured_not_hardcoded(bundle):
    assert bundle.indicators.ema.fast == 8
    assert set(bundle.indicators.ema.provisional) == {"intermediate", "slow"}


def test_fingerprint_changes_with_content():
    assert fingerprint({"a": 1}) != fingerprint({"a": 2})
    assert fingerprint({"a": 1, "b": 2}) == fingerprint({"b": 2, "a": 1})


def test_all_23_roles_with_every_spec_field(reg):
    assert [a.id for a in reg] == EXPECTED_IDS
    for a in reg:
        dumped = a.model_dump()
        for field in SPEC_FIELDS:
            assert dumped.get(field) not in (None, "", []) or field in ("authorized_tools", "authorized_data_sources",
                                                                        "required_inputs"), (a.id, field)


def test_ai_split_matches_decision(reg):
    assert {a.id for a in reg.by_ai_mode(AIMode.PRIMARY)} == {"01", "02", "03", "04", "05", "11"}
    assert {a.id for a in reg.by_ai_mode(AIMode.ON_DEMAND)} == {"06", "13", "14", "15", "19", "20"}
    for rid in ("08", "09", "16", "17", "18", "21", "22"):
        assert reg.get(rid).implementation == Implementation.DETERMINISTIC
    for a in reg:
        if a.ai_mode != AIMode.NONE:
            assert a.prompt_text() and "untrusted_document" in a.prompt_text()


def test_governance_flags(reg):
    assert [a.id for a in reg if a.can_execute_orders] == ["17"]
    assert not any(a.can_modify_risk_limits or a.can_activate_live_trading or a.can_expand_permissions for a in reg)
    assert [a.id for a in reg if MessageType.ORDER_INSTRUCTION in a.communication.may_send] == ["16"]


def test_validation_catches_violations(reg):
    agents = {a.id: a for a in reg}
    bad = agents["03"].model_copy(update={"can_execute_orders": True})
    problems = validate_agents({**agents, "03": bad})
    assert any("only role 17 may execute" in p for p in problems)
    bad = agents["01"].model_copy(update={"can_activate_live_trading": True})
    assert any("activate live trading" in p for p in validate_agents({**agents, "01": bad}))
    missing = {k: v for k, v in agents.items() if k != "23"}
    with pytest.raises(RegistryError):
        AgentRegistry(missing)


def test_ai_roles_cannot_issue_orders(reg):
    for rid in ("01", "02", "03", "11", "13", "14", "15"):
        with pytest.raises(PermissionDenied):
            reg.check_send(rid, MessageType.ORDER_INSTRUCTION, ["17"])
    reg.check_send("16", MessageType.ORDER_INSTRUCTION, ["17"])  # only path that exists
    with pytest.raises(PermissionDenied):
        reg.check_send("16", MessageType.ORDER_INSTRUCTION, ["18"])


def test_no_uncontrolled_agent_to_agent_messages(reg):
    with pytest.raises(PermissionDenied):
        reg.check_send("03", MessageType.FINDING, ["02"])        # research roles talk only to the orchestrator
    with pytest.raises(PermissionDenied):
        reg.check_send("09", MessageType.TRADE_PROPOSAL, ["16"])  # only PM/position manager propose
    reg.check_send("03", MessageType.FINDING, ["01"])


def test_tool_and_memory_permissions(reg):
    reg.check_tool("03", "trader_skills.news")
    with pytest.raises(PermissionDenied):
        reg.check_tool("03", "broker_adapter")
    reg.check_memory("21", "incidents", write=True)
    with pytest.raises(PermissionDenied):
        reg.check_memory("03", "risk_decisions", write=True)
