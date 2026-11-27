"""Stage 1 module implementations, one per role. Modules read shared storage and return Findings; they never
call each other directly (the orchestrator routes everything, R7.3)."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

import pandas as pd

from ..data.calendar import NY
from ..data.integrity import check_bars
from ..data.price_basis import split_factors, to_split_basis
from ..data.providers.base import Classification
from ..indicators import compute_frames, latest_snapshot
from ..quant.scanner import scan
from ..schemas import (Availability, Direction, Evidence, EvidenceKind, Finding, RecommendedAction, SourceRef)
from .adapters import AdapterError, AdapterUnavailable
from .adapters.tradingagents_adapter import report_to_findings
from .base import ModuleContext, ai_assess, merge_ai


def _next_open(ctx: ModuleContext, after: pd.Timestamp) -> datetime:
    d = after.tz_convert("America/New_York").date()
    for _ in range(10):
        if ctx.calendar.is_session(d):
            b = ctx.calendar.bounds(d)
            if b.open > after:
                return b.open.to_pydatetime()
        d = d + timedelta(days=1)
    return (after + pd.Timedelta(days=1)).to_pydatetime()


ONE_MIN = pd.Timedelta(minutes=1)
NO_SNAPSHOT = "no market-data snapshot pinned for this run (contract C2)"


def _pinned_bars(ctx: ModuleContext, symbol: str) -> pd.DataFrame | None:
    """The run's pinned bars for a symbol, completed by the evidence cutoff (C2, C3). None without a snapshot:
    roles never read the live store, so a run can't see data published after its cutoff."""
    if ctx.snapshot is None:
        return None
    bars = ctx.snapshot.load_bars(symbol)
    if ctx.cutoff is not None and not bars.empty:
        bars = bars[bars["ts"] + ONE_MIN <= pd.Timestamp(ctx.cutoff)].reset_index(drop=True)
    return bars


def _comparison_basis(ctx: ModuleContext, symbol: str, bars: pd.DataFrame) -> tuple[pd.DataFrame, str, list[str]]:
    """Put bars on one price basis for comparisons across sessions (C3). Raw series use the split factors
    effective at the cutoff; without established corporate actions only the latest session is used, so
    cross-session comparisons come out unavailable rather than wrong."""
    snap = ctx.snapshot
    if bars.empty:
        return bars, "none", []
    if snap.feed == "synthetic":
        return bars, "synthetic series (no corporate actions)", []
    if snap.adjustment == "split":
        return bars, "provider split-adjusted series", ["provider-adjusted prices: a labeled comparison, not the "
                                                        "cutoff split basis (C3)"]
    days = bars["ts"].dt.tz_convert(NY).dt.strftime("%Y-%m-%d")
    cutoff = pd.Timestamp(ctx.cutoff) if ctx.cutoff is not None else bars["ts"].max() + ONE_MIN
    cutoff_day = cutoff.tz_convert(NY).strftime("%Y-%m-%d")
    if snap.adjustment == "raw" and ctx.store.corporate_actions_established(symbol, days.iloc[0], cutoff_day,
                                                                            cutoff, mode=ctx.mode):
        factors = split_factors(ctx.store.corporate_actions_as_of(symbol, cutoff, mode=ctx.mode), cutoff_day)
        return (to_split_basis(bars, factors), f"split basis effective {cutoff_day} ({len(factors)} split(s) "
                                               f"applied)", [])
    latest = bars[days == days.iloc[-1]].reset_index(drop=True)
    why = ("adjustment convention unknown" if snap.adjustment == "unknown"
           else "corporate actions not established for the lookback window")
    return latest, "latest session only", [f"{why}: comparisons across sessions unavailable (C3 price basis)"]


def _run_findings(ctx: ModuleContext, agent_id: str) -> list[dict]:
    rows = ctx.db.query("SELECT body FROM findings WHERE run_id=? AND agent_id=? ORDER BY created_at",
                        (ctx.run_id, agent_id))
    return [json.loads(r["body"]) for r in rows]


