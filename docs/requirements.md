# Master Requirements Catalog

Source: the owner's master specification "Autonomous multi-agent quantitative trading system" (sections §1–§28) and the refinements the owner approved on 2026-11-24 (Q1–Q5). Each requirement is condensed and given an ID. [gap-analysis.md](gap-analysis.md), [STATUS.md](STATUS.md) and [DECISIONS.md](DECISIONS.md) refer to these IDs.

## R1 Mandate and objectives (§1–2, Q1)
- **R1.1** Build an AI-assisted multi-agent quantitative trading operation for intraday trading of US equities. It works like a miniature institutional firm: research, opportunity identification, strategy development, trade proposals, risk management, simulated execution and self-evaluation.
- **R1.2** Primary objective: statistically defensible opportunities and maximum long-term risk-adjusted **net** profitability. Net means after commissions, regulatory fees, spreads, slippage, financing, market data, AI inference and operating costs.
- **R1.3** Secondary objectives: preserve capital, avoid unnecessary losses, minimize false positives, adapt to regimes, improve timing, reduce bias, minimize costs and slippage, keep decisions fully transparent, evaluate continuously, find weak agents, keep reliable institutional memory, keep infrastructure and inference costs low, stay expandable.
- **R1.4** Trading frequency is not an objective. Holding cash and taking no trade are valid decisions.
- **R1.5** AI strategies are not presumed better than conventional ones. Superiority requires empirical evidence.
- **R1.6** Conceptual inspiration: specialized multi-agent research, as discussed publicly by Jordi Visser. This is inspiration only. There is no external methodology, document, framework or implementation to locate, reproduce or depend on. The inspiring principles are already part of this specification:
  - specialized agents with distinct responsibilities
  - independent fundamental, technical, sentiment, news and macro analysis
  - continuous monitoring and systematic opportunity identification
  - coordinated research and decision workflows
  - quantitative strategy development and validation
  - independent risk management
  - persistent research and performance records
  - evidence-based improvement

  The 23-role architecture, strategies, indicators, workspace, stack and workflows are this project's own design. **This catalog and the approved decisions are the authoritative requirements.** The 23 roles are functional capabilities, not 23 continuously running models. The goal is a coordinated research and trading operation, not as many language models as possible.

## R2 Initial scope (§3)
- **R2.1** US equities, intraday, highly liquid stocks, regular-hours trading, premarket and after-hours research, multiple timeframes, long positions. Short selling is built but disabled until separately approved and validated. Real-time paper trading, historical backtesting, automated opportunity identification and simulated trade management.
- **R2.2** Configurable universe that scales from a watchlist to thousands of symbols. No fixed limit.
- **R2.3** The architecture supports later swing trading, ETFs, options, futures, international equities, crypto, market-neutral strategies, statistical arbitrage and multi-asset portfolios, without requiring them now.
- **R2.4** Owner decisions in force: a small experimental account (size configured in `config/risk.yaml`), a 70% intraday/swing and 30% long-term split, a cash account, and options (buying calls and puts only) in a later phase.
- **R2.5** (2026-11-24) Swing trading is a separate strategy category with its own validation and overnight-risk requirements (ADR-035). The long-term sleeve concept stays, but its implementation waits until automated intraday paper trading works (ADR-034). $100 remains the initial stake (ADR-036).

## R3 Architecture principles (§4)
- **R3.1** Modular, independent responsibilities, event-driven, asynchronous, persistent memory, centralized orchestration, independent risk management, structured communication, role-based access, reproducible research, comprehensive logging, decision attribution, fault tolerance, data integrity, configurable strategies and risk, provider independence, human supervisory authority.
- **R3.2** No single-provider lock-in for AI, brokerage, market data or framework.
- **R3.3** Separate development, research, backtesting, paper and live environments. **Live is disabled by default and isolated.**

## R4 Organizational hierarchy (§5)
- **R4.1** Human owner → chief investment officer / orchestrator → departments: market intelligence, quantitative research, investment research and portfolio management, independent risk management, trading execution and position management, performance evaluation and model validation, data integrity, infrastructure and compliance.
- **R4.2** Research runs concurrently. The portfolio manager synthesizes. Risk evaluates every proposal. Execution acts only on valid, authorized instructions that pass deterministic risk controls. The human has final authority over capital, deployment, permissions, strategies and configuration.

