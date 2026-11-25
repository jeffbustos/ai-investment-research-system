# Trading System: Master Plan

An AI-assisted, multi-agent quantitative trading operation for intraday trading of liquid US equities. It runs paper-first, with deterministic risk controls and human authority over everything that matters.

**Authoritative sources:** the master specification as condensed in [docs/requirements.md](docs/requirements.md), plus the approved decisions in [docs/DECISIONS.md](docs/DECISIONS.md). The design is inspired by specialized multi-agent research (Jordi Visser's public commentary), but it is this project's own design and depends on no external methodology (ADR-007).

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

## Ground rules
- **Live trading is disabled in code** (ADR-004). Paper and simulated execution need explicit configuration and always pass the independent risk engine.
- **Owner approval is needed for:** material expenses, scope changes, risk parameters, brokerage permissions, capital, live authorization, irreversible infrastructure. Everything else gets a reasonable, reversible, logged decision.
- **Component statuses:** planned → in development → implemented → tested → validated. Also blocked and deferred. *Configured* is never reported as *tested*.

## Stages and acceptance criteria

### Stage 1: Foundation and research workflow *(complete, pending owner review; evidence in [docs/STATUS.md](docs/STATUS.md))*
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

### Stage 2: Data and market intelligence
Validation-grade intraday history for the universe (Alpaca, and premium data only with owner approval). Data-source evaluation with verified pricing. Live AI modules for news/catalyst, fundamentals and macro (needs a provider key). Sentiment adapters (StockTwits, last30days). Economic calendar and FRED. Scanner v1 with strategy-specific eligibility. Market intelligence workspace.
- **2.1** At least 12 months of 1-minute history for the universe from a validation-grade source, with at least 99% coverage of expected regular-session minutes (or gaps documented).
- **2.2** Data-source registry entries verified, with price, coverage, latency and licensing confirmed.
- **2.3** At least 95% of AI module runs produce schema-valid output. Cost per run is logged, and the monthly budget holds.
- **2.4** News items carry both publication and event timestamps, plus novelty and materiality labels. Prompt-injection tests pass on real headlines.

### Stage 3: Quantitative research
Event-driven backtester on 1-minute bars with conservative fills: next-bar entries, worst case when the stop and target both fall inside one bar, spread, slippage and fee model. Strategy families with variants A and B. Walk-forward and out-of-sample framework with pre-registered acceptance criteria. Multiple-testing control. Deterministic regime classifier v1. Model-validation reports. Baselines: cash, SPY, a simple rule.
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
4–6 weeks of paper trading, at least 50 trades per variant (or the shortfall documented), net-of-cost results with a haircut on paper fills, maximum drawdown under 15%, AI-vs-non-AI ablation, cost viability review. Deployment criteria documented.

### Stage 7: Optional live deployment
Happens only with separate, explicit owner approval and only after Stage 6 passes. Requires separate live credentials, approved limits, limited exposure and tested emergency controls. Capital never increases automatically. The owner switches it on.

### Stage 8: Expansion
Options (buying only), order flow and positioning with paid data, more strategies (mean reversion, range), swing and long-term automation, infrastructure upgrades when their triggers are met.

## Owner actions pending
| Action | Unblocks |
|---|---|
| SEC identity (name and email): **done 2026-11-24** | Fundamental filings, SEC 8-K news, TradingAgents' SEC requests |
| Alpaca paper account and keys: **done 2026-11-24** | Alpaca historical data (Stage 2), paper trading (Stage 5) |
| Anthropic API key: **done 2026-11-24, AI roles live** | Live AI output for modules 01–05 and 11 |
| FRED API key: **done 2026-11-24** | Macro data for module 05 |
| Confirm the intermediate and slow EMA periods | Strategy research (Stage 3) |
| Approve the pending risk limits ([risk-policy.md](docs/risk-policy.md)) | Paper trading (Stage 5) |
| Choose the investor for the long-term sleeve | Long-term automation |
| Optional: Homebrew + poppler | Congress PDF parsing |
