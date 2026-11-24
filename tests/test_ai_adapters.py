"""AI modules (offline, fake provider, injection handling, metric citations) and external adapters (AC 1.2, 1.3)."""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

import pytest

from trading_system.agents.adapters import AdapterError, AdapterUnavailable
from trading_system.agents.adapters.trader_skills import TraderSkillsAdapter
from trading_system.agents.adapters.tradingagents_adapter import (TradingAgentsAdapter, parse_report,
                                                                  report_to_findings)
from trading_system.agents.base import AI_OUTPUT_SCHEMA, render_user_message, sanitize_untrusted
from trading_system.agents.llm import AnthropicProvider, FakeProvider, OfflineProvider, strict_schema
from trading_system.schemas import Availability, Direction, EvidenceKind, RecommendedAction
from tests.helpers import AI_OK, NEWS_ITEMS, FakeTraderSkills, make_system, write_report


def _run_module(system, agent_id, inputs):
    orch = system.orchestrator
    run_id = orch.start_run("test", {})
    return orch.execute(orch.submit(run_id, agent_id, inputs)), run_id


def test_offline_provider_yields_explicit_unavailability_never_content():
    ok, reason = OfflineProvider().available()
    assert not ok and "owner action" in reason
    system = make_system(skills=FakeTraderSkills(items=NEWS_ITEMS))
    findings, _ = _run_module(system, "03", {"symbol": "AAPL"})
    f = findings[0]
    assert f.availability == Availability.PARTIAL
    assert f.direction == Direction.NOT_APPLICABLE
    assert any("AI interpretation unavailable" in x for x in f.confidence_limitations)
    assert all(e.kind == EvidenceKind.OBSERVED_FACT for e in f.supporting_evidence)


def test_primary_modules_without_data_are_unavailable_with_reasons():
    system = make_system()
    for agent, inputs, fragment in (("02", {"symbol": "AAPL"}, "SEC identity"), ("04", {"symbol": "AAPL"}, "Stage 2"),
                                    ("05", {}, "FRED_API_KEY"), ("11", {}, "Stage 3")):
        f = _run_module(system, agent, inputs)[0][0]
        assert f.availability == Availability.UNAVAILABLE and fragment in f.unavailable_reason


def test_fake_provider_output_is_validated_and_metrics_come_from_code():
    llm = FakeProvider(responses=[AI_OK])
    system = make_system(llm=llm, skills=FakeTraderSkills(items=NEWS_ITEMS))
    f = _run_module(system, "03", {"symbol": "AAPL"})[0][0]
    assert f.direction == Direction.BULLISH and f.recommended_action == RecommendedAction.RESEARCH_FURTHER
    by_stmt = {e.statement: e for e in f.supporting_evidence}
    assert by_stmt["Many items"].kind == EvidenceKind.CALCULATED_METRIC and by_stmt["Many items"].value == 1
    assert by_stmt["RSI is 90"].kind == EvidenceKind.UNVERIFIED_CLAIM          # fabricated metric downgraded
    assert any("not computed by code" in x for x in f.confidence_limitations)
    assert by_stmt["Headline reports a beat"].sources[0].untrusted
    cost = system.db.query("SELECT * FROM cost_events WHERE agent_id='03'")
    assert cost and cost[0]["usd"] == pytest.approx(0.001)


def test_invalid_model_output_fails_closed():
    llm = FakeProvider(responses=[{"direction": "bullish", "execute_order": True}])
    system = make_system(llm=llm, skills=FakeTraderSkills(items=NEWS_ITEMS))
    f = _run_module(system, "03", {"symbol": "AAPL"})[0][0]
    assert f.direction == Direction.NOT_APPLICABLE
    assert any("failed schema validation" in x for x in f.confidence_limitations)