## R5 Functional roles (§6)
| ID | Role | Key requirements |
|---|---|---|
| 01 | Chief investment officer / orchestrator | Coordinates agents, priorities, activation, compute, conflicts, daily plans, mandates, escalation, cost control. **Must not override risk controls, expand its own permissions or activate live trading.** |
| 02 | Fundamental analyst | Financial statements, growth, profitability, free cash flow, leverage, valuation, estimates and revisions, guidance, competition, management and incentives, insiders, institutions, corporate actions, distress and dilution. Structured assessments with citations, timestamps and uncertainty. Emphasis on near-term catalysts for intraday use. |
| 03 | News and catalyst analyst | Breaking news, filings, earnings, transcripts, rating and price-target changes, products, M&A, regulation, litigation, restructuring, buybacks, capital raises, scheduled events. Rates novelty, credibility, materiality and timing, and whether news is anticipated, partly priced in or unexpected. Separates publication time from event time. Flags rumors and conflicts. |
| 04 | Sentiment analyst | News, X, Reddit, StockTwits, commentary, positioning, short interest. Direction, intensity, change, dispersion, attention, narrative shifts, sentiment/price divergence. Accounts for bots, manipulation and low-quality sources. Popularity is not merit. |
| 05 | Macroeconomic analyst | Fed, rates, yields, curve, inflation, employment, growth, spending, calendars, liquidity, currencies, commodities, geopolitics, fiscal policy, global equities, sector rotation, indices. Flags scheduled events that can invalidate intraday assumptions. |
| 06 | Behavioral finance analyst | Psychology, fear and greed, panic, euphoria, herding, over- and under-reaction, biases, capitulation, squeezes, exhaustion. Treats explanations as testable hypotheses. Does not duplicate sentiment, catalyst, technical or order-flow work. |
| 07 | Derivatives and positioning analyst | Options volume and open interest, put/call ratios, implied vs historical volatility, skew, expirations, unusual activity, estimated gamma and dealer positioning, short interest, borrow conditions. Separates observed data from inferred estimates. Does not require options trading. |
| 08 | Market scanner | Continuous scans for gaps, relative volume, relative strength and weakness, volatility, breakouts, liquidity, spreads, momentum, catalysts. Custom criteria and strategy-specific ranking, never percentage move alone. Excludes names that fail liquidity, data or risk requirements. Plain algorithms, with AI only for relevant hits. |
| 09 | Technical analyst | 15-minute trend and structure, 5-minute setup, 1-minute timing. Three configurable EMAs including an 8-period. Session VWAP with configurable bands (±1/±2 SD). RSI, ATR, time-of-day relative volume, support and resistance, opening range, prior-session and premarket levels, gaps, structure. **Indicators are computed by code. AI never fabricates values.** Alternative configurations are tested. |
| 10 | Order flow and microstructure analyst | Level 1 and Level 2 quotes, time and sales, spreads, imbalance, depth, pressure, trade size and frequency, absorption. Judges whether flow supports or contradicts a trade and whether slippage risk makes it unattractive. Acknowledges partial coverage, hidden liquidity and delayed feeds. Streaming algorithms. |
| 11 | Quantitative strategist | Statistical modeling, probability estimation, feature engineering, strategy development, backtesting, sensitivity, expectancy, selection, portfolio evaluation. Realistic costs. No curve fitting. No precise win rates without calibration. |
| 12 | Market regime analyst | Trend, range, low- and high-volatility, risk-on/off, rotation, liquidation, catalyst-driven and abnormal regimes, at market, sector and security level. Strategy-regime fit, uncertainty, transitions. No future information in historical labels. |
| 13 | Bull researcher | Strongest evidence-based case, required assumptions, entry, invalidation, time horizon. Independent of other agents' recommendations. |
| 14 | Bear researcher | Independent challenge: contradictory evidence, hidden risks, crowding, failure rates, alternative explanations. **Writes findings before reading the bull case.** Rigorous, not automatically pessimistic. |
| 15 | Portfolio manager | Synthesis, conflict resolution, ranking, capital and opportunity cost, correlations, complete structured proposal, no-trade option. No majority voting. Weights verified evidence and strategy-specific history. Never executes or overrides risk. |
| 16 | Independent risk manager | Authority to reject. Sizing, exposure, per-trade risk, daily, weekly and monthly loss limits, concentration, correlation, volatility, liquidity, buying power, leverage, order size, stops, slippage, overnight and event risk, restrictions. **Deterministic enforcement outside the AI layer.** Can reject, halt, cancel and trigger emergency procedures. The owner configures all parameters. It never invents a risk tolerance. |
| 17 | Execution trader | Validates and submits authorized orders. Tracks status, partial fills, rejections, slippage and connectivity. Reconciles, prevents duplicates, cancels and replaces. Deterministic, idempotent, persistent order state. Paper first. Extra authorization required for live. **Never executes unstructured AI text.** |
| 18 | Position manager | Stops, targets, trailing stops, partial exits, holding periods, invalidation, closing procedures, no unauthorized overnight exposure. Every adjustment passes the risk engine. No averaging down unless it is a separately validated strategy behavior. |
| 19 | Performance analyst | Trade journal. Profit and loss, returns, win rate, average win and loss, profit factor, expectancy, Sharpe, Sortino, drawdown, volatility, utilization, frequency, execution quality, slippage, MFE/MAE, holding periods, attribution (strategy, time of day, regime, long/short, agent), expenses. Rejected and missed opportunities. Daily through annual reports. |
| 20 | Model validation analyst | Tests for overfitting, look-ahead, survivorship, selection bias, leakage, timestamp errors, execution realism, over-optimization, multiple testing, small samples, regime dependence, instability, calibration and cost assumptions. Out-of-sample, walk-forward, sensitivity, stress and bootstrap tests. Compares against non-AI baselines. Keeps the approved strategy registry. |
| 21 | Data integrity analyst | Missing, stale, incorrect and duplicate data, timestamp errors, source reliability, conflicts, corporate actions, point-in-time availability, calendars, exchange timestamps, abnormal feeds, lineage. Flags problems before downstream use. **Fails safe.** |
| 22 | Systems supervisor | Availability, connectivity, agent health, database, utilization, latency, queues, exceptions, inference costs, storage, security, logs. Recovery, heartbeats, retries, rate limits, alerts, escalation, failover, emergency suspension, backup. **No automatic resume after a critical failure** unless policy allows it and reconciliation passes. |
| 23 | Compliance and audit analyst | Audit trails, account restrictions, margin and settlement, day-trading rules, permissions, short-sale and restricted-security rules, configuration change logs, approvals, unauthorized activity, data licensing. Prevents manipulation and misuse of nonpublic information. Verifies current rules. Not legal advice. |

