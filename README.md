# Trading System

A multi-agent research and trading operation for liquid US equities. **Stage 1 (research foundation) is in place. Paper trading starts in Stage 5. Live trading is disabled in code.**

Start with [PLAN.md](PLAN.md) for the roadmap and acceptance criteria, and [docs/STATUS.md](docs/STATUS.md) for what works today.

## Quick start
```bash
.venv/bin/python -m trading_system init                 # databases, 23 roles, config versions
.venv/bin/python -m trading_system research              # ingest -> integrity -> indicators -> scan -> research -> brief
.venv/bin/python -m trading_system research --deep       # add one TradingAgents deep dive (ChatGPT plan, ~3 min)
.venv/bin/python -m trading_system dashboard             # nine-section workspace in your browser
.venv/bin/python -m trading_system agents                # list roles and statuses
.venv/bin/python -m trading_system costs                 # monthly cost report
.venv/bin/python -m trading_system verify-audit          # check the audit hash chain
.venv/bin/python -m pytest                               # offline test suite
```

## Credentials
Put secrets in a `.env` file in this folder (git-ignored; see `.env.example`). Never put them in config files or chat. None are needed for Stage 1. Each one unlocks more:
| Variable | Unlocks |
|---|---|
| `SEC_USER_AGENT` ("Name email") | Fundamentals (role 02) and SEC 8-K news |
| `ANTHROPIC_API_KEY` + `ai.default_provider: anthropic` in `config/settings.yaml` | Live AI output for roles 01–05 and 11 (capped at $15/month) |
| `ALPACA_API_KEY`, `ALPACA_SECRET_KEY` (paper) | Alpaca market data now, paper trading in Stage 5 |
| `FRED_API_KEY` | Macro data (role 05) |

## Layout
`config/` settings and the 23 role definitions · `prompts/` AI role prompts · `trading_system/` application · `dashboard/` Streamlit workspace · `tests/` · `docs/` requirements, decisions, status, architecture and policies · `vendor/TradingAgents` + `bin/tradingagents` deep-research engine · `trader/` settings for the trader skills · `data/` runtime data (git-ignored).
