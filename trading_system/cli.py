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


def cmd_ingest(args) -> int:
    from .orchestration.workflows import ingest_symbols
    s = _system()
    symbols = args.symbols or s.bundle.universe.symbols
    print(json.dumps(ingest_symbols(s, None, args.provider, symbols, args.days), indent=2))
    return 0


def cmd_research(args) -> int:
    from .orchestration.workflows import run_research_workflow
    s = _system()
    result = run_research_workflow(s, symbols=args.symbols, provider=args.provider, days=args.days,
                                   ingest=not args.no_ingest, deep=args.deep, deep_max=args.deep_max, top_n=args.top_n,
                                   trade_date=args.trade_date)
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
    ap = argparse.ArgumentParser(prog="trading_system", description="Multi-agent trading system (Stage 1, research)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="create databases, register roles, record config versions").set_defaults(fn=cmd_init)
    sub.add_parser("agents", help="list the 23 roles").set_defaults(fn=cmd_agents)
    p = sub.add_parser("ingest", help="fetch and store 1-minute bars")
    p.add_argument("symbols", nargs="*")
    p.add_argument("--provider", default="yahoo", choices=["yahoo", "synthetic", "alpaca_iex", "alpaca_sip"])
    p.add_argument("--days", type=int, default=28)
    p.set_defaults(fn=cmd_ingest)
    p = sub.add_parser("research", help="run the end-to-end research workflow")
    p.add_argument("symbols", nargs="*")
    p.add_argument("--provider", default="yahoo", choices=["yahoo", "synthetic", "alpaca_iex", "alpaca_sip"])
    p.add_argument("--days", type=int, default=28)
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
