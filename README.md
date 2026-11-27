# AI Investment Research System

A multi-agent research system for liquid US equities, built to test whether a structured team of AI analysts, governed by hard-coded rules, can produce research worth acting on. It runs locally on my Mac.

**Status:** Early development (Stage 2 of 8). It researches stocks and writes briefs. It does not trade. No strategy has been tested or validated, and live trading is disabled in code.

## What It Does Today

- Pulls 1-minute price bars for 10 large-cap US stocks
- Runs 14 automated data-quality checks and refuses to use data that fails
- Calculates intraday indicators: EMAs, session VWAP with bands, RSI, ATR, relative volume, opening ranges, and prior-day and premarket levels
- Ranks which names deserve attention, then has AI grade their news and read their SEC filings
- Writes a research brief, records every step in a tamper-evident audit log, and shows it on a dashboard

## What It Doesn't Do Yet

Backtest strategies, check trades against risk limits, paper trade, manage positions, or measure performance. Those are Stages 3 through 6.

## How It's Designed

The system is organized like the desks of a small investment firm: 23 specialist roles, including fundamental, macro, technical, and sentiment analysts, bull and bear researchers, a portfolio manager, and an independent risk manager.

Three principles shape it:

- **Code does the math, AI does the reading.** Indicators, data checks, and limits are deterministic code. AI handles news, filings, and judgment calls.
- **Rules sit above the AI.** Risk limits are hard-coded, and only the execution role can send orders. AI output is treated as untrusted input.
- **Evidence before claims.** Every component carries a status: planned, in development, implemented, tested, or validated. As of now, nothing has reached validated.

## Methodology Notes

**Backtests and AI don't mix cleanly.** Today's AI models were trained on nearly all the market history available for testing, so an AI-assisted strategy can't be fairly judged on past data. The system logs its AI views from now on so they can be evaluated going forward.

**Data sources disagree.** Comparing Yahoo Finance against Alpaca's consolidated feed showed matching closing prices but 1-minute volume overstated by up to 14x on Yahoo. Research now runs on Alpaca's consolidated data, with automatic cross-source checks.

**Costs are tracked against the account.** AI spend is capped at $15 a month in code. On a small test account, operating costs are a meaningful drag on returns, so they're counted from day one.

## Roadmap

| Stage | Focus | Status |
|---|---|---|
| 1 | Foundation and research workflow | Complete |
| 2 | Data and market intelligence | In progress |
| 3 | Quantitative research and backtesting | Planned |
| 4 | Decision and risk engine | Planned |
| 5 | Paper trading | Planned |
| 6 | Performance validation | Planned |
| 7 | Optional live deployment, only if Stage 6 passes | Planned |
| 8 | Expansion | Planned |

## How This Was Built

I built this with Claude Code as my development partner. I set the requirements, the role structure, the risk policy, and the acceptance criteria, and I made the calls logged in [docs/DECISIONS.md](docs/DECISIONS.md) (26 of the 40 decisions so far). Claude Code wrote most of the code and tests, under that direction.

The deep-research path uses [TradingAgents](https://github.com/TauricResearch/TradingAgents), an open-source multi-agent framework by Tauric Research, included in `vendor/` under its Apache 2.0 license. My system uses it as one advisory input. It can't place orders or override risk rules.

## Documentation

- [PLAN.md](PLAN.md): roadmap and acceptance criteria
- [docs/STATUS.md](docs/STATUS.md): what works today, with evidence
- [docs/DECISIONS.md](docs/DECISIONS.md): decision log
- [docs/risk-policy.md](docs/risk-policy.md): risk limits

## Running It

Requires Python and API keys in a `.env` file (see `.env.example`). Keys are never committed.

```bash
python -m trading_system init        # set up databases and roles
python -m trading_system research    # run the research workflow
python -m trading_system dashboard   # open the dashboard
python -m pytest                     # run the test suite
```