class DataIntegrityModule:
    """Role 21: integrity checks on stored bars; critical problems block downstream analysis (fail safe)."""

    agent_id = "21"

    def run(self, ctx: ModuleContext, inputs: dict) -> list[Finding]:
        symbol = inputs["symbol"]
        bars = _pinned_bars(ctx, symbol)
        if bars is None:
            return [ctx.unavailable(NO_SNAPSHOT, symbol=symbol)]
        d = ctx.bundle.settings.data
        tier = Classification(inputs.get("required_tier", "preliminary"))
        as_of = pd.Timestamp(ctx.cutoff) if ctx.cutoff is not None else ctx.now
        # Freshness by feed (C3): a delayed feed is expected to lag the cutoff by its delay, the request margin and
        # two minutes (bar completion and minute alignment); the configured tolerance applies on top. Archive
        # research and real-time feeds use the tolerance alone.
        delay = d.delay_for(ctx.snapshot.feed) if ctx.mode == "prospective" else 0
        stale_after = d.stale_after_seconds + (delay + d.request_margin_seconds + 120 if delay else 0)
        rep = check_bars(bars, symbol, ctx.calendar, as_of=as_of, stale_after_s=stale_after,
                         min_coverage=d.min_regular_session_coverage, max_move_pct=d.max_one_minute_move_pct,
                         required_tier=tier)
        source = ",".join(sorted(set(bars["source"].astype(str)))) if not bars.empty else None
        for inc in rep.incidents:
            ctx.db.insert_incident(ctx.run_id, symbol, source, inc.check, inc.severity, inc.detail)
        counts = {s: sum(1 for i in rep.incidents if i.severity == s) for s in ("critical", "warning", "info")}
        status = "passed" if rep.passed else "FAILED (downstream analysis blocked)"
        evidence = [Evidence(kind=EvidenceKind.OBSERVED_FACT, statement=f"[{i.severity}] {i.check}: {i.detail}")
                    for i in rep.incidents]
        return [Finding(
            agent_id=self.agent_id, task_id=ctx.task_id, run_id=ctx.run_id, symbol=symbol,
            direction=Direction.NOT_APPLICABLE, data_freshness_ts=rep.last_ts.to_pydatetime() if rep.last_ts is not
            None else None,
            summary=f"{symbol}: {rep.rows:,} bars, {status}; {counts['warning']} warnings, {counts['info']} notes",
            supporting_evidence=evidence,
            metrics={"passed": rep.passed, "rows": rep.rows, "classification": rep.classification,
                     "feed": ctx.snapshot.feed, "adjustment": ctx.snapshot.adjustment, "mode": ctx.mode,
                     "stale_after_seconds": stale_after,
                     "min_session_coverage": min(rep.coverage.values()) if rep.coverage else None,
                     "sessions_checked": len(rep.coverage), **{f"incidents_{k}": v for k, v in counts.items()}},
            recommended_action=RecommendedAction.NO_ACTION)]


class TechnicalModule:
    """Role 09: deterministic multi-timeframe indicators on completed candles. Descriptive only (no direction)."""

    agent_id = "09"

    def run(self, ctx: ModuleContext, inputs: dict) -> list[Finding]:
        symbol = inputs["symbol"]
        bars = _pinned_bars(ctx, symbol)
        if bars is None:
            return [ctx.unavailable(NO_SNAPSHOT, symbol=symbol)]
        bars, basis, basis_limits = _comparison_basis(ctx, symbol, bars)
        as_of = pd.Timestamp(ctx.cutoff) if ctx.cutoff is not None else None
        frames = compute_frames(bars, ctx.bundle.indicators, ctx.calendar, as_of=as_of)
        snap = latest_snapshot(frames, ctx.bundle.indicators)
        if not snap.get("available"):
            return [ctx.unavailable(snap.get("reason", "no data"), symbol=symbol)]
        snap.update({"price_basis": basis, "feed": ctx.snapshot.feed, "adjustment": ctx.snapshot.adjustment})
        last_ts = pd.Timestamp(snap["last_bar_ts"])
        ev = []

        def fact(text: str, key: str) -> None:
            if snap.get(key) is not None:
                ev.append(Evidence(kind=EvidenceKind.CALCULATED_METRIC, statement=text, metric_key=key,
                                   value=snap[key]))

        if snap.get("price_vs_vwap_pct") is not None:
            side = "above" if snap["price_vs_vwap_pct"] >= 0 else "below"
            fact(f"Price is {side} session VWAP by {abs(snap['price_vs_vwap_pct']):.2f}%", "price_vs_vwap_pct")
        for tf in ("m15", "m5"):
            if snap.get(f"{tf}_ema_stack_bullish"):
                fact(f"{tf[1:]}-minute EMAs stacked bullish (fast > intermediate > slow)", f"{tf}_ema_stack_bullish")
            elif snap.get(f"{tf}_ema_stack_bearish"):
                fact(f"{tf[1:]}-minute EMAs stacked bearish", f"{tf}_ema_stack_bearish")
        fact(f"1-minute RSI({ctx.bundle.indicators.rsi_period}) = {snap.get('m1_rsi')}", "m1_rsi")
        fact(f"Time-of-day relative volume = {snap.get('rvol_tod')}", "rvol_tod")
        fact(f"Opening gap = {snap.get('gap_pct')}%", "gap_pct")
        limitations = [f"indicator parameters provisional: {', '.join(ctx.bundle.indicators.ema.provisional)} EMA",
                       "source data tier determines how far these values can be trusted (see integrity finding)",
                       *basis_limits]
        if snap.get("rvol_tod") is None:
            limitations.append(f"relative volume needs {ctx.bundle.indicators.rvol_min_sessions} prior sessions")
        return [Finding(
            agent_id=self.agent_id, task_id=ctx.task_id, run_id=ctx.run_id, symbol=symbol, timeframe="15m/5m/1m",
            direction=Direction.NOT_APPLICABLE, data_freshness_ts=last_ts.to_pydatetime(),
            summary=f"{symbol} technical snapshot as of {snap['last_bar_ts']}", supporting_evidence=ev,
            confidence_limitations=limitations, metrics=snap, recommended_action=RecommendedAction.NO_ACTION,
            expires_at=_next_open(ctx, pd.Timestamp(ctx.now)) if ctx.calendar.classify(pd.Timestamp(ctx.now))
            != "regular" else (last_ts + pd.Timedelta(minutes=5)).to_pydatetime())]


