# Trading System: Master Plan

An AI-assisted, multi-agent quantitative trading operation for intraday trading of liquid US equities. It runs paper-first, with deterministic risk controls and human authority over everything that matters.

**Authoritative sources:** the master specification as condensed in [docs/requirements.md](docs/requirements.md), plus the approved decisions in [docs/DECISIONS.md](docs/DECISIONS.md). The design is inspired by specialized multi-agent research (Jordi Visser's public commentary), but it is this project's own design and depends on no external methodology (ADR-007).

**Precedence (ADR-045):** approved decisions in [docs/DECISIONS.md](docs/DECISIONS.md) come first. Next, an approved detailed stage plan governs its stage's scope, work items and acceptance criteria: for Stage 2, [docs/stage-2-plan.md](docs/stage-2-plan.md). This file summarizes each stage and must match its detailed plan; where they differ, the detailed plan wins and this file is corrected.

| Document | Purpose |
|---|---|
| [docs/requirements.md](docs/requirements.md) | Master requirements catalog (R1–R26) |
| [docs/gap-analysis.md](docs/gap-analysis.md) | Specification vs. pre-Stage-1 state vs. decisions |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Architectural decision log |
| [docs/STATUS.md](docs/STATUS.md) | Status register: every component, its status and test evidence |
| [docs/architecture.md](docs/architecture.md) | Architecture, hierarchy, workflows, interfaces, security, upgrade triggers |
| [docs/agents.md](docs/agents.md) | Agent registry, permissions, AI vs. deterministic split |
| [docs/data-sources.md](docs/data-sources.md) | Data sources and their classification (preliminary / validation / execution) |
| [docs/strategies.md](docs/strategies.md) | Strategy families and the A–D experiment design |
| [docs/risk-policy.md](docs/risk-policy.md) | Risk limits (approved and pending), account rules, emergency controls |
| [docs/validation.md](docs/validation.md) | Validation requirements and acceptance gates |
| [docs/costs.md](docs/costs.md) | Cost register and usage-level estimates |
| [docs/stage-2-plan.md](docs/stage-2-plan.md) | Detailed Stage 2 plan: ten work items, acceptance criteria, tests, sequence |
| [docs/backlog.md](docs/backlog.md) | Later-stage work and registered research hypotheses |

## Ground rules
- **Live trading is disabled in code** (ADR-004). Paper and simulated execution need explicit configuration and always pass the independent risk engine.
- **Owner approval is needed for:** material expenses, scope changes, risk parameters, brokerage permissions, capital, live authorization, irreversible infrastructure. Everything else gets a reasonable, reversible, logged decision.
- **Component statuses:** planned → in development → implemented → tested → validated. Also blocked and deferred. *Configured* is never reported as *tested*.

## Stages and acceptance criteria

### Stage 1: Foundation and research workflow *(accepted 2026-11-24 as an infrastructure milestone, ADR-030. No trading strategy has been validated. Evidence in [docs/STATUS.md](docs/STATUS.md))*
Deliverables: 23-role registry, initial AI module configs and prompts, adapters for TradingAgents and the trader skills, permissions and message schemas, orchestrator with persistent workflow state, SQLite + DuckDB/Parquet storage, market data ingestion and integrity checks, indicator engine, Streamlit workspace shell (nine sections), logging, configuration management, cost tracking, automated tests, an end-to-end research workflow.

| # | Acceptance criterion |
|---|---|
| 1.1 | All 23 roles are defined with every §7 field, loaded into the database, and pass registry validation (unique IDs, valid reporting lines, only role 17 can execute and only in paper mode, no role can change risk limits or enable live trading) |
| 1.2 | The six primary AI modules (01, 02, 03, 04, 05, 11) have prompts and budgets. Each returns either a schema-valid finding or an explicit "unavailable" finding with a reason, never fabricated content. Tested with offline and fake providers |
| 1.3 | TradingAgents and trader-skill adapters return findings only. Their tests pass with mocked subprocesses, and they have no path to orders |
| 1.4 | Permission tests pass: AI roles cannot send order instructions, task depth, count, message and budget limits are enforced, external content is wrapped as untrusted |
| 1.5 | Workflow runs, tasks, messages and findings persist. An interrupted run can be resumed (tested) |
| 1.6 | Storage tests pass: append-only tables reject updates and deletes, the audit hash chain verifies, market data round-trips through Parquet/DuckDB, re-ingesting is idempotent |
| 1.7 | Ingestion works from at least one real free source (Yahoo, preliminary) and the synthetic generator. Integrity checks cover at least 10 check types with tests, and incidents are stored |
| 1.8 | Indicators (3 EMAs, session VWAP with ±1/±2 bands, RSI 14, ATR 14, time-of-day relative volume, 5/15/30-minute opening ranges, prior-session high/low/close, premarket high/low, 1→5→15-minute resampling) match hand-computed reference values. Look-ahead tests pass |
| 1.9 | All nine workspace sections load without errors (Streamlit AppTest) and read storage only |
| 1.10 | JSON logs redact secrets, configuration versions are recorded, AI spending is tracked and the monthly budget enforced (tested), and the cost register is reportable |
| 1.11 | The full pytest suite passes and repeated runs give identical results |
| 1.12 | An end-to-end research workflow runs on real preliminary data: ingest → integrity → indicators → scan → research modules → CIO brief → stored → visible in the dashboard |

### Stage 2: Data and market intelligence *(in progress. 2.A implemented and tested, acceptance pending. Evidence in [docs/STATUS.md](docs/STATUS.md))*
Detailed plan: [docs/stage-2-plan.md](docs/stage-2-plan.md), approved by the owner on 2026-11-24 after seven independent Codex review rounds (ADR-037, ADR-039). It adds five cross-cutting contracts: feed isolation, immutable revisions with pinned snapshots, point-in-time cutoffs, verification authority, and AI cost accounting. Exactly ten work items: 2.A SIP data foundation (Alpaca SIP primary, ADR-029; all available history with five years first, ADR-031), 2.B financial-accuracy checks, 2.C news and catalyst records (news-first and market-first detection), 2.D forward observation log, 2.E structured brief inputs and metric definitions, 2.F deep research off the critical path, 2.G strategy-specific scanning, 2.H macro, calendars and light sentiment, 2.I IEX vs SIP comparison, 2.J documentation.
Exit criteria, copied from [docs/stage-2-plan.md](docs/stage-2-plan.md), which governs if the two ever differ:
- **2.1** Five years of SIP 1-minute history for all 13 symbols (10 stocks plus SPY, QQQ, SMH). Coverage, against expected sessions from the calendar (including zero-row sessions) and 390 regular minutes per full session, is at least 99% per instrument and session, or every gap is documented and classified. Conventions documented. (How this relates to the 2.A acceptance wording is in [docs/stage-2-plan.md](docs/stage-2-plan.md) under 2.A, pending owner confirmation.)
- **2.2** Data-source registry entries verified for price, coverage, latency (including the 15-minute SIP delay) and licensing, news and corporate-action sources included.
- **2.3** At least 95% schema-valid AI outputs by the C5 definition, reported separately from accuracy on an independently labeled set; every billable attempt, including refusals and malformed responses, is in the cost log; the monthly cap holds under concurrency, large inputs and timeouts.
- **2.4** News items carry event, publication, first-detection and retrieval times, plus novelty and materiality labels; verified catalysts carry a claim-specific verification record and time; injection tests pass on real headlines.
- **2.5** The forward observation log runs in prospective mode with frozen input manifests; outcomes are stored separately, labeled by return type, with pinned baseline and endpoint revisions, pending outcomes completed on arrival and missing outcomes declared only after the deadline.
- **2.6** The financial-accuracy checks flag the NVDA case automatically as a diagnostic mismatch, and the like-for-like fixture drives quality verdicts.
- **2.7** The C1 to C5 contract tests pass.
- **2.8** The full test suite passes; the status register and handoff package are updated.

### Stage 3: Quantitative research
Event-driven backtester on 1-minute bars with conservative fills: next-bar entries, worst case when the stop and target both fall inside one bar, spread, slippage and fee model. Strategy families with variants A and B. Walk-forward and out-of-sample framework with pre-registered acceptance criteria. Multiple-testing control. Deterministic regime classifier v1. Model-validation reports. Baselines: cash, SPY, a simple rule. Before the backtester is built: a focused source review of QuantDinger's statistical validation and LEAN's execution and cost models, preferring established statistical libraries (R16.8). Provisional portfolio and risk assumptions are fixed before portfolio-level backtests (R16.7). Any broader research universe uses point-in-time constituents (R16.6). Historical AI experiments count as exploratory only (R16.5). Details in [docs/backlog.md](docs/backlog.md).
- **3.1** Backtests are reproducible: identical results from identical inputs.
- **3.2** Acceptance criteria are written and fixed before out-of-sample evaluation.
- **3.3** Every strategy variant has a validation report: costs, sensitivity, out-of-sample results, sample size, limitations.
- **3.4** The regime classifier uses no future information (test).

### Stage 4: Decision and risk
Bull and bear research (bear first and independent). Portfolio manager synthesis. Trade proposals in use. Deterministic risk engine covering every R12 control, including cash-settlement or PDT rules. Emergency controls. Variants C and D runnable.
- **4.1** Every configured limit has a test that blocks a violation. Paper trading refuses to start while any required limit is null or unapproved.
- **4.2** Every emergency control is tested.
- **4.3** Proposals with missing estimates carry explicit unavailable or unvalidated states. Expired proposals are never executable.

### Stage 5: Paper trading
Alpaca paper integration, idempotent orders, reconciliation, position manager, flat by the close, notifications, a scheduler that follows the market calendar, live dashboards, trade journal.
- **5.1** Ten consecutive sessions with zero unreconciled orders or positions.
- **5.2** No duplicate orders under fault injection (restart, network loss).
- **5.3** Emergency procedures exercised on paper.

### Stage 6: Performance validation
4–6 weeks of paper trading, at least 50 trades per variant (or the shortfall documented), net-of-cost results with a haircut on paper fills, maximum drawdown under 15% (to be reconciled with the 10% kill switch, ADR-033), AI-vs-non-AI ablation with prospective evidence weighted above historical experiments, TradingAgents treatment comparison (ADR-032), cost viability review. Deployment criteria documented.

### Stage 7: Optional live deployment
Happens only with separate, explicit owner approval and only after Stage 6 passes. Requires separate live credentials, approved limits, limited exposure and tested emergency controls. Capital never increases automatically. The owner switches it on.

### Stage 8: Expansion
Options (buying only), order flow and positioning with paid data, more strategies (mean reversion, range), swing strategies as a separate category (ADR-035), the long-term sleeve (deferred until automated intraday paper trading works, ADR-034), infrastructure upgrades when their triggers are met.

## Owner actions pending
| Action | Unblocks |
|---|---|
| SEC identity (name and email): **done 2026-11-24** | Fundamental filings, SEC 8-K news, TradingAgents' SEC requests |
| Alpaca paper account and keys: **done 2026-11-24** | Alpaca historical data (Stage 2), paper trading (Stage 5) |
| Anthropic API key: **done 2026-11-24, AI roles live** | Live AI output for modules 01–05 and 11 |
| FRED API key: **done 2026-11-24** | Macro data for module 05 |
| Confirm the intermediate and slow EMA periods | Strategy research (Stage 3) |
| Approve the Stage 2 plan after the Codex review: **done 2026-11-24** (ADR-039) | Stage 2 implementation |
| Choose who labels the headline evaluation set, and its size | Item 2.C accuracy evaluation |
| Decide whether the long-term sleeve's 30% stays reserved | The equity base for the 1% per-trade risk limit |
| Should session volume and VWAP include the 16:00 close-boundary bar (closing auction)? Until decided it is stored separately and excluded ([stage-2-plan.md](docs/stage-2-plan.md) question 4) | 2.A conventions review, 2.G qualification VWAP and gap reference |
| Confirm the per-session reading of the 2.A coverage acceptance ([stage-2-plan.md](docs/stage-2-plan.md), 2.A) | 2.A acceptance |
| Approve the 11 remaining risk limits and reconcile the 15% live-readiness bar ([risk-policy.md](docs/risk-policy.md)) | Paper trading (Stage 5) |
| Choose the investor for the long-term sleeve (deferred, ADR-034) | Long-term automation |
| Optional: Homebrew + poppler | Congress PDF parsing |
