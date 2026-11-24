# Gap Analysis

This compares three things: the master specification ([requirements.md](requirements.md)), what existed **before Stage 1** (2026-11-24), and the approved decisions ([DECISIONS.md](DECISIONS.md)). It says which stage closes each gap. Current component status lives in [STATUS.md](STATUS.md).

## What existed before Stage 1

| Component | State before Stage 1 | Kept as |
|---|---|---|
| `PLAN.md` v1 (skeleton plan) | Written, superseded | Rewritten as the master roadmap |
| `trader/config.json` | Long-term sleeve settings ($30, 25% cap, paper) | Kept. Settings for the trader skills only |
| Trader skills (11, in `~/.claude/skills`) | Installed, 175 offline tests pass | Reused through adapters (news, analyst first) |
| TradingAgents v0.7.1 (`vendor/`) | Installed in its own environment, 1,412 tests pass, one live run (AAPL, 164 s, ChatGPT plan) | Reused as the deep-research engine (roles 13–15) through an adapter |
| `bin/tradingagents` launcher | Data kept in-project, no update check, ChatGPT plan, gpt-6-luna and gpt-6.2-sol | Called by the adapter |
| `.venv` (Python 3.12) | alpaca-py, anthropic, pandas, pyyaml, python-dotenv, pytest | Extended with duckdb, pyarrow, streamlit, exchange_calendars |
| Tooling | Python 3.12, uv, git, codex. No Homebrew | Unchanged |
| Application code, databases, dashboard | None | Built in Stage 1 |

## Gaps by requirement area

| Req | Specification | Before Stage 1 | Gap | Closed in |
|---|---|---|---|---|
| R1 | Objectives, net profitability, no-trade valid, evidence over AI | Stated in PLAN v1 | Cost-aware measurement framework | 1 (cost register), 3/6 (net metrics) |
| R2 | Intraday US equities, long only, short disabled, configurable universe | Scope agreed | Universe config, short flag | 1 |
| R3 | Modular, event-driven, environments, live isolated | None | Package structure, mode enforcement, live refused in code | 1 |
| R4 | Hierarchy, human authority | Agreed in conversation | Encoded reporting lines and permissions | 1 |
| R5 | 23 functional roles | None (TradingAgents covers parts of 02–05 and 13–15) | Registry with all 23 roles. Most modules come later | 1 (registry, 01–05, 08, 09, 11, 21 partial), 2–5 (rest) |
| R6 | Per-agent prompt and 24-field configuration | None | Configs and prompts | 1 |
| R7 | Structured protocol, evidence labels, expiry, no recursion | None | Pydantic schemas, routing, limits | 1 |
| R8 | 17-step workflow, fast and deep paths | Concept only | Research workflow (Stage 1). Trading paths later | 1 (research), 4–5 (trading) |
| R9 | Trade proposal schema | None | Schema defined now, used later | 1 (schema), 4 (use) |
| R10 | Strategy library, 3 families, A–D comparison | Strategies chosen | Strategy configs (planned), backtester, experiments | 1 (config), 3 (A/B), 4 (C/D) |
| R11 | Transparent scoring, calibration | None | Scanner attention order only | 2–3 |
| R12 | Deterministic risk engine, emergency controls | Limits agreed (PLAN v1) | Engine, settlement and PDT rules, emergency controls. Unapproved limits pending owner | 1 (policy config), 4 (engine) |
| R13 | Data evaluation, classification, provider abstraction | Free IEX chosen | Data-source registry, provider interface, verified pricing | 1 (registry, interface, Yahoo + Alpaca adapters), 2 (evaluation and pricing) |
| R14 | Institutional memory, point-in-time, append-only | None | SQLite schema for all entities, append-only, hash-chained audit | 1 |
| R15 | Controlled improvement, ablation, rollback | None | Process docs. Tooling later | 1 (docs), 3–6 |
| R16 | Rigorous backtesting and validation | None | Backtester and validation suite | 3 |
| R17 | Nine workspaces | None | Streamlit shell with all nine sections, filled in over time | 1 (shell and early content), 2–6 |
| R18 | Exchange-aware schedule | None | Calendar module and schedule config. Scheduler later | 1 (calendar), 5 (scheduler) |
| R19 | Lean Python stack, interfaces, upgrade triggers | Partial `.venv` | Stack install, interfaces, triggers documented | 1 |
| R20 | Cost tracking, budget, viability | Rough tiers discussed | Cost register, AI spend tracking, budget enforcement | 1 |
| R21 | Secrets, untrusted content, fail closed | Keys never in chat (practice) | Redacting logs, untrusted-content wrapping, permission checks | 1 (foundation), 4–5 (execution checks) |
| R22 | Notifications | None | Alert service | 5 |
| R23 | Comprehensive tests | Third-party suites only | Own pytest suite | 1 (foundation tests), each stage after |
| R24 | Phases, deliverables | PLAN v1 | Roadmap with acceptance criteria | 1 |
| R25 | Status register, decision log, approvals | None | STATUS.md, DECISIONS.md | 1 |
| R26 | Adapter-based reuse, no execution authority | Tools installed and reviewed | Adapters with permission limits | 1 |

## Data gaps that block later stages

| Gap | Blocks | Resolution |
|---|---|---|
| No Alpaca keys | Historical intraday data from Alpaca, paper trading | Owner opens the paper account |
| No SEC identity | Fundamental filings data (trader-analyst), SEC 8-K news | Owner provides name and email |
| No Anthropic API key (or other model provider) | Primary AI modules (01–05, 11) run "unavailable" | Owner decides on a provider and key |
| No FRED key | Macro data (05) | Owner gets the free key |
| Free data is IEX-only or unofficial (Yahoo) | Trustworthy VWAP and relative-volume research | Validation-grade history (Stage 2–3). Purchase needs owner approval |
| No Level 2 or options data | Roles 07 and 10 (full versions) | Deferred. Paid data needs owner approval |