class ScannerModule:
    """Role 08: eligibility filters and research attention order over this run's technical findings."""

    agent_id = "08"

    def run(self, ctx: ModuleContext, inputs: dict) -> list[Finding]:
        wanted = {s.upper() for s in inputs.get("symbols", [])}   # candidates only; benchmarks never qualify
        technical = {f["symbol"]: f["metrics"] for f in _run_findings(ctx, "09")
                     if f["availability"] != "unavailable" and (not wanted or f["symbol"] in wanted)}
        integrity = {f["symbol"]: bool(f["metrics"].get("passed")) for f in _run_findings(ctx, "21")}
        for sym in inputs.get("symbols", []):
            technical.setdefault(sym, {"available": False, "reason": "no technical snapshot (blocked upstream)"})
        risk = ctx.bundle.risk
        results = scan(technical, integrity, min_price=float(risk.value("min_price_usd")),
                       min_avg_daily_volume=float(risk.value("min_avg_daily_volume")))
        top_n = int(inputs.get("top_n", 2))
        out = []
        for r in results:
            if r.eligible and r.rank is not None and r.rank <= top_n:
                action = RecommendedAction.RESEARCH_FURTHER
            elif r.eligible:
                action = RecommendedAction.MONITOR
            else:
                action = RecommendedAction.NO_ACTION
            text = (f"rank {r.rank} by research attention order" if r.eligible else
                    "ineligible: " + "; ".join(r.reasons))
            out.append(Finding(
                agent_id=self.agent_id, task_id=ctx.task_id, run_id=ctx.run_id, symbol=r.symbol,
                direction=Direction.NOT_APPLICABLE, summary=f"{r.symbol}: {text}",
                metrics={"eligible": r.eligible, "rank": r.rank, **r.metrics},
                confidence_limitations=["attention order (relative volume, then gap) is provisional, not a "
                                        "validated trading score"],
                recommended_action=action))
        return out


class FundamentalModule:
    """Role 02: SEC fundamentals via trader-analyst, plus an AI interpretation when a provider is configured."""

    agent_id = "02"

    def run(self, ctx: ModuleContext, inputs: dict) -> list[Finding]:
        symbol = inputs["symbol"]
        try:
            facts = ctx.services["trader_skills"].facts(symbol)
        except (AdapterUnavailable, AdapterError) as exc:
            return [ctx.unavailable(str(exc), symbol=symbol)]
        result = facts.get("result", {})
        rows, ttm = result.get("rows") or [], result.get("ttm") or {}
        cur = rows[0] if rows else {}
        metrics = {"period_end": cur.get("end"), "revenue": cur.get("revenue"), "revenue_yoy": cur.get("revenue_yoy"),
                   "gross_margin": cur.get("gross_margin"), "operating_margin": cur.get("operating_margin"),
                   "net_margin": cur.get("net_margin"), "net_income_yoy": cur.get("net_income_yoy"),
                   "eps_diluted": cur.get("eps_diluted"), "eps_yoy": cur.get("eps_yoy"),
                   "revenue_ttm": ttm.get("revenue"), "eps_ttm": ttm.get("eps_diluted")}
        src = SourceRef(name="SEC XBRL company facts", url="https://data.sec.gov", retrieved_at=ctx.now,
                        untrusted=False)
        ev = [Evidence(kind=EvidenceKind.CALCULATED_METRIC, statement=f"{k} = {v}", metric_key=k, value=v,
                       sources=[src]) for k, v in metrics.items() if v is not None and k != "period_end"]
        base = Finding(agent_id=self.agent_id, task_id=ctx.task_id, run_id=ctx.run_id, symbol=symbol,
                       direction=Direction.NOT_APPLICABLE, sources=[src], metrics=metrics,
                       summary=f"{symbol} fundamentals for period ending {metrics['period_end']}",
                       supporting_evidence=ev, confidence_limitations=[facts.get("note")] if facts.get("note")
                       else [], expires_at=ctx.now + timedelta(days=7))
        assessment = ai_assess(ctx, ctx.services["llm"], task=f"Assess {symbol}'s fundamentals for near-term "
                               f"catalysts and risk.", metrics=metrics, documents=[])
        return [merge_ai(base, assessment, metrics, {src.name: src})]


