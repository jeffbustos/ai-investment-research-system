"""Orchestrator limits, failure isolation, resume, the end-to-end research workflow, costs, logging and the
dashboard (AC 1.4, 1.5, 1.9, 1.10, 1.12)."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from trading_system.logging_setup import REDACTED, redact, setup_logging
from trading_system.orchestration.orchestrator import LimitExceeded
from trading_system.orchestration.workflows import run_research_workflow
from trading_system.registry import PermissionDenied
from trading_system.schemas import Envelope, Finding, MessageType
from tests.helpers import AI_OK, NEWS_ITEMS, FakeProvider, FakeTraderSkills, FakeTradingAgents, make_system, write_report


class Boom:
    agent_id = "09"

    def run(self, ctx, inputs):
        raise RuntimeError("module crashed")


class Impostor:
    agent_id = "03"

    def run(self, ctx, inputs):
        return [Finding(agent_id="16", task_id=ctx.task_id)]


def test_task_depth_and_volume_limits():
    s = make_system()
    orch = s.orchestrator
    run = orch.start_run("t", {})
    parent = orch.submit(run, "21", {"symbol": "X"})
    for _ in range(orch.limits.max_task_depth):
        parent = orch.submit(run, "21", {"symbol": "X"}, parent_task_id=parent)
    with pytest.raises(LimitExceeded, match="recursion"):
        orch.submit(run, "21", {"symbol": "X"}, parent_task_id=parent)
    created = s.db.query("SELECT COUNT(*) AS n FROM tasks WHERE run_id=?", (run,))[0]["n"]
    orch.limits.max_tasks_per_run = created
    with pytest.raises(LimitExceeded, match="reached"):
        orch.submit(run, "21", {"symbol": "X"})


def test_message_permissions_and_limits_enforced():
    s = make_system()
    orch = s.orchestrator
    run = orch.start_run("t", {})
    with pytest.raises(PermissionDenied):
        orch.send(Envelope(message_type=MessageType.ORDER_INSTRUCTION, sender="15", recipients=["17"], run_id=run))
    orch.limits.max_messages_per_run = 1
    orch.send(Envelope(message_type=MessageType.STATUS_REPORT, sender="21", recipients=["01"], run_id=run))
    with pytest.raises(LimitExceeded):
        orch.send(Envelope(message_type=MessageType.STATUS_REPORT, sender="21", recipients=["01"], run_id=run))


def test_failed_module_is_isolated_and_escalated():
    s = make_system()
    s.orchestrator.modules["09"] = Boom()
    orch = s.orchestrator
    run = orch.start_run("t", {})
    assert orch.execute(orch.submit(run, "09", {"symbol": "X"})) == []
    task = s.db.query("SELECT status, error FROM tasks WHERE run_id=? AND agent_id='09'", (run,))[0]
    assert task["status"] == "failed" and "module crashed" in task["error"]
    assert s.db.query("SELECT 1 FROM messages WHERE run_id=? AND message_type='escalation'", (run,))


def test_module_cannot_impersonate_another_role():
    s = make_system()
    s.orchestrator.modules["03"] = Impostor()
    orch = s.orchestrator
    run = orch.start_run("t", {})
    assert orch.execute(orch.submit(run, "03", {"symbol": "X"})) == []
    assert s.db.query("SELECT status FROM tasks WHERE run_id=?", (run,))[0]["status"] == "failed"


def test_planned_roles_are_skipped_not_faked():
    s = make_system()
    orch = s.orchestrator
    run = orch.start_run("t", {})
    assert orch.execute(orch.submit(run, "16", {})) == []
    t = s.db.query("SELECT status, error FROM tasks WHERE run_id=?", (run,))[0]
    assert t["status"] == "skipped" and "stage 4" in t["error"]


def test_interrupted_run_resumes():
    s = make_system()
    orch = s.orchestrator
    from tests.conftest import regular_bars
    s.store.write_bars(regular_bars(s.calendar, ["2026-11-20", "2026-11-23"]), feed="synthetic", adjustment="raw")
    run = orch.start_run("t", {})
    cutoff = datetime(2026, 11, 23, 22, 0, tzinfo=timezone.utc)
    orch.pin_snapshot(run, s.store.snapshot(feed="synthetic", adjustment="raw"), "archive_research", cutoff)
    t1 = orch.submit(run, "21", {"symbol": "TEST", "required_tier": "test_only"})
    s.db.update_task(t1, status="running")  # simulate a crash mid-task
    orch._snapshots.clear()                 # a new process: the pinned snapshot comes back from its manifest
    findings = orch.resume(run)
    assert len(findings) == 1 and findings[0].metrics["passed"]
    assert s.db.query("SELECT status FROM tasks WHERE task_id=?", (t1,))[0]["status"] == "succeeded"


def test_end_to_end_research_workflow_offline(tmp_path):
    report_root = tmp_path / "reports"
    write_report(report_root, "MSFT", "Hold")
    write_report(report_root, "AAPL", "Hold")
    ta = FakeTradingAgents(report_root / "MSFT_20261124_120000")
    s = make_system(llm=FakeProvider(responses=[AI_OK] * 10),
                    skills=FakeTraderSkills(items=[dict(NEWS_ITEMS[0], ticker=t) for t in ("AAPL", "MSFT", "NVDA")]),
                    tradingagents=ta)
    result = run_research_workflow(s, symbols=["AAPL", "MSFT", "NVDA"], provider="synthetic", days=35, deep=True,
                                   top_n=2)
    run_id = result["run_id"]
    # three candidates plus the three benchmarks (SPY, QQQ, SMH) are ingested and validated; only candidates rank
    assert result["ingested"] == 6 and result["integrity_passed"] == 6 and len(result["candidates"]) == 2
    assert set(result["candidates"]) <= {"AAPL", "MSFT", "NVDA"} and result["mode"] == "prospective"
    manifest = s.db.run_manifest(result["run_id"])
    assert manifest["mode"] == "prospective" and len(manifest["manifest"]["revisions"]) == result["snapshot_partitions"]
    tasks = {(t["agent_id"], t["status"]) for t in s.db.query("SELECT agent_id, status FROM tasks WHERE run_id=?",
                                                              (run_id,))}
    for agent in ("21", "09", "08", "02", "03", "04", "05", "15", "01"):
        assert any(a == agent for a, _ in tasks), agent
    assert ("12", "skipped") in tasks and ("06", "skipped") in tasks
    assert not any(status == "failed" for _, status in tasks)
    findings = s.db.findings_for_run(run_id)
    agents = {f["agent_id"] for f in findings}
    assert {"21", "09", "08", "03", "13", "14", "15", "01"} <= agents
    brief = next(f for f in findings if f["agent_id"] == "01")
    assert "Eligible candidates" in brief["summary"] and brief["metrics"]["deep_research"] == 1
    assert len(ta.calls) == 1                                           # deep research limited to deep_max
    assert s.db.query("SELECT status FROM workflow_runs WHERE run_id=?", (run_id,))[0]["status"] == "succeeded"
    assert s.db.verify_audit_chain() == (True, None)
    assert s.db.query("SELECT COUNT(*) AS n FROM data_ingestions WHERE run_id=?", (run_id,))[0]["n"] > 0
    msgs = s.db.query("SELECT DISTINCT message_type FROM messages WHERE run_id=?", (run_id,))
    assert {"task_assignment", "finding", "research_brief"} <= {m["message_type"] for m in msgs}
    assert not s.db.query("SELECT 1 FROM messages WHERE message_type='order_instruction'")


def test_unavailable_provider_is_recorded_not_substituted(monkeypatch):
    s = make_system()
    result = run_research_workflow(s, symbols=["AAPL"], provider="alpaca_sip", days=5)
    assert result["ingested"] == 0 and result["integrity_passed"] == 0
    inc = s.db.query("SELECT check_name, severity FROM data_quality_incidents WHERE run_id=?", (result["run_id"],))
    assert ("provider_unavailable", "critical") in {(i["check_name"], i["severity"]) for i in inc}


def test_ingestion_excludes_developing_bars_with_incident(monkeypatch):
    from datetime import datetime, timezone
    import pandas as pd
    from trading_system.data.providers import get_provider as real_get
    from trading_system.orchestration import workflows
    from trading_system.orchestration.workflows import ingest_symbols

    s = make_system()
    end = datetime(2026, 11, 24, 15, 0, 30, tzinfo=timezone.utc)   # 10:00:30 ET, mid-session
    base = real_get("synthetic", calendar=s.calendar)

    class LiveProvider:
        info = base.info

        def fetch_bars(self, symbol, start, stop, include_extended=True, adjustment=None):
            df = base.fetch_bars(symbol, start, stop, adjustment=adjustment)
            live = df.iloc[[-1]].copy()
            live["ts"] = pd.Timestamp(end)                            # Yahoo-style live point
            return pd.concat([df, live], ignore_index=True)

    monkeypatch.setattr(workflows, "get_provider", lambda name, calendar=None: LiveProvider())
    report = ingest_symbols(s, "run_x", "synthetic", ["AAPL"], days=3, end=end)
    stored = s.store.snapshot(feed="synthetic", adjustment="raw").load_bars("AAPL")
    assert report["AAPL"]["ok"] and (stored["ts"].dt.second == 0).all()
    assert (stored["ts"] + pd.Timedelta(minutes=1) <= pd.Timestamp(end)).all()
    inc = s.db.query("SELECT check_name, detail FROM data_quality_incidents WHERE run_id='run_x'")
    assert any(i["check_name"] == "developing_bars_excluded" for i in inc)


def test_costs_report_and_budget(bundle):
    s = make_system()
    s.costs.record("ai_inference", 2.5, provider="anthropic", model="claude-haiku-5-5", agent_id="03")
    s.costs.record("market_data", 1.0, provider="x")
    rep = s.costs.monthly_report()
    assert rep["variable_spend"]["ai_inference"] == 2.5 and rep["ai_budget_remaining_usd"] == pytest.approx(12.5)
    assert rep["by_agent"][0]["agent_id"] == "03"
    assert any(i["name"].startswith("Alpaca real-time") for i in rep["pending_approval"])
    assert s.costs.price_call("claude-sonnet-5-5", 1_000_000, 0) == pytest.approx(2.0)
    with pytest.raises(ValueError):
        s.costs.record("lunch", 1.0)


def test_logs_redact_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("ALPACA_SECRET_KEY", "supersecretvalue123")
    assert "supersecretvalue123" not in redact("key=supersecretvalue123 and sk-abcdefghijklmnopqrstu")
    assert REDACTED in redact("api_key: abc123def456")
    logger = setup_logging(tmp_path / "logs", console=False)
    logger.warning("token=%s", "supersecretvalue123", extra={"context": {"auth": "supersecretvalue123"}})
    for h in logger.handlers:
        h.flush()
    text = (tmp_path / "logs" / "system.jsonl").read_text()
    assert "supersecretvalue123" not in text and json.loads(text.splitlines()[-1])["level"] == "WARNING"


def test_dashboard_pages_render_from_storage(monkeypatch):
    s = make_system(skills=FakeTraderSkills(items=NEWS_ITEMS))
    run_research_workflow(s, symbols=["AAPL", "MSFT"], provider="synthetic", days=35)
    from streamlit.testing.v1 import AppTest
    import streamlit as st
    dash = Path(__file__).resolve().parents[1] / "dashboard"
    monkeypatch.syspath_prepend(str(dash))
    for page in sorted((dash / "workspaces").glob("*.py")):
        st.cache_resource.clear()
        at = AppTest.from_file(str(page), default_timeout=60).run()
        assert not at.exception, (page.name, [e.value for e in at.exception])
