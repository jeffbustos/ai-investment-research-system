"""Workflow definitions: the research workflow with the Stage 2 run phases (contract C3), ingestion and backfill.

Run phases:
1. Preparation: ingest the candidates and benchmarks through the entitlement-safe request window, and refresh
   corporate actions.
2. Evidence cutoff: a live (prospective) run's cutoff is the end of preparation; a historical run keeps the
   cutoff it was given and is labeled archive research.
3. Snapshot: the run pins the C2 snapshot for that cutoff and stores its manifest.
4. Decisions: integrity (21) -> regime (12, planned) -> technical (09) -> scanner (08) -> targeted research
   (02, 03, 04, 05) -> optional deep research (15 with 13/14) -> research brief (01). Every role receives the
   cutoff and reads market data only through the pinned snapshot.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import TYPE_CHECKING

import pandas as pd

from ..data.calendar import NY, MarketCalendar
from ..data.corporate_actions import AlpacaCorporateActions
from ..data.providers import ProviderUnavailable, get_provider, safe_request_end
from ..storage.market_store import utc_iso

if TYPE_CHECKING:
    from ..system import System

ONE_MIN = pd.Timedelta(minutes=1)


def _utc(value) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def _ny_day_start(value) -> pd.Timestamp:
    """Midnight New York time for a date string, a date or a timestamp."""
    if isinstance(value, pd.Timestamp) and value.tzinfo is not None:
        return value.tz_convert("UTC")
    return pd.Timestamp(pd.Timestamp(value).date(), tz=NY).tz_convert("UTC")


def make_provider(system: "System", name: str):
    """A bar provider configured from settings (feed delay, request margin). Tests inject a fake Alpaca client
    through `services["alpaca_bars_client"]`."""
    d = system.bundle.settings.data
    kwargs: dict = {"calendar": system.calendar}
    if name in ("alpaca_iex", "alpaca_sip"):
        feed = name.split("_", 1)[1]
        kwargs.update(delay_seconds=d.delay_for(feed), margin_seconds=d.request_margin_seconds)
        client = system.services.get("alpaca_bars_client")
        if client is not None:
            kwargs["client"] = client
    return get_provider(name, **kwargs)


def month_chunks(start: pd.Timestamp, end: pd.Timestamp) -> list[tuple[pd.Timestamp, pd.Timestamp, bool]]:
    """[start, end) split at New York month boundaries, so chunk keys stay stable across reruns (resumable).
    The flag says whether the chunk reaches its month boundary (complete) or stops early at `end`."""
    chunks, cur = [], start
    while cur < end:
        ny = cur.tz_convert(NY)
        nxt = pd.Timestamp(year=ny.year + (ny.month == 12), month=ny.month % 12 + 1, day=1, tz=NY).tz_convert("UTC")
        chunks.append((cur, min(nxt, end), nxt <= end))
        cur = min(nxt, end)
    return chunks


def complete_days(calendar: MarketCalendar, start: pd.Timestamp, end: pd.Timestamp) -> list[str]:
    """Sessions whose whole extended day (pre-open to post-close) lies inside [start, end): the provider's answer
    for those days is complete, so it replaces the stored revision rather than merging into it."""
    if end <= start:
        return []
    out = []
    for d in calendar.sessions(start.tz_convert(NY).date(), end.tz_convert(NY).date()):
        b = calendar.bounds(d)
        if b.pre_open >= start and b.post_close <= end:
            out.append(d.isoformat())
    return out


def _clean(system: "System", run_id: str | None, symbol: str, source: str, df: pd.DataFrame,
           window_end: pd.Timestamp) -> pd.DataFrame:
    """Drop duplicates and incomplete bars, recording each as an incident (never silent). Bars at or after the
    window end belong to the next window and are trimmed."""
    if df.empty:
        return df
    ts = pd.to_datetime(df["ts"], utc=True)
    df = df[(ts < window_end).to_numpy()]
    if df.empty:
        return df
    dups = int(df["ts"].duplicated(keep="last").sum())
    if dups:
        df = df[~df["ts"].duplicated(keep="last")]
        system.db.insert_incident(run_id, symbol, source, "duplicates_removed_at_ingestion", "warning",
                                  f"{dups} duplicate timestamps removed (kept the latest)")
    # Providers may return a still-forming bar (for example Yahoo's live point stamped with the current time).
    # Only completed, minute-aligned bars are stored (ADR-025).
    ts = pd.to_datetime(df["ts"], utc=True)
    developing = (ts.dt.second != 0) | (ts.dt.microsecond != 0) | (ts + ONE_MIN > window_end)
    if developing.any():
        df = df[~developing.to_numpy()]
        system.db.insert_incident(run_id, symbol, source, "developing_bars_excluded", "info",
                                  f"{int(developing.sum())} incomplete or misaligned bar(s) not stored")
    return df


def ingest_symbols(system: "System", run_id: str | None, provider_name: str, symbols: list[str], *,
                   start=None, end=None, days: int | None = None, adjustments: list[str] | None = None,
                   resume: bool = False, now=None, progress: Callable[[str], None] | None = None,
                   refresh_catalog: bool = False) -> dict[str, dict]:
    """Fetch, clean and publish versioned revisions (C2) for each symbol, adjustment and month chunk.

    Every request ends at the entitlement-safe time (C3 "SIP request window"). With `resume`, month chunks that
    completed before are skipped (resumable backfill)."""
    provider = make_provider(system, provider_name)
    info = provider.info
    d = system.bundle.settings.data
    now = _utc(now) if now is not None else pd.Timestamp.now(tz="UTC")
    end = _utc(end) if end is not None else now
    safe_end = _utc(safe_request_end(info, end.to_pydatetime(), now.to_pydatetime(), d.request_margin_seconds))
    start = _utc(start) if start is not None else end - pd.Timedelta(days=days or d.research_lookback_days)
    adjustments = list(adjustments or info.adjustments)
    chunks = month_chunks(start, safe_end)
    report: dict[str, dict] = {}
    for symbol in [s.upper() for s in symbols]:
        entry = {"ok": True, "rows": 0, "new": 0, "revised": 0, "unchanged": 0, "chunks_skipped": 0, "errors": [],
                 "feed": info.feed, "adjustments": adjustments, "classification": info.classification.value,
                 "request_end": safe_end.isoformat()}
        for adj in adjustments:
            for cs, ce, full in chunks:
                key = (cs.isoformat(), ce.isoformat())
                if resume and full and system.store.checkpoint_done(info.feed, adj, symbol, *key):
                    entry["chunks_skipped"] += 1
                    continue
                try:
                    df = provider.fetch_bars(symbol, cs.to_pydatetime(), ce.to_pydatetime(), adjustment=adj)
                except ProviderUnavailable as exc:
                    system.db.insert_incident(run_id, symbol, info.id, "provider_unavailable", "critical", str(exc))
                    entry["ok"] = False
                    entry["errors"].append(f"{adj} {cs.date()}..{ce.date()}: {exc}")
                    break
                df = _clean(system, run_id, symbol, info.id, df, ce)
                written = system.store.write_bars(
                    df, feed=info.feed, adjustment=adj, retrieved_at=utc_iso(),
                    request={"provider": info.id, "symbol": symbol, "adjustment": adj, "start": key[0],
                             "end": key[1]},
                    replace_days=complete_days(system.calendar, cs, ce), reason="backfill" if resume else "ingest")
                for w in written:
                    entry[w["status"]] += 1
                    if w["status"] != "unchanged":
                        system.db.insert_ingestion(run_id, info.id, info.classification.value, symbol, "1min",
                                                   w["start_ts"], w["end_ts"], w["rows"], w["path"], w["sha256"])
                entry["rows"] += int(len(df))
                if full:
                    system.store.record_checkpoint(info.feed, adj, symbol, *key)
                if progress:
                    changed = sum(1 for w in written if w["status"] != "unchanged")
                    progress(f"{symbol} {adj} {cs.tz_convert(NY).date()}..{ce.tz_convert(NY).date()}: "
                             f"{len(df):,} bars, {changed} day(s) published")
        report[symbol] = entry
    system.db.audit("orchestrator", "data_ingested", "market_data", info.id,
                    {"symbols": [s.upper() for s in symbols], "start": start.isoformat(), "end": safe_end.isoformat(),
                     "adjustments": adjustments,
                     "results": {s: {k: v for k, v in r.items() if k != "adjustments"} for s, r in report.items()}})
    if refresh_catalog:
        system.store.refresh_catalog()
    return report


def refresh_corporate_actions(system: "System", run_id: str | None, symbols: list[str], first_ex: date,
                              last_ex: date) -> dict:
    """Fetch and version corporate actions with ex-dates in [first_ex, last_ex] (C3 as-of rules). A failure is
    recorded; cross-session comparisons then come out unavailable instead of unadjusted."""
    fetcher = AlpacaCorporateActions(client=system.services.get("corporate_actions_client"))
    start, end = fetcher.window(first_ex, last_ex)
    today = pd.Timestamp.now(tz=NY).date()
    try:
        actions = fetcher.fetch(symbols, start, end)
    except ProviderUnavailable as exc:
        system.db.insert_incident(run_id, None, fetcher.source, "corporate_actions_unavailable", "warning",
                                  f"{exc}; comparisons across sessions will be unavailable")
        return {"ok": False, "error": str(exc)}
    # Coverage counts only process dates up to today: later actions may not have been processed yet.
    covered_end = min(end, today)
    added = system.store.record_corporate_actions(
        actions, fetcher.source,
        coverage={"symbols": [s.upper() for s in symbols], "start": start.isoformat(), "end": covered_end.isoformat()})
    return {"ok": True, "actions": len(actions), "new_versions": added,
            "process_window": [start.isoformat(), covered_end.isoformat()]}


def run_research_workflow(system: "System", *, symbols: list[str] | None = None, provider: str | None = None,
                          days: int | None = None, ingest: bool = True, deep: bool = False, deep_max: int = 1,
                          top_n: int = 2, cutoff=None, trade_date: str | None = None) -> dict:
    orch = system.orchestrator
    d = system.bundle.settings.data
    provider = provider or d.research_provider
    universe = system.bundle.universe
    candidates = [s.upper() for s in (symbols or universe.symbols)]
    benchmarks = [b.upper() for b in universe.benchmarks if b.upper() not in candidates]
    union = candidates + benchmarks
    lookback = days or d.research_lookback_days
    mode = "prospective" if cutoff is None else "archive_research"
    required_tier = "test_only" if provider == "synthetic" else "preliminary"
    info = make_provider(system, provider).info
    adjustment = d.research_adjustment if d.research_adjustment in info.adjustments else info.adjustments[0]
    params = {"symbols": candidates, "benchmarks": benchmarks, "provider": provider, "feed": info.feed,
              "adjustment": adjustment, "days": lookback, "ingest": ingest, "deep": deep, "deep_max": deep_max,
              "top_n": top_n, "mode": mode, "cutoff": None if cutoff is None else _utc(cutoff).isoformat()}
    run_id = orch.start_run("research", params)
    try:
        # 1. Preparation.
        given = _utc(cutoff) if cutoff is not None else None
        ingestion, corp = {}, {}
        if ingest:
            # Only the series research reads; backfills store the provider's split-adjusted series as well.
            ingestion = ingest_symbols(system, run_id, provider, union, end=given, days=lookback,
                                       adjustments=[adjustment])
            if info.feed in ("sip", "iex"):
                last = (given or pd.Timestamp.now(tz="UTC")).tz_convert(NY).date()
                corp = refresh_corporate_actions(system, run_id, union,
                                                 last - pd.Timedelta(days=lookback + 7), last)
        # 2. Evidence cutoff: the end of preparation for a live run.
        cutoff_ts = given if given is not None else pd.Timestamp.now(tz="UTC")
        # 3. Snapshot. A live run sees only revisions visible at its cutoff; archive research reads today's
        #    archive, counting bars from their completion time, and records the archive vintage.
        snap = system.store.snapshot(
            feed=info.feed, adjustment=adjustment, cutoff=cutoff_ts if mode == "prospective" else None,
            symbols=union, start_day=(cutoff_ts - pd.Timedelta(days=lookback)).tz_convert(NY).strftime("%Y-%m-%d"),
            end_day=cutoff_ts.tz_convert(NY).strftime("%Y-%m-%d"))
        context = {"candidates": candidates, "benchmarks": benchmarks, "provider": provider,
                   "corporate_actions": corp,
                   "ingestion": {s: {k: r.get(k) for k in ("ok", "rows", "new", "revised", "unchanged")}
                                 for s, r in ingestion.items()}}
        if mode == "archive_research":
            context["archive_vintage"] = system.store.vintage(snap)
        orch.pin_snapshot(run_id, snap, mode, cutoff_ts.to_pydatetime(), context)

        # 4. Decisions.
        stamp = cutoff_ts.isoformat()
        integrity = orch.execute_many([orch.submit(run_id, "21", {"symbol": s, "required_tier": required_tier,
                                                                  "cutoff": stamp}) for s in union])
        passed = [f.symbol for f in integrity if f.metrics.get("passed")]
        passed_candidates = [s for s in candidates if s in passed]

        orch.execute(orch.submit(run_id, "12", {"symbols": passed, "cutoff": stamp}))  # planned: recorded as skipped

        orch.execute_many([orch.submit(run_id, "09", {"symbol": s, "cutoff": stamp}) for s in passed_candidates])
        scans = orch.execute(orch.submit(run_id, "08", {"symbols": candidates, "top_n": top_n, "cutoff": stamp}))
        chosen = [f.symbol for f in sorted((f for f in scans if f.metrics.get("eligible")),
                                           key=lambda f: f.metrics.get("rank") or 999)][:top_n]

        research = [orch.submit(run_id, agent, {"symbol": s, "cutoff": stamp}) for s in chosen
                    for agent in ("02", "03", "04")]
        research.append(orch.submit(run_id, "05", {"cutoff": stamp}))
        research.append(orch.submit(run_id, "06", {"symbols": chosen, "cutoff": stamp}))  # planned: skipped
        orch.execute_many(research)

        if deep and chosen:
            day = trade_date or _last_completed_session(system)
            orch.execute_many([orch.submit(run_id, "15", {"symbol": s, "trade_date": day, "cutoff": stamp})
                               for s in chosen[:deep_max]], parallel=False)

        brief = orch.execute(orch.submit(run_id, "01", {"top_n": top_n, "cutoff": stamp}))
        summary = {"mode": mode, "cutoff": stamp, "feed": info.feed, "adjustment": adjustment,
                   "symbols": len(candidates), "benchmarks": len(benchmarks),
                   "ingested": sum(1 for r in ingestion.values() if r.get("ok")),
                   "snapshot_partitions": len(snap.revisions), "integrity_passed": len(passed),
                   "candidates": chosen, "brief_finding": brief[0].finding_id if brief else None}
        orch.finish_run(run_id, "succeeded", summary)
        return {"run_id": run_id, **summary}
    except Exception as exc:
        orch.finish_run(run_id, "failed", error=f"{type(exc).__name__}: {exc}")
        raise


def backfill(system: "System", *, provider: str | None = None, symbols: list[str] | None = None, start=None,
             end=None, adjustments: list[str] | None = None,
             progress: Callable[[str], None] | None = None) -> dict:
    """Resumable history download for the candidates and benchmarks (2.A: five years first, then 2016)."""
    d = system.bundle.settings.data
    provider = provider or d.research_provider
    universe = system.bundle.universe
    symbols = [s.upper() for s in (symbols or [*universe.symbols, *universe.benchmarks])]
    start_ts = _ny_day_start(start or d.backfill_start)
    report = ingest_symbols(system, None, provider, symbols, start=start_ts, end=end, adjustments=adjustments,
                            resume=True, progress=progress, refresh_catalog=True)
    corp = {}
    if make_provider(system, provider).info.feed in ("sip", "iex"):
        corp = refresh_corporate_actions(system, None, symbols, start_ts.tz_convert(NY).date(),
                                         pd.Timestamp.now(tz=NY).date())
    return {"ingestion": report, "corporate_actions": corp}


def _last_completed_session(system: "System") -> str:
    now = pd.Timestamp.now(tz="UTC")
    d = now.tz_convert("America/New_York").date()
    if system.calendar.is_session(d) and system.calendar.bounds(d).close <= now:
        return str(d)
    return str(system.calendar.previous_session(d))