## R6 Agent definitions (§7)
- **R6.1** Every AI-enabled agent has a system prompt and a configuration with these fields: identifier, name, department, role, objective, responsibilities, limitations, reporting line, authorized tools, authorized data sources, required inputs, expected outputs, output schema, operating frequency, activation triggers, computational budget, communication permissions, confidence method, escalation conditions, failure handling, logging, performance criteria, memory permissions and configuration version.
- **R6.2** Structured outputs with validated schemas. No AI for routine calculations.

## R7 Communication protocol (§8)
- **R7.1** Agents exchange structured messages through the orchestration layer or shared database. Each message carries, where applicable: agent, task, opportunity, symbol, strategy, analysis time, data freshness, sources, regime, timeframe, direction, supporting and contradictory evidence, assumptions, confidence limits, statistical evidence, risk, invalidation conditions, recommended action and expiry.
- **R7.2** Every statement is labeled as an observed fact, calculated metric, statistical prediction, AI interpretation or unverified claim.
- **R7.3** Expired or invalid signals can never be executed. No uncontrolled agent-to-agent conversations or recursive task generation. Limits on message volume, inference spending and task duration. Every material communication behind a trade is recorded.

## R8 Decision workflow (§9)
- **R8.1** Scanner → data integrity → regime → targeted research → technical and order-flow evaluation → strategist → bull/bear (for material or ambiguous cases) → portfolio manager synthesis → proposal → risk manager → deterministic risk engine → simulated execution → position manager → continuous risk → performance → validation → research feedback.
- **R8.2** Conditional routing. A fast path for validated setups and a deep path for unusual or ambiguous ones. **No path bypasses risk controls, data validation or execution authorization.**
- **R8.3** (2026-11-24, ADR-038) Authority: hard vetoes come only from data integrity, the risk engine, and halts or market restrictions. A strategy that requires a catalyst may veto when the catalyst is unverified. All AI research, TradingAgents included, is advisory until controlled experiments show it adds value (ADR-032). The fast path never waits for slow research.
- **R8.4** (2026-11-24) Catalyst detection runs news-first (a new item names a symbol) and market-first (unusual price or volume opens an investigation even without news). Classification, verification against primary sources, and directional interpretation are separate judgments: a verified positive announcement doesn't imply a profitable long trade.
- **R8.5** (2026-11-24) "Verified" exists only as a separate record written by deterministic code after matching a fetched primary-source document, with its reference and verification time. AI classifications, brief text and sentiment can't create or imply verification, and catalyst gates read only verification records. External text stays marked untrusted through every role handoff.

