# System Architecture

**Authoritative requirements:** [requirements.md](requirements.md) and [DECISIONS.md](DECISIONS.md). The design draws conceptual inspiration from specialized multi-agent research (ADR-007). It does not depend on, reproduce or need any external methodology: the architecture below is this project's own.

## Principles in practice
- **AI where judgment adds value, code everywhere else.** Indicators, scanning, integrity, risk, execution and monitoring are deterministic. Six primary AI modules plus on-demand AI services interpret what code computed (ADR-006).
- **One orchestrator, no free-form agent chat.** Modules return structured findings. The orchestrator persists them and routes permission-checked messages. Depth, task-count, message-count and budget limits prevent runaway loops (R7.3).
- **Independent, deterministic risk authority.** Only the risk engine (16) can issue an order instruction, and only to the execution role (17), in paper or simulated mode. Live trading is rejected by configuration validation (ADR-004, ADR-010).
- **Fail closed.** Missing keys, bad data, invalid AI output, timeouts and exceptions produce explicit "unavailable" or "failed" records. They never produce substitute data or fabricated analysis.
- **Point-in-time memory.** Findings, messages, audit and cost records are append-only. The audit log is hash-chained (ADR-018).

## Hierarchy
```mermaid
flowchart TD
  H[Human owner] --> C01[01 CIO / orchestrator]
  H --> R16[16 Independent risk engine]
  H --> V20[20 Model validation]
  H --> S22[22 Systems supervisor]
  H --> A23[23 Compliance and audit]
  C01 --> MI[Market intelligence: 02 fundamental, 03 news, 04 sentiment, 05 macro, 06 behavioral, 07 derivatives]
  C01 --> QR[Quant research: 08 scanner, 09 technical, 10 order flow, 11 strategist, 12 regime]
  C01 --> IR[Investment research: 13 bull, 14 bear]
  C01 --> PM[15 Portfolio manager]
  C01 --> P19[19 Performance]
  C01 --> D21[21 Data integrity]
  PM -- proposals --> R16
  R16 -- order_instruction, paper only --> E17[17 Execution]
  E17 --> P18[18 Position manager]
  P18 -- adjustments --> R16
```

## Module map (Stage 1)
| Layer | Package | Interface |
|---|---|---|
| Configuration | `trading_system/config.py` | `load_config() -> ConfigBundle` (Pydantic-validated YAML, fingerprints) |
| Agent registry and permissions | `trading_system/registry.py` | `AgentRegistry.load()`, `check_send`, `check_tool`, `check_memory` |
| Schemas (communication protocol) | `trading_system/schemas.py` | `Finding`, `Envelope`, `TradeProposal`, `RiskDecision`, `OrderInstruction` |
| Market data providers | `trading_system/data/providers/` | `BarProvider.fetch_bars()`. Yahoo (preliminary), Alpaca IEX/SIP, synthetic |
| Calendar | `trading_system/data/calendar.py` | `MarketCalendar` (XNYS sessions, early closes, DST, extended hours) |
| Data integrity (21) | `trading_system/data/integrity.py` | `check_bars() -> IntegrityReport` (14 checks) |
| Indicators (09) | `trading_system/indicators/core.py` | `compute_frames()`, `latest_snapshot()` |
| Scanner (08) | `trading_system/quant/scanner.py` | `scan()`: eligibility plus a provisional attention order |
| AI services | `trading_system/agents/llm.py`, `base.py` | `LLMProvider.complete_json()`, `ai_assess()`, untrusted wrapping, metric-citation enforcement |
| Role modules | `trading_system/agents/modules.py` | `Module.run(ctx, inputs) -> list[Finding]` |
| External adapters | `trading_system/agents/adapters/` | `TraderSkillsAdapter` (news, facts), `TradingAgentsAdapter` (deep research) |
| Orchestration | `trading_system/orchestration/` | `Orchestrator.submit/execute/execute_many/resume/send`, `run_research_workflow()` |
| Operational storage | `trading_system/storage/ops_db.py` | SQLite (WAL), append-only triggers, hash-chained audit |
| Market storage | `trading_system/storage/market_store.py` | Parquet per symbol per day, in-memory DuckDB queries |
| Costs | `trading_system/costs.py` | `CostTracker` (cost register, AI budget enforcement) |
| Logging | `trading_system/logging_setup.py` | JSON lines with secret redaction |
| Presentation | `dashboard/` | Streamlit, read-only (`DashboardData`) |

