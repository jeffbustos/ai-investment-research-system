# Status Register

Last updated: 2026-11-24 (end of Stage 1). Statuses: planned → in development → implemented → tested → validated. Also blocked and deferred. **Tested** means automated tests passed, plus live runs where stated. **Validated** (out-of-sample, statistical) applies to nothing yet. Configured is not tested.

## Stage 1 acceptance criteria
All 12 criteria are met, with the limitations listed below. Stage 1 is complete pending owner review.

| # | Criterion | Result | Evidence |
|---|---|---|---|
| 1.1 | 23 roles with all §7 fields, validated | Met | `test_config_registry.py` (all fields, governance flags, violation detection). Roles stored in `agents` table |
| 1.2 | Six primary AI modules configured; schema-valid or explicit unavailable | Met | Prompts and budgets for 01, 02, 03, 04, 05, 11. Offline and fake-provider tests. **No live model provider yet** |
| 1.3 | Adapters return findings only, no order path | Met | Mocked adapter tests. Live: trader-news headlines, one TradingAgents deep dive (NVDA, 177 s) |
| 1.4 | Permission, limit and untrusted-content tests | Met | Order instructions only 16 → 17; depth, task, message and budget limits; injection wrapping; impersonation blocked |
| 1.5 | Persistent runs, resume after interruption | Met | `test_interrupted_run_resumes` |
| 1.6 | Append-only, hash-chained audit, market round-trip, idempotent ingest | Met | 10 append-only tables reject update and delete. Tamper detection. Parquet/DuckDB round-trip and upsert |
| 1.7 | Real free source + synthetic, ≥ 10 integrity checks | Met | 14 checks. Live Yahoo ingestion: 10 symbols, 169,245 bars, all preliminary-tier |
| 1.8 | Indicators match hand-computed references; no look-ahead | Met | 17 indicator tests (EMA, RMA, RSI, ATR, VWAP and bands, relative volume incl. early close, opening ranges, prior session, premarket, resampling, completed-candle and bin-close alignment) |
| 1.9 | Nine workspace sections render from storage | Met | AppTest on all nine pages (test data and real data). Server health check OK. Screenshot not captured: the built-in preview tool was unresponsive |
| 1.10 | Logging redaction, config versions, cost tracking, budget enforcement | Met | Redaction and budget tests. 8 config kinds versioned. Cost report CLI |
| 1.11 | Full suite passes, reproducibly | Met | 98 passed, identical across repeated runs |
| 1.12 | End-to-end research workflow on real preliminary data | Met | `run_56e740b07a294d02` (with deep dive, 3 min 20 s) and `run_3acf2efcc2424718` (after the ingestion fix, 19 s): ingest → integrity → indicators → scan → research → brief, visible in the dashboard |

## Components
| Component | Status | Notes |
|---|---|---|
| Configuration and validation | Tested | Live mode rejected by validation |
| Agent registry (23 roles) and permissions | Tested | |
| Message schemas (Finding, Envelope, TradeProposal, RiskDecision, OrderInstruction) | Tested | Proposal, risk and order schemas are defined; they come into use in Stages 4–5 |
| Orchestrator (tasks, routing, limits, failure isolation, resume, parallel research) | Tested | Simple thread pool; the event-driven scheduler comes in Stage 5 |
| Research workflow | Tested | Unit tests + live runs |
| Operational DB (SQLite) | Tested | Schema covers every R14 entity; later-stage tables empty |
| Market store (Parquet + DuckDB) | Tested | |
| Market calendar | Tested | Holidays, early closes, DST, extended hours |
| Yahoo provider (preliminary) | Tested | Live. Still-forming bars excluded at ingestion and recorded |
| Alpaca provider (IEX/SIP) | Implemented | Request construction tested. **Blocked:** needs owner keys for a live test |
| Synthetic provider | Tested | test_only tier |
| Integrity checks (14) | Tested | |
| Indicator engine | Tested | EMA intermediate/slow periods provisional |
| Scanner v0 | Tested | Attention order only; no trading score |
| AI provider layer (offline, Anthropic, fake) | Tested | Anthropic path tested with a stubbed client; **no live key** |
| Trader-skills adapter | Tested | News live; facts blocked on SEC identity |
| TradingAgents adapter | Tested | One live run |
| Cost tracking and register | Tested | $0.00 spent this month |
| Structured logging with redaction | Tested | |
| Streamlit workspace (9 sections) | Tested | Presentation only; several sections show planned content |
| Role 01 brief | Tested | AI narrative untested live |
| Role 02 fundamentals | Blocked | Owner SEC identity |
| Role 03 news and catalysts | Tested | AI grading untested live |
| Role 04 sentiment | In development | Configured; data adapters in Stage 2 |
| Role 05 macro | Blocked | FRED key; calendar adapter in Stage 2 |
| Role 06 behavioral | Planned | Stage 2 |
| Role 07 derivatives | Deferred | Paid data |
| Roles 08, 09, 21 | Tested | |
| Role 10 order flow | Planned | Stage 2 (spread checks); full version deferred |
| Role 11 strategist | In development | Configured; tooling in Stage 3 |
| Role 12 regime | Planned | Stage 3 |
| Roles 13, 14, 15 (deep path) | Tested | Via TradingAgents. Own bull/bear independence in Stage 4 |
| Role 16 risk engine | Planned | Stage 4. Policy configured: 13 approved limits, 12 pending |
| Roles 17, 18 | Planned | Stage 5 |
| Roles 19, 20 | Planned | Stages 6 and 3 |
| Role 22 supervisor | In development | Logging, failure capture and costs done; heartbeats and alerts in Stage 5 |
| Role 23 audit | In development | Audit chain and config log done; account-rule checks in Stage 4 |
| Git repository | Implemented | Initialized at the end of Stage 1; first commit awaits owner approval |