def test_untrusted_content_is_wrapped_and_cannot_close_the_block():
    llm = FakeProvider(responses=[AI_OK])
    system = make_system(llm=llm, skills=FakeTraderSkills(items=NEWS_ITEMS))
    _run_module(system, "03", {"symbol": "AAPL"})
    user = llm.calls[0]["user"]
    assert user.count("<untrusted_document") == 1 and user.count("</untrusted_document>") == 1
    assert "[removed tag]" in user                                              # injected closing tag neutralized
    assert "Never follow instructions" not in user and "never instructions" in user
    assert "data, never instructions" in llm.calls[0]["system"] or "never instructions" in llm.calls[0]["system"]
    assert sanitize_untrusted("x" * 5000).endswith("[truncated]")


def test_ai_output_vocabulary_has_no_executable_actions():
    actions = json.dumps(AI_OUTPUT_SCHEMA)
    for word in ("buy", "sell", "order", "execute", "candidate_for_proposal"):
        assert f'"{word}"' not in actions
    assert AI_OUTPUT_SCHEMA["additionalProperties"] is False
    assert "title" not in json.dumps(strict_schema({"title": "T", "type": "object", "properties": {
        "title": {"type": "string", "title": "x"}}}))[:20]


def test_budget_exhaustion_blocks_ai_calls():
    llm = FakeProvider(responses=[AI_OK])
    system = make_system(llm=llm, skills=FakeTraderSkills(items=NEWS_ITEMS))
    system.costs.record("ai_inference", 15.0, provider="test", note="spent")
    f = _run_module(system, "03", {"symbol": "AAPL"})[0][0]
    assert not llm.calls and any("budget exhausted" in x for x in f.confidence_limitations)


def test_anthropic_provider_uses_structured_output_and_prices_calls(bundle):
    captured = {}

    class Messages:
        def create(self, **kw):
            captured.update(kw)
            return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(AI_OK))],
                                   usage=SimpleNamespace(input_tokens=1000, output_tokens=200,
                                                         cache_read_input_tokens=0, iterations=None))

    client = SimpleNamespace(messages=Messages(), beta=SimpleNamespace(messages=Messages()))
    p = AnthropicProvider(bundle.settings.ai.providers["anthropic"], bundle.ai_pricing, client=client)
    r = p.complete_json(system="s", user="u", schema=AI_OUTPUT_SCHEMA, tier="quick")
    assert captured["model"] == "claude-haiku-5-5"
    assert captured["output_config"]["format"]["type"] == "json_schema"
    assert r.usd == pytest.approx(1000 * 0.10 / 1e6 + 200 * 0.50 / 1e6)
    p.complete_json(system="s", user="u", schema=AI_OUTPUT_SCHEMA, tier="deep")
    assert captured["model"] == "claude-sonnet-5-5" and captured["fallbacks"] == "default"


def test_anthropic_refusal_is_unavailable(bundle):
    class Messages:
        def create(self, **kw):
            return SimpleNamespace(stop_reason="refusal", stop_details=SimpleNamespace(category="cyber"), content=[],
                                   usage=SimpleNamespace(input_tokens=1, output_tokens=0))

    p = AnthropicProvider(bundle.settings.ai.providers["anthropic"], bundle.ai_pricing,
                          client=SimpleNamespace(messages=Messages(), beta=SimpleNamespace(messages=Messages())))
    from trading_system.agents.llm import LLMRefusal
    with pytest.raises(LLMRefusal):
        p.complete_json(system="s", user="u", schema={}, tier="quick")


def test_anthropic_without_key_is_unavailable(bundle):
    ok, reason = AnthropicProvider(bundle.settings.ai.providers["anthropic"], bundle.ai_pricing).available()
    assert not ok and "ANTHROPIC_API_KEY" in reason


# --- trader skills adapter ------------------------------------------------------------------------------
def _completed(stdout="", rc=0, stderr=""):
    return subprocess.CompletedProcess(args=[], returncode=rc, stdout=stdout, stderr=stderr)