## R9 Trade proposal schema (§10)
- **R9.1** All 31 specified fields. Missing estimates are never manufactured: they carry an explicit unavailable or unvalidated state. Proposal states: approved, rejected, deferred, expired, canceled.

## R10 Strategy library (§11, Q3)
- **R10.1** The library supports all 23 listed strategy types architecturally. Each strategy has an ID and version, rationale, universe, compatible regimes, data needs, entry, exit and management rules, risk limits, exclusions, time-of-day limits, parameters, historical and out-of-sample performance, cost assumptions, limitations and approval status. Each one can be selected, configured, tested, enabled and disabled independently.
- **R10.2** Initial families (Q3): **opening-range breakout** (5, 15 and 30-minute ranges; direct and retest entries tested separately), **VWAP pullback continuation** and **VWAP reclaim** (separate variants), and **gap-and-go**.
- **R10.3** Each family is compared as A) a simple non-AI baseline, B) an enhanced multi-timeframe technical version, C) an AI-assisted version, and D) the full decision system (regime, research, portfolio selection, risk review). Risk limits, data and execution assumptions are identical across the four. Ablation studies measure what each part adds.
- **R10.4** Indicator baselines: EMA fast = 8, with intermediate and slow periods configurable and not hardcoded; RSI and ATR 14 (provisional); session VWAP with ±1/±2 SD bands; time-of-day relative volume; opening-range, prior-session and premarket levels. Identical calculations in research and real time. Completed candles are separated from developing ones.
- **R10.5** Mean reversion and range strategies come later, and only after the research and validation infrastructure works reliably.

## R11 Signal scoring (§12)
- **R11.1** Transparent ranking. No permanent arbitrary weights. Strategy-specific models. Hard eligibility rules are separate from relative scores. Correlated indicators are not counted as independent confirmation. Calibration is checked. Opportunities are ranked by estimated net benefit within risk constraints. If nothing qualifies, no trade.

## R12 Risk framework (§13)
- **R12.1** A central deterministic engine with limits on: risk per trade, daily, weekly and monthly loss, drawdown, position size, simultaneous positions, sector, correlation, leverage, order size, order frequency, liquidity, spread, slippage, data freshness, holding period, trading hours, overnight exposure, economic events and earnings events. Volatility-adjusted and strategy-specific sizing.
- **R12.2** It accounts for gaps, halts, partial fills and fills worse than the stop. **A stop is not a guaranteed maximum loss.**
- **R12.3** Owner emergency controls: pause everything, block new positions, disable strategies or agents, cancel orders, liquidate, revoke execution, change parameters, revert to paper-only. All of them are tested before any live deployment.

