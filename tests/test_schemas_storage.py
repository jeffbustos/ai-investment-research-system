"""Schemas, operational database guarantees and the market store (AC 1.4, 1.5, 1.6)."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest
from pydantic import ValidationError

from trading_system.schemas import (Availability, Direction, Envelope, Estimate, EstimateStatus, Finding,
                                    MessageType, OrderInstruction, RecommendedAction, TradeProposal)
from trading_system.storage.market_store import MarketStore
from trading_system.storage.ops_db import APPEND_ONLY, OpsDB


def test_unavailable_finding_needs_reason_and_no_direction():
    with pytest.raises(ValidationError):
        Finding(agent_id="02", task_id="t", availability=Availability.UNAVAILABLE)
    with pytest.raises(ValidationError):
        Finding(agent_id="02", task_id="t", availability=Availability.UNAVAILABLE, unavailable_reason="x",
                direction=Direction.BULLISH)
    with pytest.raises(ValidationError):
        Finding(agent_id="02", task_id="t", availability=Availability.UNAVAILABLE, unavailable_reason="x",
                recommended_action=RecommendedAction.RESEARCH_FURTHER)


def test_expired_findings_are_not_actionable():
    now = datetime.now(timezone.utc)
    assert Finding(agent_id="03", task_id="t", expires_at=now + timedelta(hours=1)).is_actionable(now)
    assert not Finding(agent_id="03", task_id="t", expires_at=now - timedelta(seconds=1)).is_actionable(now)
    assert not Finding(agent_id="03", task_id="t").is_actionable(now)  # no expiry = informational only


def test_estimates_are_never_manufactured():
    assert Estimate().status == EstimateStatus.UNAVAILABLE
    with pytest.raises(ValidationError):
        Estimate(status=EstimateStatus.UNAVAILABLE, value=1.0)
    with pytest.raises(ValidationError):
        Estimate(status=EstimateStatus.AVAILABLE)


def test_trade_proposal_requires_approval_and_expiry_to_execute():
    now = datetime.now(timezone.utc)
    p = TradeProposal(symbol="AAPL", strategy_id="orb", strategy_version="0.1.0", direction="long",
                      current_price=100, entry_trigger="break", stop_or_invalidation="below OR low",
                      profit_taking="2R", expires_at=now + timedelta(minutes=5))
    assert not p.is_executable_candidate(now)
    approved = p.model_copy(update={"state": "approved", "risk_decision_id": "rsk_1"})
    assert approved.is_executable_candidate(now)
    assert not approved.is_executable_candidate(now + timedelta(minutes=10))


def test_order_instructions_cannot_be_live():
    with pytest.raises(ValidationError):
        OrderInstruction(trade_id="t", risk_decision_id="r", symbol="AAPL", side="buy", qty=1, order_type="market",
                         client_order_id="c", mode="live", expires_at=datetime.now(timezone.utc))


def test_envelope_rejects_unknown_fields():
    with pytest.raises(ValidationError):
        Envelope(message_type=MessageType.FINDING, sender="03", recipients=["01"], execute="now")


@pytest.fixture
def db(tmp_path) -> OpsDB:
    d = OpsDB(tmp_path / "ops.sqlite")
    d.init_schema()
    return d


def test_schema_contains_all_institutional_entities(db):
    tables = set(db.tables())
    for t in ["findings", "messages", "tasks", "workflow_runs", "audit_log", "config_versions", "cost_events",
              "trade_proposals", "risk_decisions", "orders", "executions", "positions", "approvals",
              "backtest_results", "validation_results", "strategy_versions", "data_quality_incidents"]:
        assert t in tables


@pytest.mark.parametrize("table", APPEND_ONLY)
def test_append_only_tables_reject_update_and_delete(db, table):
    cols = [c for c in db.conn.execute(f"PRAGMA table_info({table})").fetchall() if c["notnull"] and not c["pk"]]
    pk = [c for c in db.conn.execute(f"PRAGMA table_info({table})").fetchall() if c["pk"] and c["type"] == "TEXT"]
    names = [c["name"] for c in cols + pk]
    db.execute(f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})",
               ["x" if c["type"] == "TEXT" else 1 for c in cols + pk])
    assert db.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"] == 1
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute(f"UPDATE {table} SET rowid = rowid")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute(f"DELETE FROM {table}")


def test_audit_chain_detects_tampering(tmp_path):
    db = OpsDB(tmp_path / "a.sqlite")
    db.init_schema()
    for i in range(3):
        db.audit("test", "act", "thing", str(i), {"i": i})
    assert db.verify_audit_chain() == (True, None)
    db.conn.execute("DROP TRIGGER audit_log_no_update")  # simulate an attacker with file access
    db.conn.execute("UPDATE audit_log SET detail='{\"i\": 99}' WHERE audit_id=2")
    db.conn.commit()
    assert db.verify_audit_chain() == (False, 2)


def test_config_versions_recorded_only_on_change(db):
    assert db.record_config_version("risk", 1, "abc", {"x": 1})
    assert not db.record_config_version("risk", 1, "abc", {"x": 1})
    assert db.record_config_version("risk", 2, "def", {"x": 2})


def test_read_only_connection_cannot_write(db, tmp_path):
    ro = OpsDB(tmp_path / "ops.sqlite", read_only=True)
    with pytest.raises(PermissionError):
        ro.execute("INSERT INTO cost_events (ts, category) VALUES ('x','ai_inference')")


def test_market_store_roundtrip_and_idempotent(tmp_path, synthetic_bars):
    store = MarketStore(tmp_path / "market")
    first = store.write_bars(synthetic_bars, feed="synthetic", adjustment="raw")
    again = store.write_bars(synthetic_bars, feed="synthetic", adjustment="raw")
    back = store.snapshot(feed="synthetic", adjustment="raw").load_bars("TEST")
    assert len(back) == len(synthetic_bars)
    assert [w["sha256"] for w in first] == [w["sha256"] for w in again]       # identical data, identical fingerprint
    assert {w["status"] for w in again} == {"unchanged"}
    assert str(back["ts"].dtype) == "datetime64[ns, UTC]"
    pd.testing.assert_series_equal(back["close"].reset_index(drop=True),
                                   synthetic_bars.sort_values("ts")["close"].reset_index(drop=True),
                                   check_names=False)
    reg = store.snapshot(feed="synthetic", adjustment="raw").load_bars("TEST", sessions=["regular"])
    assert set(reg["session"]) == {"regular"}
    cov = store.coverage(feed="synthetic", adjustment="raw")
    assert cov.loc[0, "rows"] == len(synthetic_bars) and cov.loc[0, "classifications"] == "test_only"


def test_market_store_partial_window_merges_into_a_new_revision(tmp_path, synthetic_bars):
    store = MarketStore(tmp_path / "market")
    before = store.write_bars(synthetic_bars, feed="synthetic", adjustment="raw")
    old_snapshot = store.snapshot(feed="synthetic", adjustment="raw")
    changed = synthetic_bars.head(5).copy()
    changed["close"] = changed["close"] + 1
    changed["high"] = changed[["high", "close"]].max(axis=1)
    after = store.write_bars(changed, feed="synthetic", adjustment="raw")
    assert after[0]["status"] == "revised" and after[0]["previous_revision"] == before[0]["revision_id"]
    back = store.snapshot(feed="synthetic", adjustment="raw").load_bars("TEST")
    assert len(back) == len(synthetic_bars)
    assert back.head(5)["close"].tolist() == pytest.approx(changed["close"].tolist())
    old = old_snapshot.load_bars("TEST")                       # the earlier revision stays readable (C2)
    assert old.head(5)["close"].tolist() == pytest.approx(synthetic_bars.sort_values("ts").head(5)["close"].tolist())