## Workflows

### Stage 1 research workflow (implemented)
```mermaid
flowchart LR
  I[Ingest + lineage] --> D21[21 Integrity] --> R12[12 Regime: planned, skipped]
  R12 --> T09[09 Technical] --> S08[08 Scanner]
  S08 --> F02[02 Fundamental] & N03[03 News] & S04[04 Sentiment] & M05[05 Macro]
  S08 --> DP[15 Deep research via TradingAgents: 13 bull, 14 bear]
  F02 & N03 & S04 & M05 & DP --> B01[01 Research brief]
```
Symbols that fail integrity checks never reach analysis. Planned roles are recorded as skipped. Unavailable modules report why.

### Trading paths (Stages 4–5, designed)
- **Fast path (validated setups):** scanner → integrity → regime → strategy rules → AI catalyst veto (time-limited, fails closed) → ranking → risk engine → paper order → position manager.
- **Deep path (swing, long-term, ambiguous):** TradingAgents and our bull/bear modules → portfolio manager proposal → risk engine → paper order.
- No path bypasses data validation, the risk engine or execution authorization (R8.2).

## Environments and modes
`settings.system.mode` ∈ {research, backtest, paper}. **`live` is rejected by validation.** Research and backtests never load broker credentials. Paper trading (Stage 5) needs Alpaca paper keys and an approved risk configuration. Live (Stage 7) needs separate credentials, explicit owner approval and a code review. Data roots can be redirected (`TS_DATA_ROOT`) so tests and experiments never touch operational data.

## Storage and concurrency
- **SQLite** (`data/ops.sqlite`): runs, tasks, messages, findings, incidents, ingestion lineage, costs, configuration versions, audit, plus schema for every later-stage entity. WAL mode, busy timeout, one in-process writer lock. The dashboard opens read-only connections.
- **Parquet + DuckDB** (`data/market/`): one file per symbol per New York trading day. Re-ingesting is idempotent. Queries use in-memory DuckDB, so no process holds a database lock.

## Security model
- Secrets live only in the environment or `.env` (git-ignored) and are loaded at startup. Logs redact them. The dashboard shows only whether a credential exists.
- External text (news, filings, social posts, TradingAgents reports) is untrusted. AI prompts wrap it in delimited blocks that can't be closed from inside, and every prompt says it is data, never instructions. AI output is schema-validated, and its vocabulary has no executable actions. Metric claims must cite code-computed values (ADR-021).
- Permissions are declared per role (message types, recipients, tools, memory scopes) and enforced by the orchestrator. External components have no order path (R26.2).

## Upgrade triggers (R19.3)
| Upgrade | Trigger |
|---|---|
| PostgreSQL / TimescaleDB | More than one writer process at a time (engine + scheduler + workers), or ops DB > 5 GB, or write-lock waits > 1 s |
| FastAPI backend | A second client (mobile, alerts service) needs the same data, or the dashboard needs push updates |
| React + Lightweight Charts | Streamlit can't provide synchronized crosshairs or sub-second chart updates needed in Stage 5 |
| Distributed task queue (e.g., Redis + workers) | Research fan-out exceeds what one machine finishes before the open (06:00–09:15 window) |
| Cloud deployment | Before Stage 7 at the latest, or when Stage 5 needs reliable 09:30–16:00 uptime |
| Advanced monitoring | Paper trading runs unattended (Stage 5): heartbeats, alert routing, uptime checks |
| Vector store for research text | Retrieval over more than ~10k documents is needed (never authoritative for prices, orders or positions) |

## Repository layout
```
config/            settings, risk, indicators, universe, data sources, cost register, AI pricing,
                   agents/ (23 role definitions + defaults), strategies/
prompts/           shared + per-role system prompts for AI-enabled roles
trading_system/    application package (see module map)
dashboard/         Streamlit workspace (nine sections)
tests/             pytest suite (offline; mocked brokers and providers)
docs/              requirements, decisions, status, architecture, policies
bin/tradingagents  launcher for the vendored TradingAgents deep-research engine
vendor/            TradingAgents v0.7.1 (reviewed copy, own environment)
trader/            settings for the installed trader skills
data/              operational and market data (git-ignored)
```
