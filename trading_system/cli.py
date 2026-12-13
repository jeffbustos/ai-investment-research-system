"""Command-line interface: python -m trading_system <command>."""

from __future__ import annotations

import argparse
import json
import sys

from .schemas import AIMode


def _system(console: bool = True):
    from .system import build_system
    return build_system(console_logs=console)


def cmd_init(args) -> int:
    from .system import initialize
    s = _system()
    print(json.dumps(initialize(s), indent=2))
    return 0


def cmd_agents(args) -> int:
    from .registry import AgentRegistry
    reg = AgentRegistry.load()
    print(f"{'ID':<3} {'Role':<46} {'Implementation':<14} {'AI':<10} {'Status':<15} Stage")
    for a in reg:
        print(f"{a.id:<3} {a.name[:46]:<46} {a.implementation.value:<14} {a.ai_mode.value:<10} "
              f"{a.status.value:<15} {a.stage}")
    print(f"\n{len(reg)} roles; primary AI: {', '.join(a.id for a in reg.by_ai_mode(AIMode.PRIMARY))}; "
          f"on demand: {', '.join(a.id for a in reg.by_ai_mode(AIMode.ON_DEMAND))}")
    return 0


PROVIDERS = ["alpaca_sip", "alpaca_iex", "yahoo", "synthetic"]


def _universe(s) -> list[str]:
    u = s.bundle.universe
    return [*u.symbols, *[b for b in u.benchmarks if b not in u.symbols]]


def cmd_ingest(args) -> int:
    from .orchestration.workflows import ingest_symbols
    s = _system()
    provider = args.provider or s.bundle.settings.data.research_provider
    symbols = args.symbols or _universe(s)
    print(json.dumps(ingest_symbols(s, None, provider, symbols, days=args.days, refresh_catalog=True), indent=2))
    return 0


def cmd_backfill(args) -> int:
    """Resumable SIP history download (2.A). Safe to stop and rerun: finished months are skipped."""
    from .orchestration.workflows import backfill
    s = _system(console=False)
    result = backfill(s, provider=args.provider, symbols=args.symbols or None, start=args.start, end=args.end,
                      progress=lambda line: print(line, flush=True))
    totals = {k: sum(r[k] for r in result["ingestion"].values()) for k in ("rows", "new", "revised", "unchanged",
                                                                           "chunks_skipped")}
    failed = {sym: r["errors"] for sym, r in result["ingestion"].items() if not r["ok"]}
    print(json.dumps({"totals": totals, "failed": failed, "corporate_actions": result["corporate_actions"]},
                     indent=2))
    return 0 if not failed else 1


