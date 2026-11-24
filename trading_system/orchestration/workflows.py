"""Workflow definitions. Stage 1: the end-to-end research workflow (AC 1.12).

ingest -> integrity (21) -> regime (12, planned) -> technical (09) -> scanner (08) -> targeted research
(02, 03, 04, 05) -> optional deep research (15 with 13/14) -> research brief (01).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING

import pandas as pd

from ..data.providers import ProviderUnavailable, get_provider

if TYPE_CHECKING:
    from ..system import System


def ingest_symbols(system: "System", run_id: str | None, provider_name: str, symbols: list[str], days: int,
                   end: datetime | None = None) -> dict[str, dict]:
    """Fetch, de-duplicate (recorded, never silent), store and record lineage for each symbol."""
    provider = get_provider(provider_name, calendar=system.calendar)
    end = end or datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    report: dict[str, dict] = {}
    for symbol in symbols:
        try:
            df = provider.fetch_bars(symbol, start, end)
        except ProviderUnavailable as exc:
            system.db.insert_incident(run_id, symbol, provider.info.id, "provider_unavailable", "critical", str(exc))
            report[symbol] = {"ok": False, "error": str(exc)}
            continue
        dups = int(df["ts"].duplicated(keep="last").sum()) if not df.empty else 0
        if dups:
            df = df[~df["ts"].duplicated(keep="last")]
            system.db.insert_incident(run_id, symbol, provider.info.id, "duplicates_removed_at_ingestion",
                                      "warning", f"{dups} duplicate timestamps removed (kept the latest)")
        if not df.empty:
            # Providers may return a still-forming bar (e.g. Yahoo's live point stamped with the current time).
            # Only completed, minute-aligned bars are stored; exclusions are recorded, never silent.
            ts = pd.to_datetime(df["ts"], utc=True)
            developing = (ts.dt.second != 0) | (ts.dt.microsecond != 0) | (ts + pd.Timedelta(minutes=1) >
                                                                           pd.Timestamp(end))
            if developing.any():
                df = df[~developing.to_numpy()]
                system.db.insert_incident(run_id, symbol, provider.info.id, "developing_bars_excluded", "info",
                                          f"{int(developing.sum())} incomplete or misaligned bar(s) not stored")
        written = system.store.write_bars(df)
        for w in written:
            system.db.insert_ingestion(run_id, provider.info.id, provider.info.classification.value, symbol, "1min",
                                       w["start_ts"], w["end_ts"], w["rows"], w["path"], w["sha256"])
        report[symbol] = {"ok": True, "rows": int(len(df)), "files": len(written),
                          "classification": provider.info.classification.value}
    system.db.audit("orchestrator", "data_ingested", "market_data", provider.info.id,
                    {"symbols": symbols, "days": days, "results": report})
    system.store.refresh_catalog()
    return report


def run_research_workflow(system: "System", *, symbols: list[str] | None = None, provider: str = "yahoo",
                          days: int = 28, ingest: bool = True, deep: bool = False, deep_max: int = 1,
                          top_n: int = 2, as_of: str | None = None, trade_date: str | None = None) -> dict:
    orch = system.orchestrator
    symbols = [s.upper() for s in (symbols or system.bundle.universe.symbols)]
    required_tier = "test_only" if provider == "synthetic" else "preliminary"
    params = {"symbols": symbols, "provider": provider, "days": days, "ingest": ingest, "deep": deep,
              "deep_max": deep_max, "top_n": top_n, "as_of": as_of}
    run_id = orch.start_run("research", params)
    try:
        ingestion = ingest_symbols(system, run_id, provider, symbols, days) if ingest else {}

        integrity_tasks = [orch.submit(run_id, "21", {"symbol": s, "as_of": as_of, "required_tier": required_tier})
                           for s in symbols]
        integrity = orch.execute_many(integrity_tasks)
        passed = [f.symbol for f in integrity if f.metrics.get("passed")]

        orch.execute(orch.submit(run_id, "12", {"symbols": passed}))  # planned role: recorded as skipped

        orch.execute_many([orch.submit(run_id, "09", {"symbol": s, "as_of": as_of}) for s in passed])
        scans = orch.execute(orch.submit(run_id, "08", {"symbols": symbols, "top_n": top_n}))
        candidates = [f.symbol for f in sorted((f for f in scans if f.metrics.get("eligible")),
                                               key=lambda f: f.metrics.get("rank") or 999)][:top_n]

        research = [orch.submit(run_id, agent, {"symbol": s}) for s in candidates for agent in ("02", "03", "04")]
        research.append(orch.submit(run_id, "05", {}))
        research.append(orch.submit(run_id, "06", {"symbols": candidates}))  # planned role: skipped
        orch.execute_many(research)

        if deep and candidates:
            day = trade_date or _last_completed_session(system)
            orch.execute_many([orch.submit(run_id, "15", {"symbol": s, "trade_date": day})
                               for s in candidates[:deep_max]], parallel=False)

        brief = orch.execute(orch.submit(run_id, "01", {"top_n": top_n}))
        summary = {"symbols": len(symbols), "ingested": sum(1 for r in ingestion.values() if r.get("ok")),
                   "integrity_passed": len(passed), "candidates": candidates,
                   "brief_finding": brief[0].finding_id if brief else None}
        orch.finish_run(run_id, "succeeded", summary)
        return {"run_id": run_id, **summary}
    except Exception as exc:
        orch.finish_run(run_id, "failed", error=f"{type(exc).__name__}: {exc}")
        raise


def _last_completed_session(system: "System") -> str:
    now = pd.Timestamp.now(tz="UTC")
    d = now.tz_convert("America/New_York").date()
    if system.calendar.is_session(d) and system.calendar.bounds(d).close <= now:
        return str(d)
    return str(system.calendar.previous_session(d))