## R13 Data infrastructure (§14, Q2)
- **R13.1** Evaluate sources for prices (real-time, intraday and daily history, tick), quotes, Level 2, time and sales, fundamentals, filings, earnings and economic calendars, news, revisions, options, short interest, corporate actions, sectors, calendars and indices. Compare availability, pricing, coverage, APIs, reliability, latency and licensing.
- **R13.2** Exchange-specific data is not consolidated data. **Free or delayed data is never silently substituted for execution-grade data.** Providers sit behind an abstraction layer.
- **R13.3** (Q2) Each source is classified for **preliminary research**, **historical validation** or **real-time execution**, with documented coverage, latency, completeness, licensing, limitations and history.
- **R13.4** (Q2) Temporary premium historical-data purchases are allowed for specific validation experiments, with owner approval. The roughly $100/month consolidated feed waits until there's a documented need that existing sources can't meet.
- **R13.5** (2026-11-24, ADR-029, ADR-031) Alpaca SIP is the primary intraday research source. Target: all available history, with five years as the first milestone. Yahoo is a diagnostic comparison source only.
- **R13.6** Financial-accuracy checks sit beside the structural checks: cross-source price and volume comparison on like-for-like sessions, adjustments and aggregation; abnormal turnover; trade-count anomalies; corporate-action verification; raw vs adjusted consistency. A discrepancy opens an investigation; it doesn't automatically blame a source. Each issue maps to warn, quarantine, block a strategy, or halt.
- **R13.7** Raw and adjusted prices are stored separately. Identical normalized data yields an identical content fingerprint. Legitimate provider corrections and revisions create new versions rather than errors. Retrieval metadata is kept separate from content hashes.
- **R13.8** Coverage is measured per instrument, session type and period, never only in aggregate. Legitimate missing observations, trading halts and provider outages are documented.
- **R13.9** Alpaca's trade-condition, volume, bar VWAP, odd-lot, auction and corporate-action conventions are documented before volume-sensitive strategies rely on SIP data.
- **R13.10** Historical quotes are sampled by rules fixed in advance at actual signal timestamps, never chosen by outcome, and used for conservative spread and execution-cost estimates.
- **R13.11** (2026-11-24) Market data is stored as separate series keyed by feed and adjustment. Every read names the feed and adjustment it expects, with no silent fallback; research defaults to SIP.
- **R13.12** (2026-11-24) Writes publish immutable, content-fingerprinted revisions atomically, and concurrent writers can't lose updates. Each run pins one snapshot of revisions that every reader uses, and quarantine decisions bind to revision IDs.

## R14 Institutional memory (§15)
- **R14.1** Persistent structured storage for securities, market and historical data, fundamentals, corporate actions, news, economic events, agent configurations, tasks and findings, data incidents, opportunities, signals, proposals, risk decisions, orders, executions, positions, balances, strategy definitions and versions, backtests, validation results, performance metrics, system incidents, configuration changes, human approvals, audit records and operating costs.
- **R14.2** Point-in-time records. History is never retroactively modified. A vector store, if one is added, is never authoritative for prices, positions, orders or balances. Retention, backups and recovery.
- **R14.3** (2026-11-24) An event store keeps news items and catalyst events with event, publication, first-detection, retrieval and verification times. Headlines and source content are stored only as licensing permits.
- **R14.4** (2026-11-24) A forward observation log records point-in-time market observations, candidate opportunities, available AI findings, model and prompt versions, evidence, timestamps and configuration versions. Outcomes are attached separately and can never alter the original records. Where budget allows, a predefined sample of candidates outside the top ranks also receives AI assessment, to reduce selection bias.
- **R14.5** (2026-11-24) Every run has one decision cutoff that all roles receive. Inputs are filtered to what was available at the cutoff before validation or feature calculation, and each run freezes an input manifest so a replay reproduces its inputs exactly. Prospective runs and replays require every input to have been visible at the cutoff; archive research on backfilled history records its archive vintage and is never presented as contemporaneous evidence. Corporate actions, macro series, company filing facts and derived catalyst records are versioned and read as of the cutoff, and metrics computed from them use only inputs valid at the cutoff.