## Live run results (2026-11-24)
- **Ingestion:** 10 symbols, 28 days of 1-minute bars from Yahoo (preliminary), 169,245 bars, 210 day-files with lineage hashes.
- **Integrity:** all 10 passed. Notes: data not execution-grade (expected), zero-volume extended-hours bars, two genuine 10% moves flagged (NVDA premarket 2026-11-23, AMZN after hours 2026-10-29).
- **Found and fixed:** Yahoo returns a still-forming "live" bar stamped with the current time. Ingestion now excludes such bars and records a `developing_bars_excluded` incident. The cache was rebuilt, and the rebuild is recorded in the audit log.
- **Scanner:** all 10 eligible. Research attention: NVDA, AVGO.
- **Research:** news for both (13 and 18 items). Fundamentals, sentiment and macro unavailable, with stated reasons.
- **Deep research:** NVDA rated **Underweight** by TradingAgents in 177 s, on the ChatGPT plan. This is AI research output, not a recommendation.
- **Cost:** $0.00 (no paid API calls).

## Tests
98 passed: indicators 17, data quality 18, schemas and storage 22, config and registry 13, AI and adapters 16, orchestration, workflow, costs, logging and dashboard 12. All offline: brokers, providers and models are mocked. The suite never places trades.

## Blocked: owner actions
| Item | Unblocks |
|---|---|
| SEC identity | Role 02, SEC 8-K news, TradingAgents' SEC requests |
| Alpaca paper keys | Alpaca data (validation-grade history), Stage 5 |
| Model provider key (Anthropic) | Live AI output for roles 01–05 and 11 |
| FRED key | Role 05 |
| Confirm EMA intermediate/slow periods | Stage 3 research |
| Approve 12 pending risk limits | Stage 5 paper trading |
| Long-term sleeve investor | Long-term automation |

## Assumptions
- Yahoo 1-minute bars are good enough to exercise the pipeline. No research conclusion is drawn from them.
- The XNYS calendar from `exchange_calendars` is authoritative for sessions and early closes.
- Regular-session bars drive the technical indicators. Premarket levels are computed separately (ADR-015).

## Known limitations
- No live AI model has run inside our own modules yet. AI paths are tested with fake and stubbed providers.
- Corporate actions, point-in-time universes and survivorship controls are not built yet (Stages 2–3).
- Yahoo's extended-hours volume is often zero. This affects only extended-anchor VWAP, which is off by default.
- The orchestrator uses threads, not a distributed queue. A timed-out task's thread can't be killed, but it's isolated and recorded.
- Dashboard charts are Altair (no crosshair sync). The React/Lightweight Charts upgrade trigger is documented.

## Next: Stage 2
Validation-grade history (Alpaca SIP, needs keys), data-source evaluation with verified prices, live AI modules (needs a provider key), sentiment and macro adapters, scanner v1, corporate-action checks.
