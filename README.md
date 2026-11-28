# AI Investment Research System

A multi-agent research system for liquid US equities. It tests a question: can a structured team of AI analysts, working under hard-coded rules and full audit records, produce investment research that holds up to measurement? It runs locally on my Mac.

**Status:** Early development, Stage 2 of 8. The system researches stocks and writes briefs. It does not trade, live trading is disabled in code, and no strategy has been statistically validated. No profitability is claimed.

## At a Glance

| Level | Meaning | What's here |
|---|---|---|
| Statistically validated | Out-of-sample evidence that a strategy works | **Nothing yet.** This is Stage 6 |
| Tested | Automated tests pass, plus live runs where noted | Data pipeline, quality checks, indicators, scanner, AI research roles, audit log, dashboard, cost controls |
| Implemented, acceptance pending | Built and tested, but not every acceptance criterion is met | Stage 2A: five years of consolidated (SIP) market data with revision tracking |
| Planned | Designed, not built | Financial-accuracy checks, backtesting, risk engine, paper trading, performance measurement |

Software testing and strategy validation are different things here. The 123 automated tests show that the code does what it's supposed to. They say nothing about whether any trading idea makes money. That question belongs to Stage 6, which requires out-of-sample, statistical evidence.

## What It Does Today

- Downloads 1-minute price bars for 10 large-cap US stocks and 3 benchmark ETFs. Five years of consolidated-tape history has been backfilled locally
- Runs 14 automated data-quality checks and refuses to use data that fails
- Stores market data as immutable, versioned revisions, so every research run can be replayed with exactly the data it saw
- Calculates intraday indicators: EMAs, session VWAP with bands, RSI, ATR, relative volume, opening ranges, and prior-day and premarket levels
- Ranks which names deserve attention (an attention order, not a trading signal), then has AI grade their news and interpret their SEC filings
- Writes a research brief, records every step in a tamper-evident audit log, and shows results on a dashboard

## Controls Enforced in Code Today

- Live trading is rejected by configuration validation
- Only the execution role can issue order instructions, and it has nothing to execute until Stage 5
- AI spending is capped at $15 a month
- Outside text such as news headlines is wrapped as untrusted input, with tests for prompt-injection attempts

The trading risk limits (per-trade risk, daily loss, drawdown, position size) are written into the risk policy, but the engine that enforces them is Stage 4 and not built yet. Paper trading stays blocked until it is.

## How It's Designed

The system is organized like the desks of a small investment firm: 23 specialist roles, including fundamental, macro, technical and sentiment analysts, bull and bear researchers, a portfolio manager and an independent risk manager. Several roles are built and tested, and the rest are planned for later stages. [docs/STATUS.md](docs/STATUS.md) tracks each one.

Three principles shape it:

- **Code does the math, AI does the reading.** Indicators, data checks and limits are deterministic code. AI handles news, filings and judgment calls.
- **Rules sit above the AI.** AI output can inform a decision but can't bypass a hard-coded control.
- **Evidence before claims.** Every component carries a status: planned, in development, implemented, tested or validated.

## Methodology Notes

**Backtests and AI don't mix cleanly.** Today's AI models were trained on nearly all the market history available for testing, so an AI-assisted strategy can't be fairly judged on past data. The plan logs AI views going forward so they can be evaluated on data the models haven't seen.

**Data sources disagree.** Yahoo Finance and Alpaca's consolidated feed matched on closing prices, but Yahoo's 1-minute volume ran 4 to 14 times higher for NVDA. Research now reads Alpaca's consolidated data. Automated cross-source accuracy checks are designed (Stage 2B) but not built.

**Point-in-time discipline.** Each research run pins the exact data revision it used, and data published after a run's cutoff is invisible to it. This prevents look-ahead bias in later backtests.

**Costs count from day one.** On a small experimental account, operating costs are a real drag on returns, so they're tracked and capped.

## Independent Review

Before Stage 2 was built, its plan went through seven rounds of independent review by OpenAI's Codex, a separate AI system from the one that wrote the plan. Codex raised 34 findings (18 high severity, 16 medium). All were accepted and resolved in the plan, and high-severity findings stopped after round 5. The last fix wasn't re-reviewed, and the log records that as my override, not as an approval. The full record, with every finding and its resolution, is in [docs/stage-2-review-log.md](docs/stage-2-review-log.md).

## My Role and How This Was Built

I conceived the project and direct it. I set the requirements and the 23-role structure, the investment constraints (broker, account type, options policy, strategy families), the provisional risk limits, the data scope and budget, and the scope of each stage. I set up the review process, with Claude Code building and Codex reviewing independently, and I make the approval calls: accepting Stage 1, authorizing review rounds, approving the Stage 2 plan. [docs/DECISIONS.md](docs/DECISIONS.md) records who made each decision, and most are mine.

The implementation is AI-assisted. Claude Code wrote most of the code, tests and documentation under my direction. I review the work against the plan, the acceptance criteria and the test results, but I don't write most of the code myself.

The idea of specialized multi-agent research came from public discussion by Jordi Visser (ADR-007). The design, strategies and workflows are this project's own.

## Roadmap

| Stage | Focus | Status |
|---|---|---|
| 1 | Foundation and research workflow | Complete (accepted as an infrastructure milestone) |
| 2 | Data and market intelligence | In progress. 2A implemented, acceptance pending |
| 3 | Quantitative research and backtesting | Planned |
| 4 | Decision and risk engine | Planned |
| 5 | Paper trading | Planned |
| 6 | Performance validation | Planned |
| 7 | Optional live deployment, only if Stage 6 passes | Planned |
| 8 | Expansion | Planned |

## Repository Guide

| File | What it covers |
|---|---|
| [docs/STATUS.md](docs/STATUS.md) | What works today, with evidence |
| [PLAN.md](PLAN.md) | Roadmap and acceptance criteria |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Decision log |
| [docs/architecture.md](docs/architecture.md) | System design |
| [docs/agents.md](docs/agents.md) | The 23 roles |
| [docs/risk-policy.md](docs/risk-policy.md) | Risk limits and account rules |
| [docs/backlog.md](docs/backlog.md) | Later-stage work and research hypotheses |
| [docs/handoff.md](docs/handoff.md) | How work passes between people and AI tools |
| [AGENTS.md](AGENTS.md) | Briefing for AI coding agents |
| [docs/confidentiality.md](docs/confidentiality.md) | What stays out of this public repository |

## Running It

Requires Python 3.12 and, for live data and AI, API keys in a `.env` file (see `.env.example`). Keys are never committed. The test suite runs offline with no keys.

```bash
python -m trading_system init        # set up databases and roles
python -m trading_system research    # run the research workflow
python -m trading_system dashboard   # open the dashboard
python -m pytest                     # run the offline test suite
```

## Third-Party Code and Ownership

The optional deep-research step uses [TradingAgents](https://github.com/TauricResearch/TradingAgents) by Tauric Research, included under its Apache 2.0 license. Its version, upstream commit and changes are documented in [vendor/README.md](vendor/README.md). It is advisory only and can't place orders or override risk rules.

All other code in this repository is © Jefferson Bustos, all rights reserved. It is public for review and portfolio purposes. No open-source license is granted.