def _md(df) -> str:
    """A pandas frame as a Markdown table (no extra dependency)."""
    frame = df.reset_index()
    cols = [str(c) for c in frame.columns]
    rows = [" | ".join(str(v) for v in r) for r in frame.itertuples(index=False)]
    return "\n".join(["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)] + [f"| {r} |" for r in rows])


def cmd_coverage(args) -> int:
    """Coverage report per symbol and session against the exchange calendar (2.A)."""
    from .paths import project_root
    s = _system(console=False)
    d = s.bundle.settings.data
    feed = args.feed or "sip"
    adjustment = args.adjustment or d.research_adjustment
    symbols = args.symbols or _universe(s)
    start = args.start or d.backfill_start
    import pandas as pd
    end = args.end or str(s.calendar.previous_session(pd.Timestamp.now(tz="America/New_York").date()))
    report = s.store.coverage_report(s.calendar, feed=feed, adjustment=adjustment, symbols=symbols, start=start,
                                     end=end)
    out_dir = project_root() / "data" / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"coverage-{feed}-{adjustment}-{start}-to-{end}.csv"
    report.to_csv(path, index=False)
    if report.empty:
        print("no sessions in range")
        return 0
    by_symbol = report.groupby("symbol").agg(sessions=("session", "count"), expected=("expected_regular", "sum"),
                                             present=("present_regular", "sum"),
                                             zero_row_sessions=("status", lambda x: int((x == "zero_rows").sum())),
                                             shortfall_sessions=("status", lambda x: int((x != "complete").sum())),
                                             close_boundary=("close_boundary_present", "mean"))
    by_symbol["coverage_pct"] = (100 * by_symbol["present"] / by_symbol["expected"]).round(3)
    by_symbol["meets_99pct"] = by_symbol["coverage_pct"] >= 99.0
    by_symbol["close_boundary"] = (100 * by_symbol["close_boundary"]).round(1)
    by_year = report.pivot_table(index="symbol", columns="year", values=["present_regular", "expected_regular"],
                                 aggfunc="sum")
    by_year = (100 * by_year["present_regular"] / by_year["expected_regular"]).round(2)
    by_type = report.assign(session_type=report["early_close"].map({True: "early close", False: "full day"})) \
        .groupby(["session_type"]).agg(sessions=("session", "nunique"), expected=("expected_regular", "sum"),
                                       present=("present_regular", "sum"))
    by_type["coverage_pct"] = (100 * by_type["present"] / by_type["expected"]).round(3)
    shortfalls = report[report["status"] != "complete"]
    by_class = shortfalls.groupby(["status"]).agg(sessions=("session", "count"),
                                                  missing_minutes=("missing_minutes", "sum"))
    lines = [f"# Coverage {feed}/{adjustment}, {start} to {end}", "",
             "Regular minutes against the exchange calendar (390 a session, fewer on early closes). The 16:00 "
             "close-boundary bar is tracked apart. Per-session detail with each shortfall's classification and "
             f"evidence: `{path.name}`.", "", "## By symbol", "", _md(by_symbol), "",
             "## By year (% of expected regular minutes)", "", _md(by_year), "", "## By session type", "",
             _md(by_type), "", "## Shortfall sessions by classification", "",
             _md(by_class) if not by_class.empty else "None.", ""]
    md = path.with_suffix(".md")
    md.write_text("\n".join(lines))
    print("\n".join(lines))
    return 0


def cmd_coverage_verify(args) -> int:
    """Check every missing minute in a coverage report against the provider's trades (2.A, ADR-046)."""
    from pathlib import Path
    import pandas as pd
    from .data.coverage_verify import verify_shortfalls
    from .data.providers import get_provider
    s = _system(console=False)
    report_path = Path(args.report)
    report = pd.read_csv(report_path, dtype={"missing_offsets": str}, keep_default_na=False)
    feed = args.feed or "sip"
    provider = get_provider(f"alpaca_{feed}", calendar=s.calendar,
                            delay_seconds=s.bundle.settings.data.feed_delay_seconds.get(feed))
    stem = report_path.with_suffix("")
    checkpoint = stem.parent / f"{stem.name}-verify-checkpoint.jsonl"

    def progress(i, n):
        if i % 25 == 0 or i == n:
            print(f"  {i}/{n} sessions", file=sys.stderr, flush=True)
    v = verify_shortfalls(report, provider.fetch_trades, s.calendar, checkpoint=checkpoint, progress=progress)
    v.minutes.to_csv(stem.parent / f"{stem.name}-verified-minutes.csv", index=False)
    v.sessions.to_csv(stem.parent / f"{stem.name}-verified-sessions.csv", index=False)
    sess = v.sessions
    below = sess[sess["coverage"] < 0.99]
    lines = [f"# Trade-level verification of {report_path.name}", "",
             f"{len(sess)} shortfall sessions and {len(v.minutes)} missing minutes checked against {feed.upper()} "
             "trades. Per-minute evidence: `" + f"{stem.name}-verified-minutes.csv" + "`.", "",
             "## Missing minutes by class", "",
             _md(v.minutes.groupby("minute_class").agg(minutes=("offset", "count"), trades=("trades", "sum"),
                                                        volume=("volume", "sum"))), "",
             "## Shortfall sessions by verified class (all / below 99%)", "",
             _md(pd.DataFrame({"all": sess.groupby("verified_class").size(),
                               "below_99pct": below.groupby("verified_class").size()}).fillna(0).astype(int)), "",
             "## Sessions below 99% by symbol and verified class", "",
             _md(below.pivot_table(index="symbol", columns="verified_class", values="session", aggfunc="count",
                                   fill_value=0)) if len(below) else "None.", ""]
    serious = sess[sess["verified_class"] != "inactivity_no_price_setting_trade"]
    lines += ["## Sessions with minutes that had no trades or an unexplained missing bar", "",
              _md(serious.set_index(["symbol", "session"])) if len(serious) else "None.", ""]
    md = stem.parent / f"{stem.name}-verified.md"
    md.write_text("\n".join(lines))
    print("\n".join(lines))
    return 0


def cmd_migrate_legacy(args) -> int:
    """Move the Stage 1 store to a read-only, checksummed archive and import its rows as feed=yahoo,
    adjustment=unknown (C1)."""
    s = _system(console=False)
    inventory = s.store.legacy_inventory()
    print(json.dumps({"inventory": inventory}, indent=2))
    if args.dry_run:
        return 0
    result = s.store.migrate_legacy(s.calendar)
    s.db.audit("operator", "legacy_market_data_migrated", "market_data", "legacy-v1", result)
    print(json.dumps(result, indent=2, default=str))
    return 0


def cmd_corporate_actions(args) -> int:
    from .orchestration.workflows import refresh_corporate_actions
    import pandas as pd
    s = _system(console=False)
    d = s.bundle.settings.data
    symbols = args.symbols or _universe(s)
    start = pd.Timestamp(args.start or d.backfill_start).date()
    end = pd.Timestamp(args.end).date() if args.end else pd.Timestamp.now(tz="America/New_York").date()
    print(json.dumps(refresh_corporate_actions(s, None, symbols, start, end), indent=2))
    return 0


def cmd_research(args) -> int:
    from .orchestration.workflows import run_research_workflow
    s = _system()
    result = run_research_workflow(s, symbols=args.symbols or None, provider=args.provider, days=args.days,
                                   ingest=not args.no_ingest, deep=args.deep, deep_max=args.deep_max, top_n=args.top_n,
                                   cutoff=args.cutoff, trade_date=args.trade_date)
    brief = s.db.query("SELECT body FROM findings WHERE finding_id=?", (result.get("brief_finding"),))
    print(json.dumps(result, indent=2))
    if brief:
        print("\n" + json.loads(brief[0]["body"])["summary"])
    return 0


def cmd_costs(args) -> int:
    s = _system()
    print(json.dumps(s.costs.monthly_report(), indent=2, default=str))
    return 0


def cmd_verify_audit(args) -> int:
    s = _system()
    ok, bad = s.db.verify_audit_chain()
    print("audit chain intact" if ok else f"audit chain BROKEN at entry {bad}")
    return 0 if ok else 1


def cmd_dashboard(args) -> int:
    import subprocess
    from .paths import project_root
    return subprocess.call([sys.executable, "-m", "streamlit", "run", str(project_root() / "dashboard" / "app.py")],
                           cwd=str(project_root()))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="trading_system", description="Multi-agent trading system (research)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="create databases, register roles, record config versions").set_defaults(fn=cmd_init)
    sub.add_parser("agents", help="list the 23 roles").set_defaults(fn=cmd_agents)
    p = sub.add_parser("ingest", help="fetch and store 1-minute bars (default: SIP, candidates and benchmarks)")
    p.add_argument("symbols", nargs="*")
    p.add_argument("--provider", choices=PROVIDERS, help="default: settings.data.research_provider (alpaca_sip)")
    p.add_argument("--days", type=int, help="calendar days back (default: settings.data.research_lookback_days)")
    p.set_defaults(fn=cmd_ingest)
    p = sub.add_parser("backfill", help="resumable history download (default: SIP from settings.data.backfill_start)")
    p.add_argument("symbols", nargs="*")
    p.add_argument("--provider", choices=PROVIDERS)
    p.add_argument("--start", help="YYYY-MM-DD (New York date)")
    p.add_argument("--end", help="ISO time; default now (requests still end before the delayed window)")
    p.set_defaults(fn=cmd_backfill)
    p = sub.add_parser("coverage", help="coverage report against the exchange calendar")
    p.add_argument("symbols", nargs="*")
    p.add_argument("--feed", choices=["sip", "iex", "yahoo", "synthetic"])
    p.add_argument("--adjustment", choices=["raw", "split", "unknown"])
    p.add_argument("--start")
    p.add_argument("--end")
    p.set_defaults(fn=cmd_coverage)
    p = sub.add_parser("coverage-verify", help="check a coverage report's missing minutes against trades")
    p.add_argument("report", help="per-session coverage CSV written by the coverage command")
    p.add_argument("--feed", choices=["sip", "iex"])
    p.set_defaults(fn=cmd_coverage_verify)
    p = sub.add_parser("migrate-legacy", help="archive the Stage 1 store and import it as yahoo/unknown")
    p.add_argument("--dry-run", action="store_true", help="print the inventory only")
    p.set_defaults(fn=cmd_migrate_legacy)
    p = sub.add_parser("corporate-actions", help="fetch and version corporate actions")
    p.add_argument("symbols", nargs="*")
    p.add_argument("--start")
    p.add_argument("--end")
    p.set_defaults(fn=cmd_corporate_actions)
    p = sub.add_parser("research", help="run the end-to-end research workflow")
    p.add_argument("symbols", nargs="*")
    p.add_argument("--provider", choices=PROVIDERS, help="default: settings.data.research_provider (alpaca_sip)")
    p.add_argument("--days", type=int)
    p.add_argument("--cutoff", help="historical evidence cutoff (ISO time); the run is labeled archive research")
    p.add_argument("--no-ingest", action="store_true")
    p.add_argument("--top-n", type=int, default=2)
    p.add_argument("--deep", action="store_true", help="run TradingAgents deep research (ChatGPT plan, ~3 min each)")
    p.add_argument("--deep-max", type=int, default=1)
    p.add_argument("--trade-date")
    p.set_defaults(fn=cmd_research)
    sub.add_parser("costs", help="monthly cost report").set_defaults(fn=cmd_costs)
    sub.add_parser("verify-audit", help="verify the audit hash chain").set_defaults(fn=cmd_verify_audit)
    sub.add_parser("dashboard", help="open the Streamlit workspace").set_defaults(fn=cmd_dashboard)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