class NewsCatalystModule:
    """Role 03: recent headlines and filings (observed facts) plus AI catalyst grading when available."""

    agent_id = "03"

    def run(self, ctx: ModuleContext, inputs: dict) -> list[Finding]:
        symbol = inputs["symbol"]
        try:
            data = ctx.services["trader_skills"].news([symbol], hours=float(inputs.get("hours", 72)))
        except (AdapterUnavailable, AdapterError) as exc:
            return [ctx.unavailable(str(exc), symbol=symbol)]
        items = [i for i in data.get("items", []) if i.get("ticker", "").upper() == symbol.upper()]
        sources: dict[str, SourceRef] = {}
        evidence, docs = [], []
        for i, it in enumerate(items[:15]):
            published = pd.Timestamp(it["time"]).to_pydatetime() if it.get("time") else None
            ref = SourceRef(name=f"item{i}", url=it.get("link"), published_at=published, retrieved_at=ctx.now)
            sources[ref.name] = ref
            evidence.append(Evidence(kind=EvidenceKind.OBSERVED_FACT,
                                     statement=f"{it.get('source')} {it.get('kind')} published: {it.get('title')}",
                                     sources=[ref]))
            docs.append({"source": ref.name, "published": it.get("time"),
                         "text": f"{it.get('title')}\n{it.get('summary') or ''}"})
        tags = sorted({t for it in items for t in it.get("tags", [])})
        newest = max((pd.Timestamp(it["time"]) for it in items if it.get("time")), default=None)
        metrics = {"items": len(items), "filings": sum(1 for it in items if it.get("kind") == "filing"),
                   "keyword_tags": ", ".join(tags) or None,
                   "newest_item_age_minutes": round((pd.Timestamp(ctx.now) - newest).total_seconds() / 60, 1)
                   if newest is not None else None, "sec_included": data.get("sec_included", False)}
        limitations = ["publication time only: event times are not available from these feeds"]
        limitations += [n for n in data.get("notes", [])]
        base = Finding(agent_id=self.agent_id, task_id=ctx.task_id, run_id=ctx.run_id, symbol=symbol,
                       direction=Direction.NOT_APPLICABLE, metrics=metrics, sources=list(sources.values()),
                       summary=f"{symbol}: {len(items)} recent items" + (f" (tags: {metrics['keyword_tags']})"
                                                                         if tags else ""),
                       supporting_evidence=evidence, confidence_limitations=limitations,
                       expires_at=ctx.now + timedelta(hours=12))
        if not items:
            return [base]
        assessment = ai_assess(ctx, ctx.services["llm"], task=f"Grade the catalysts for {symbol}.", metrics=metrics,
                               documents=docs)
        return [merge_ai(base, assessment, metrics, sources)]


class SentimentModule:
    agent_id = "04"

    def run(self, ctx: ModuleContext, inputs: dict) -> list[Finding]:
        return [ctx.unavailable("sentiment data adapters are planned for Stage 2 (StockTwits, last30days); "
                                "module configured", symbol=inputs.get("symbol"))]


class MacroModule:
    agent_id = "05"

    def run(self, ctx: ModuleContext, inputs: dict) -> list[Finding]:
        if not os.environ.get("FRED_API_KEY"):
            return [ctx.unavailable("FRED_API_KEY not configured (owner action) and the economic-calendar adapter "
                                    "is planned for Stage 2")]
        return [ctx.unavailable("FRED and economic-calendar adapters are planned for Stage 2")]