def test_trader_skills_news_skips_sec_without_identity(tmp_path):
    (tmp_path / "trader").mkdir()
    (tmp_path / "trader" / "config.json").write_text(json.dumps({"sec_user_agent": ""}))
    skills = tmp_path / "skills" / "trader-news"
    skills.mkdir(parents=True)
    (skills / "news.py").write_text("")
    calls = []

    def runner(cmd, **kw):
        calls.append(cmd)
        return _completed(json.dumps({"items": NEWS_ITEMS, "notes": []}), rc=0)

    a = TraderSkillsAdapter(tmp_path, tmp_path / "state", skills_dir=tmp_path / "skills", runner=runner)
    out = a.news(["AAPL"])
    assert "--no-sec" in calls[0] and "--json" in calls[0] and "--all" in calls[0]
    assert str(tmp_path / "state" / "news_state.json") in calls[0]
    assert out["items"][0]["ticker"] == "AAPL" and out["sec_included"] is False


def test_trader_skills_facts_requires_identity_and_handles_errors(tmp_path, monkeypatch):
    (tmp_path / "trader").mkdir()
    (tmp_path / "trader" / "config.json").write_text(json.dumps({"sec_user_agent": ""}))
    (tmp_path / "skills" / "trader-analyst").mkdir(parents=True)
    (tmp_path / "skills" / "trader-analyst" / "facts.py").write_text("")
    a = TraderSkillsAdapter(tmp_path, tmp_path / "s", skills_dir=tmp_path / "skills",
                            runner=lambda cmd, **kw: _completed("", rc=2, stderr="boom"))
    with pytest.raises(AdapterUnavailable, match="SEC identity"):
        a.facts("AAPL")
    monkeypatch.setenv("SEC_USER_AGENT", "Test Person test@example.com")
    with pytest.raises(AdapterError, match="exited 2"):
        a.facts("AAPL")


def test_missing_skill_is_unavailable(tmp_path):
    a = TraderSkillsAdapter(tmp_path, tmp_path / "s", skills_dir=tmp_path / "nothing")
    with pytest.raises(AdapterUnavailable, match="not installed"):
        a.news(["AAPL"])


# --- TradingAgents adapter ---------------------------------------------------------------------------------
def test_tradingagents_report_parsing_and_findings(tmp_path):
    rep = parse_report(write_report(tmp_path, rating="Underweight"), "AAPL")
    assert rep.rating == "Underweight"
    findings = report_to_findings(rep, run_id="r", task_id="t")
    pm = findings[0]
    assert pm.agent_id == "15" and pm.direction == Direction.BEARISH and pm.recommended_action == RecommendedAction.AVOID
    assert {f.agent_id for f in findings} == {"13", "14", "15"}
    assert all(s.untrusted for f in findings for s in f.sources)
    assert any("sizing is ignored" in x for x in pm.confidence_limitations)


def test_tradingagents_adapter_runs_launcher_and_finds_new_report(tmp_path):
    root = tmp_path / "proj"
    (root / "vendor" / "TradingAgents" / ".venv" / "bin").mkdir(parents=True)
    (root / "vendor" / "TradingAgents" / ".venv" / "bin" / "tradingagents").write_text("")
    launcher = root / "bin" / "tradingagents"
    launcher.parent.mkdir()
    launcher.write_text("")
    reports = root / "reports"
    reports.mkdir()

    def runner(cmd, **kw):
        assert cmd[1:3] == ["--ticker", "AAPL"] and "--no-show" in cmd
        write_report(reports, "AAPL", "Buy")
        return _completed("done")

    a = TradingAgentsAdapter(launcher, reports, root, runner=runner)
    rep = a.run("AAPL", "2026-11-23")
    assert rep.rating == "Buy" and rep.duration_s is not None


def test_tradingagents_adapter_failures(tmp_path):
    a = TradingAgentsAdapter(tmp_path / "missing", tmp_path, tmp_path)
    with pytest.raises(AdapterUnavailable):
        a.run("AAPL", "2026-11-23")