## R15 Continuous improvement (§16)
- **R15.1** Analyze wins, losses, rejections, missed trades, false positives and negatives, strategy and regime errors, agent errors, execution failures, slippage and costs. Ablation studies on agents and indicators.
- **R15.2** Changes that agents propose go to the research environment and need independent validation, documented approval and version control before production. No uncontrolled self-modification and no permission expansion. Rollback stays possible.

## R16 Backtesting and validation (§17)
- **R16.1** Event-driven backtests, walk-forward, out-of-sample, Monte Carlo, bootstrap, sensitivity, stress, regime-specific and portfolio-level testing, execution, cost and slippage modeling, benchmarks, attribution and ablation.
- **R16.2** Point-in-time universes. Delistings, splits, dividends and corporate actions accounted for. No look-ahead. **No favorable intra-candle fills.** Granular data where order sequencing matters, or the limitation is disclosed. Multiple-comparison control.
- **R16.3** Baselines: cash, indices, simple rules, non-AI equivalents, market and sector exposure. Acceptance criteria are fixed before final tests. No profitability claims from in-sample results.
- **R16.4** (2026-11-24) AI response-format validity is measured separately from accuracy. Accuracy is judged on independently labeled examples: catalyst identification, classification, source attribution, materiality and unsupported claims.
- **R16.5** (2026-11-24) Historical LLM experiments are exploratory, because pretrained knowledge may contaminate them. Prospective observations carry greater evidentiary weight.
- **R16.6** (2026-11-24) A broader research universe uses point-in-time historical constituents where available.
- **R16.7** (2026-11-24) Provisional portfolio and risk assumptions (sizing, capital limits, correlated exposure, simultaneous positions) are fixed before portfolio-level backtests.
- **R16.8** (2026-11-24) Before the Stage 3 backtester is built: a focused source review of QuantDinger's statistical-validation code and QuantConnect LEAN's execution and cost models. Established statistical libraries are considered before custom implementations of complex methods. Reuse requires license, dependency, security and suitability review.

## R17 Workspace (§18, Q4)
- **R17.1** Nine workspaces:
  - A executive overview
  - B live trading desk, with synchronized 15/5/1-minute charts and labeled entry, invalidation, stop and target levels
  - C market intelligence
  - D agent command center, with prompt and configuration inspection and a workflow view
  - E quantitative laboratory, with experiments, a strategy approval workflow and a model registry
  - F risk center, with emergency controls
  - G performance analytics, with exports and per-share vs. position P/L labeled explicitly
  - H trade journal, with point-in-time reconstruction
  - I administration
- **R17.2** Dense, accessible, dark mode, responsive where practical. **Secrets are never displayed.** Streamlit is the presentation layer only. All nine sections are kept and filled in over time.

## R18 Operating schedule (§19)
- **R18.1** Exchange-aware calendar in America/New_York. Premarket research 06:00–08:00, screening 08:00–09:15, preparation 09:15–09:30, open 09:30, active trading, end-of-day management 15:30 to close, post-market review, research outside hours. Handles holidays, early closes, daylight saving time, halts and unusual conditions.

## R19 Technology (§20, Q4)
- **R19.1** Python, SQLite (operational records), DuckDB and Parquet (history and analytics), Streamlit (presentation), NumPy, pandas, Polars, SciPy, Pydantic schemas, pytest, Git, structured logging, persistent configuration, lightweight scheduling and orchestration. LangGraph or similar only where it clearly helps.
- **R19.2** Explicit interfaces between data providers, orchestration, analytical agents, quant services, strategy engines, risk, execution, database access, analytics and presentation. Concurrency controls and database access boundaries. The engine runs independently of the dashboard.
- **R19.3** Documented migration paths and upgrade triggers for PostgreSQL, FastAPI, React, distributed tasks, cloud and monitoring. None are implemented early.