class QuantStrategistModule:
    agent_id = "11"

    def run(self, ctx: ModuleContext, inputs: dict) -> list[Finding]:
        return [ctx.unavailable("strategy research runs in the research environment (backtester arrives in Stage 3)")]


class DeepResearchModule:
    """Role 15 (with 13/14 excerpts): TradingAgents deep research on the owner's ChatGPT plan (ADR-009)."""

    agent_id = "15"

    def run(self, ctx: ModuleContext, inputs: dict) -> list[Finding]:
        symbol, trade_date = inputs["symbol"], inputs["trade_date"]
        adapter = ctx.services["tradingagents"]
        try:
            report = adapter.run(symbol, trade_date)
        except (AdapterUnavailable, AdapterError) as exc:
            return [ctx.unavailable(str(exc), symbol=symbol)]
        ctx.costs.record("ai_inference", 0.0, provider="chatgpt-plan", model="tradingagents", agent_id="15",
                         run_id=ctx.run_id, task_id=ctx.task_id,
                         note=f"owner's ChatGPT plan; {report.duration_s}s; counts toward plan limits")
        return report_to_findings(report, run_id=ctx.run_id, task_id=ctx.task_id, now=ctx.now)


class CIOBriefModule:
    """Role 01: compiles the run's research brief deterministically; adds an AI narrative when available."""

    agent_id = "01"

    def run(self, ctx: ModuleContext, inputs: dict) -> list[Finding]:
        findings = ctx.db.findings_for_run(ctx.run_id)
        unavailable = sorted({(f["agent_id"], f["unavailable_reason"]) for f in findings
                              if f["availability"] == "unavailable"})
        scans = sorted((f for f in findings if f["agent_id"] == "08" and f["metrics"].get("eligible")),
                       key=lambda f: f["metrics"].get("rank") or 999)
        failed = [f["symbol"] for f in findings if f["agent_id"] == "21" and not f["metrics"].get("passed")]
        deep = [f for f in findings if f["agent_id"] == "15" and f["availability"] != "unavailable"]
        tasks = ctx.db.query("SELECT agent_id, status FROM tasks WHERE run_id=?", (ctx.run_id,))
        skipped = sorted({t["agent_id"] for t in tasks if t["status"] == "skipped"})
        cost = ctx.db.query("SELECT COALESCE(SUM(usd),0) AS usd FROM cost_events WHERE run_id=?", (ctx.run_id,))
        lines = [f"Research brief for run {ctx.run_id}"]
        lines.append(f"Eligible candidates: {', '.join(f['symbol'] for f in scans) or 'none'}")
        if failed:
            lines.append(f"Blocked by data integrity: {', '.join(failed)}")
        for f in deep:
            lines.append(f"Deep research {f['symbol']}: {f['summary']}")
        if unavailable:
            lines.append("Unavailable modules: " + "; ".join(f"{a}: {r}" for a, r in unavailable))
        if skipped:
            lines.append(f"Planned roles skipped this run: {', '.join(skipped)}")
        metrics = {"findings": len(findings), "eligible": len(scans), "integrity_failed": len(failed),
                   "unavailable_modules": len(unavailable), "deep_research": len(deep),
                   "run_cost_usd": round(float(cost[0]["usd"]), 6) if cost else 0.0,
                   "candidates": ", ".join(f["symbol"] for f in scans[: int(inputs.get("top_n", 2))]) or None}
        base = Finding(agent_id=self.agent_id, task_id=ctx.task_id, run_id=ctx.run_id,
                       direction=Direction.NOT_APPLICABLE, summary="\n".join(lines), metrics=metrics,
                       recommended_action=RecommendedAction.RESEARCH_FURTHER if scans else RecommendedAction.NO_ACTION,
                       expires_at=ctx.now + timedelta(hours=12))
        assessment = ai_assess(ctx, ctx.services["llm"], task="Write the research brief and priorities.",
                               metrics=metrics, documents=[{"source": "findings", "text": base.summary}])
        brief = merge_ai(base, assessment, metrics, {})
        if assessment.output is not None:  # keep the deterministic record next to the AI narrative
            brief = Finding.model_validate({**brief.model_dump(), "summary": brief.summary + "\n\n" + base.summary})
        return [brief]


def default_modules() -> dict:
    mods = [DataIntegrityModule(), TechnicalModule(), ScannerModule(), FundamentalModule(), NewsCatalystModule(),
            SentimentModule(), MacroModule(), QuantStrategistModule(), DeepResearchModule(), CIOBriefModule()]
    return {m.agent_id: m for m in mods}
