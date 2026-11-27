"""Central orchestrator (role 01 infrastructure; R4, R7.3, R8).

Responsibilities: persistent workflow state, task creation with depth/volume limits (no recursive task
generation), permission-checked message routing, failure isolation (fail closed), parallel research execution and
resumption of interrupted runs. Modules never talk to each other directly.
"""

from __future__ import annotations

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from ..agents.base import ModuleContext
from ..config import ConfigBundle
from ..costs import CostTracker
from ..data.calendar import MarketCalendar
from ..registry import HUMAN, ORCHESTRATOR, AgentRegistry, PermissionDenied
from ..schemas import Envelope, Finding, MessageType, new_id
from ..storage.market_store import MarketStore
from ..storage.ops_db import OpsDB


class LimitExceeded(RuntimeError):
    pass


class Orchestrator:
    def __init__(self, bundle: ConfigBundle, registry: AgentRegistry, db: OpsDB, costs: CostTracker,
                 store: MarketStore, calendar: MarketCalendar, services: dict[str, Any], modules: dict[str, Any],
                 logger: logging.Logger | None = None):
        self.bundle, self.registry, self.db, self.costs = bundle, registry, db, costs
        self.store, self.calendar, self.services, self.modules = store, calendar, services, modules
        self.logger = logger or logging.getLogger("trading_system.orchestrator")
        self.limits = bundle.settings.orchestration
        self._snapshots: dict[str, tuple[Any, str, datetime]] = {}

    # --- data snapshots (contracts C2 and C3) -----------------------------------------------------------
    def pin_snapshot(self, run_id: str, snapshot: Any, mode: str, cutoff: datetime,
                     context: dict | None = None) -> None:
        """Freeze the run's market-data inputs (C2, C3). Every role reads this snapshot; the manifest is stored so
        an interrupted run resumes, and an audit replay reproduces, exactly these inputs."""
        manifest = {**snapshot.to_manifest(), "run_mode": mode, "cutoff": pd.Timestamp(cutoff).isoformat(),
                    "context": context or {}}
        self.db.insert_run_manifest(run_id, mode, pd.Timestamp(cutoff).isoformat(), snapshot.feed,
                                    snapshot.adjustment, manifest)
        self.db.audit("orchestrator", "snapshot_pinned", "workflow_run", run_id,
                      {"mode": mode, "cutoff": pd.Timestamp(cutoff).isoformat(), "feed": snapshot.feed,
                       "adjustment": snapshot.adjustment, "partitions": len(snapshot.revisions),
                       "excluded": len(snapshot.excluded)})
        self._snapshots[run_id] = (snapshot, mode, pd.Timestamp(cutoff).to_pydatetime())

    def snapshot_for(self, run_id: str) -> tuple[Any, str, datetime | None]:
        if run_id in self._snapshots:
            return self._snapshots[run_id]
        stored = self.db.run_manifest(run_id)
        if stored is None:
            return None, "prospective", None
        snap = self.store.snapshot_from_manifest(stored["manifest"])
        entry = (snap, stored["mode"], pd.Timestamp(stored["cutoff"]).to_pydatetime())
        self._snapshots[run_id] = entry
        return entry

    # --- runs ------------------------------------------------------------------------------------------
    def start_run(self, workflow: str, params: dict) -> str:
        run_id = new_id("run")
        self.db.insert_run(run_id, workflow, self.bundle.settings.system.mode, params)
        self.db.audit("orchestrator", "run_started", "workflow_run", run_id, {"workflow": workflow, **params})
        return run_id

    def finish_run(self, run_id: str, status: str, summary: dict | None = None, error: str | None = None) -> None:
        self.db.finish_run(run_id, status, summary, error)
        self.db.audit("orchestrator", "run_finished", "workflow_run", run_id, {"status": status, "error": error})

    # --- tasks -----------------------------------------------------------------------------------------
    def submit(self, run_id: str, agent_id: str, inputs: dict, parent_task_id: str | None = None) -> str:
        self.registry.get(agent_id)  # unknown roles raise
        depth = 0
        if parent_task_id:
            parent = self.db.query("SELECT depth FROM tasks WHERE task_id=?", (parent_task_id,))
            if not parent:
                raise ValueError(f"unknown parent task {parent_task_id}")
            depth = parent[0]["depth"] + 1
        if depth > self.limits.max_task_depth:
            raise LimitExceeded(f"task depth {depth} exceeds {self.limits.max_task_depth} (recursion guard)")
        count = self.db.query("SELECT COUNT(*) AS n FROM tasks WHERE run_id=?", (run_id,))[0]["n"]
        if count >= self.limits.max_tasks_per_run:
            raise LimitExceeded(f"run {run_id} reached {self.limits.max_tasks_per_run} tasks")
        task_id = new_id("tsk")
        self.db.insert_task(task_id, run_id, agent_id, parent_task_id, depth, inputs)
        self.send(Envelope(message_type=MessageType.TASK_ASSIGNMENT, sender=ORCHESTRATOR, recipients=[agent_id],
                           run_id=run_id, task_id=task_id, symbol=inputs.get("symbol"),
                           payload={"agent_id": agent_id, "inputs": inputs}))
        return task_id

    def _context(self, run_id: str, task_id: str, agent_id: str) -> ModuleContext:
        snapshot, mode, cutoff = self.snapshot_for(run_id)
        return ModuleContext(run_id=run_id, task_id=task_id, agent=self.registry.get(agent_id), bundle=self.bundle,
                             registry=self.registry, db=self.db, costs=self.costs, store=self.store,
                             calendar=self.calendar, now=datetime.now(timezone.utc),
                             logger=self.logger.getChild(f"agent{agent_id}"), services=self.services,
                             snapshot=snapshot, cutoff=cutoff, mode=mode)

    def execute(self, task_id: str) -> list[Finding]:
        rows = self.db.query("SELECT * FROM tasks WHERE task_id=?", (task_id,))
        if not rows:
            raise ValueError(f"unknown task {task_id}")
        task = rows[0]
        run_id, agent_id = task["run_id"], task["agent_id"]
        agent = self.registry.get(agent_id)
        module = self.modules.get(agent_id)
        if module is None:
            reason = f"role {agent_id} has no implementation yet (status {agent.status.value}, stage {agent.stage})"
            self.db.update_task(task_id, status="skipped", error=reason,
                                finished_at=datetime.now(timezone.utc).isoformat())
            return []
        started = time.monotonic()
        self.db.update_task(task_id, status="running", started_at=datetime.now(timezone.utc).isoformat())
        ctx = self._context(run_id, task_id, agent_id)
        timeout = min(self.limits.max_task_seconds, max(agent.computational_budget.max_seconds_per_task, 1))
        pool = ThreadPoolExecutor(max_workers=1)
        try:
            findings = pool.submit(module.run, ctx, json.loads(task["input"])).result(timeout=timeout)
            stored = [self._store_finding(f, run_id, task_id, agent_id) for f in findings]
        except FutureTimeout:
            return self._fail(task_id, run_id, agent_id, started, f"timed out after {timeout}s")
        except Exception as exc:  # fail closed: record, escalate, continue the workflow
            self.logger.exception("task failed", extra={"context": {"task": task_id, "agent": agent_id}})
            return self._fail(task_id, run_id, agent_id, started, f"{type(exc).__name__}: {exc}")
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        self.db.update_task(task_id, status="succeeded", finished_at=datetime.now(timezone.utc).isoformat(),
                            duration_ms=int((time.monotonic() - started) * 1000),
                            output={"finding_ids": [f.finding_id for f in stored]})
        return stored

    def _fail(self, task_id: str, run_id: str, agent_id: str, started: float, reason: str) -> list[Finding]:
        self.db.update_task(task_id, status="failed", error=reason, finished_at=datetime.now(timezone.utc).isoformat(),
                            duration_ms=int((time.monotonic() - started) * 1000))
        self.send(Envelope(message_type=MessageType.ESCALATION, sender=ORCHESTRATOR, recipients=[HUMAN],
                           run_id=run_id, task_id=task_id, payload={"agent_id": agent_id, "reason": reason}))
        self.db.audit("orchestrator", "task_failed", "task", task_id, {"agent_id": agent_id, "reason": reason})
        return []

    def _store_finding(self, f: Finding, run_id: str, task_id: str, agent_id: str) -> Finding:
        if not isinstance(f, Finding):
            raise TypeError("modules must return Finding objects")
        if f.agent_id not in (agent_id, "13", "14") or (f.agent_id in ("13", "14") and agent_id != "15"):
            raise PermissionDenied(f"task for role {agent_id} returned a finding attributed to {f.agent_id}")
        f = Finding.model_validate({**f.model_dump(), "run_id": run_id, "task_id": task_id})
        mtype = MessageType.RESEARCH_BRIEF if f.agent_id == ORCHESTRATOR else MessageType.FINDING
        recipients = [HUMAN] if f.agent_id == ORCHESTRATOR else [ORCHESTRATOR]
        self.send(Envelope(message_type=mtype, sender=f.agent_id, recipients=recipients, run_id=run_id,
                           task_id=task_id, symbol=f.symbol, expires_at=f.expires_at,
                           payload={"finding_id": f.finding_id, "availability": f.availability.value}))
        self.db.insert_finding(f)
        return f

    def execute_many(self, task_ids: list[str], parallel: bool = True) -> list[Finding]:
        if not parallel or len(task_ids) <= 1:
            return [f for t in task_ids for f in self.execute(t)]
        out: list[Finding] = []
        with ThreadPoolExecutor(max_workers=self.limits.research_parallelism) as pool:
            for result in pool.map(self.execute, task_ids):
                out.extend(result)
        return out

    def resume(self, run_id: str) -> list[Finding]:
        """Re-run tasks left queued or running by an interrupted process (modules are idempotent)."""
        pending = self.db.query("SELECT task_id FROM tasks WHERE run_id=? AND status IN ('queued','running') "
                                "ORDER BY created_at", (run_id,))
        self.db.audit("orchestrator", "run_resumed", "workflow_run", run_id, {"tasks": len(pending)})
        return self.execute_many([r["task_id"] for r in pending], parallel=False)

    # --- messages --------------------------------------------------------------------------------------
    def send(self, env: Envelope) -> None:
        """Every message is permission-checked, counted against the run's message limit and persisted."""
        self.registry.check_send(env.sender, env.message_type, env.recipients)
        if env.run_id:
            n = self.db.query("SELECT COUNT(*) AS n FROM messages WHERE run_id=?", (env.run_id,))[0]["n"]
            if n >= self.limits.max_messages_per_run:
                raise LimitExceeded(f"run {env.run_id} reached {self.limits.max_messages_per_run} messages")
        self.db.insert_message(env)