## R20 Cost optimization (§21, Q2)
- **R20.1** Event-driven activation, shared preprocessing, caching, inference budgets, model choice by task complexity, asynchronous research, priority queues, rate-limit handling, incremental updates, research expiry.
- **R20.2** Cost tracking by agent, task, strategy and opportunity. Monthly estimates at several usage levels. Infrastructure, data, brokerage and AI kept separate. Economic viability evaluated.
- **R20.3** (Q2) About $5–15/month during the foundation and early research stages. Owner approval before material recurring expenses.
- **R20.4** (2026-11-24) AI spending is reserved atomically before each call, covering its worst-case input and output cost, and reconciled after from billed usage, so concurrent calls can't exceed the cap. Calls whose cost can't be bounded aren't made. Every billable attempt, refusals and malformed responses included, is recorded; budget skips, provider failures and validation failures are counted separately. A cost register covering AI, data subscriptions, historical purchases, infrastructure, brokerage, storage, monitoring and monthly totals.

## R21 Security and reliability (§22)
- **R21.1** Credentials in environment variables or a secrets manager, least privilege, separate read-only and execution credentials, encryption where appropriate, authentication and authorization, audit logs, backups, configuration versioning, dependency monitoring, rate limiting, input validation, reconciliation, disaster recovery.
- **R21.2** All external content is untrusted. Prompt-injection protection. **External content can never authorize orders, modify configuration, retrieve credentials or expand permissions.** Checks for stale data, lost connections, rejected and duplicate orders, and inconsistent state. **Fail closed.**

## R22 Notifications (§23)
- **R22.1** Configurable, urgency-classified alerts over email, desktop and mobile:
  - opportunities, reviews, approvals and rejections
  - executions and closed positions
  - risk limits approaching and risk violations
  - critical market developments
  - data feed, broker and agent failures
  - unusual losses and strategy degradation
  - excessive expenses and shutdowns
  - daily summaries

  Low-priority noise is avoided.

## R23 Testing (§24)
- **R23.1** Unit, integration and end-to-end tests covering:
  - agent outputs, data integrity, strategy math and sizing
  - risk controls, order lifecycle, partial fills, rejections and duplicates
  - data, broker and network outages, restarts, stale data and rate limits
  - halts, volatility, closures and emergency shutdown
  - security, permission boundaries and prompt-injection resistance

  Brokers are mocked. **Never real trades for testing.** Results must be reproducible before a stage advances.

## R24 Phases and deliverables (§25–26)
- **R24.1** Eight phases: foundation; data and intelligence; quant research; decision and risk; paper trading; performance validation; optional live (explicit approval only); expansion.
- **R24.2** 30 deliverables:
  - architecture, org structure, agent registry, prompts, configurations and the communication protocol
  - data-flow and workflow diagrams, database schema and repository layout
  - stack, provider and broker evaluations, and API specifications
  - strategy specifications, and the risk, backtest and validation frameworks
  - workspace and UI designs, and the security architecture
  - configuration templates, testing framework, deployment instructions and operating procedures
  - cost estimates, roadmap, user documentation, a working implementation, and maintenance procedures

## R25 Development conduct (§27, Q5)
- **R25.1** Assess the environment's capabilities. Implement as much as possible. Separate completed work from proposed work. Never claim something is operational without verification.
- **R25.2** Keep a persistent roadmap, status register (statuses: planned, in development, implemented, tested, validated, blocked, deferred; configured is not the same as tested) and decision log.
- **R25.3** Make reasonable reversible decisions without repeated questions. **Owner approval required for:** budget, brokerage, capital, risk tolerance, live authorization, account permissions, irreversible infrastructure, material expenses and scope changes. Never request credentials insecurely.
- **R25.4** Version control and modular configuration. Evaluate each stage against its acceptance criteria before moving on. **Live trading stays disabled.**

## R26 External components (Q1)
- **R26.1** Reuse TradingAgents and the trader skills after inspecting their capabilities, dependencies, licenses, data requirements, interfaces, security, analytical quality and intraday suitability. Integrate them through adapters and standard interfaces, without adopting their architecture wholesale.
- **R26.2** Our system keeps ownership of orchestration, configuration, storage, memory, strategy definitions, risk controls, execution authorization and performance evaluation. **External components never execute orders or override risk controls.**
