"""Adapter for TradingAgents, the deep-research engine for roles 13-15 (ADR-008, ADR-009).

It runs the reviewed vendor copy through bin/tradingagents as a separate process and converts the saved report
into Findings. TradingAgents has no broker code; its rating is one research input and its sizing is ignored.
Report text is model output built from untrusted web data, so it is stored as untrusted evidence only.
"""

from __future__ import annotations

import re
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from ...schemas import Direction, Evidence, EvidenceKind, Finding, RecommendedAction, SourceRef
from . import AdapterError, AdapterUnavailable

RATING_RE = re.compile(r"\*{0,2}Rating\*{0,2}\s*:\s*\*{0,2}\s*([A-Za-z]+)", re.IGNORECASE)
RATING_DIRECTION = {"buy": Direction.BULLISH, "overweight": Direction.BULLISH, "hold": Direction.NEUTRAL,
                    "underweight": Direction.BEARISH, "sell": Direction.BEARISH}
RATING_ACTION = {"buy": RecommendedAction.RESEARCH_FURTHER, "overweight": RecommendedAction.RESEARCH_FURTHER,
                 "hold": RecommendedAction.MONITOR, "underweight": RecommendedAction.AVOID,
                 "sell": RecommendedAction.AVOID}
EXCERPT = 600


@dataclass
class DeepResearchReport:
    symbol: str
    report_dir: Path
    rating: str | None
    decision: str
    sections: dict[str, str] = field(default_factory=dict)
    duration_s: float | None = None


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def parse_report(report_dir: Path, symbol: str) -> DeepResearchReport:
    decision = _read(report_dir / "5_portfolio" / "decision.md")
    m = RATING_RE.search(decision) or RATING_RE.search(_read(report_dir / "complete_report.md"))
    rating = m.group(1).capitalize() if m and m.group(1).lower() in RATING_DIRECTION else None
    sections = {
        "bull": _read(report_dir / "2_research" / "bull.md"),
        "bear": _read(report_dir / "2_research" / "bear.md"),
        "research_manager": _read(report_dir / "2_research" / "manager.md"),
        "trader": _read(report_dir / "3_trading" / "trader.md"),
    }
    return DeepResearchReport(symbol=symbol, report_dir=report_dir, rating=rating, decision=decision,
                              sections=sections)


def _excerpt(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= EXCERPT else text[:EXCERPT] + " ..."


class TradingAgentsAdapter:
    def __init__(self, launcher: Path, reports_dir: Path, project_root: Path, timeout: float = 900.0,
                 runner: Callable = subprocess.run):
        self.launcher = Path(launcher)
        self.reports_dir = Path(reports_dir)
        self.project_root = Path(project_root)
        self.timeout = timeout
        self.runner = runner

    def available(self) -> tuple[bool, str]:
        if not self.launcher.is_file():
            return False, f"TradingAgents launcher missing at {self.launcher}"
        venv = self.project_root / "vendor" / "TradingAgents" / ".venv" / "bin" / "tradingagents"
        if not venv.exists():
            return False, "TradingAgents is not installed in vendor/TradingAgents/.venv"
        return True, ""

    def _reports(self, symbol: str) -> set[Path]:
        if not self.reports_dir.exists():
            return set()
        return {p for p in self.reports_dir.glob(f"{symbol}_*") if p.is_dir()}

    def run(self, symbol: str, trade_date: str,
            analysts: tuple[str, ...] = ("market", "sentiment", "news", "fundamentals")) -> DeepResearchReport:
        ok, reason = self.available()
        if not ok:
            raise AdapterUnavailable(reason)
        before = self._reports(symbol)
        started = time.monotonic()
        cmd = [str(self.launcher), "--ticker", symbol, "--date", trade_date, "--analysts", ",".join(analysts),
               "--save", "--no-show", "--no-html"]
        try:
            proc = self.runner(cmd, cwd=str(self.project_root), capture_output=True, text=True,
                               timeout=self.timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired as exc:
            raise AdapterError(f"TradingAgents timed out after {self.timeout:.0f}s") from exc
        if proc.returncode != 0:
            raise AdapterError(f"TradingAgents exited {proc.returncode}: {(proc.stderr or proc.stdout)[-300:]}")
        new = sorted(self._reports(symbol) - before, key=lambda p: p.stat().st_mtime)
        if not new:
            raise AdapterError("TradingAgents finished but saved no new report")
        report = parse_report(new[-1], symbol)
        report.duration_s = round(time.monotonic() - started, 1)
        return report


def report_to_findings(report: DeepResearchReport, *, run_id: str, task_id: str,
                       now: datetime | None = None) -> list[Finding]:
    """One synthesis finding for role 15 plus excerpt findings for roles 13 and 14."""
    now = now or datetime.now(timezone.utc)
    expires = now + timedelta(days=1)
    src = SourceRef(name="TradingAgents report", url=report.report_dir.as_uri(), retrieved_at=now, untrusted=True)
    rating_key = (report.rating or "").lower()
    limitations = ["TradingAgents output is AI-generated from preliminary, untrusted web data",
                   "bull and bear were produced in one debate, not independently (bear-first is a Stage 4 item)",
                   "TradingAgents position sizing is ignored (ADR-009)"]
    common = dict(run_id=run_id, task_id=task_id, symbol=report.symbol, analysis_ts=now, sources=[src],
                  expires_at=expires)
    pm = Finding(
        agent_id="15",
        direction=RATING_DIRECTION.get(rating_key, Direction.NOT_APPLICABLE),
        summary=(f"TradingAgents rating: {report.rating}" if report.rating else "TradingAgents rating not parsed"),
        supporting_evidence=[Evidence(kind=EvidenceKind.AI_INTERPRETATION, statement=_excerpt(report.decision),
                                      sources=[src])],
        confidence_limitations=limitations + ([] if report.rating else ["rating could not be parsed"]),
        recommended_action=RATING_ACTION.get(rating_key, RecommendedAction.MONITOR),
        metrics={"tradingagents_rating": report.rating, "report_dir": str(report.report_dir),
                 "duration_s": report.duration_s},
        **common)
    out = [pm]
    for agent_id, key, label in (("13", "bull", "Bull case"), ("14", "bear", "Bear case")):
        text = report.sections.get(key, "")
        if text:
            out.append(Finding(agent_id=agent_id, direction=Direction.NOT_APPLICABLE, summary=label,
                               supporting_evidence=[Evidence(kind=EvidenceKind.AI_INTERPRETATION,
                                                             statement=_excerpt(text), sources=[src])],
                               confidence_limitations=limitations[:2],
                               recommended_action=RecommendedAction.NO_ACTION, **common))
    return out
