# Status Register

Last updated: 2026-11-24 (end of Stage 1; owner keys configured and AI roles switched on the same evening). Statuses: planned → in development → implemented → tested → validated. Also blocked and deferred. **Tested** means automated tests passed, plus live runs where stated. **Validated** (out-of-sample, statistical) applies to nothing yet. Configured is not tested.

## Stage 1 acceptance criteria
All 12 criteria are met, with the limitations listed below. The owner accepted Stage 1 on 2026-11-24 as an infrastructure milestone (ADR-030). No trading strategy has been validated.

| # | Criterion | Result | Evidence |
|---|---|---|---|
| 1.1 | 23 roles with all §7 fields, validated | Met | `test_config_registry.py` (all fields, governance flags, violation detection). Roles stored in `agents` table |
| 1.2 | Six primary AI modules configured; schema-valid or explicit unavailable | Met | Prompts and budgets for 01, 02, 03, 04, 05, 11. Offline and fake-provider tests. Live Anthropic calls since `run_0f13b179dd6b4b81` |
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
| Yahoo provider (preliminary) | Tested | Live. Still-forming bars excluded at ingestion and recorded. Prices verified against Alpaca SIP; 1-minute volume overstated 1–14x (ADR-029) |
| Alpaca provider (IEX/SIP) | Implemented | Keys configured. Live API access verified: paper account active, IEX data, and SIP 1-minute history at least 12 months back. The provider code hasn't run on live data yet |
| Synthetic provider | Tested | test_only tier |
| Integrity checks (14) | Tested | |
| Indicator engine | Tested | EMA intermediate/slow periods provisional |
| Scanner v0 | Tested | Attention order only; no trading score. Its ranking is unreliable on Yahoo data, because it sorts on relative volume first |
| AI provider layer (offline, Anthropic, fake) | Tested live | Anthropic live since `run_0f13b179dd6b4b81` (5 calls, $0.018) |
| Trader-skills adapter | Tested live | News and SEC facts live |
| TradingAgents adapter | Tested | One live run |
| Cost tracking and register | Tested live | $0.018 spent this month |
| Structured logging with redaction | Tested | |
| Streamlit workspace (9 sections) | Tested | Presentation only; several sections show planned content |
| Role 01 brief | Tested live | AI narrative on Sonnet 5.5. Its AI input lacks the other roles' details, so it can't yet explain why candidates were picked |
| Role 02 fundamentals | Tested live | SEC metrics plus AI interpretation on Haiku 5.5. It flagged an EPS basis mismatch worth checking |
| Role 03 news and catalysts | Tested live | AI grading on Haiku 5.5. 8-K items lack body text, and event times are unavailable |
| Role 04 sentiment | In development | Configured; data adapters in Stage 2 |
| Role 05 macro | In development | FRED key verified; the FRED and calendar adapters are Stage 2 work |
| Role 06 behavioral | Planned | Stage 2 |
| Role 07 derivatives | Deferred | Paid data |
| Roles 08, 09, 21 | Tested | |
| Role 10 order flow | Planned | Stage 2 (spread checks); full version deferred |
| Role 11 strategist | In development | Configured; tooling in Stage 3 |
| Role 12 regime | Planned | Stage 3 |
| Roles 13, 14, 15 (deep path) | Tested | Via TradingAgents, advisory only (ADR-032). Own bull/bear independence in Stage 4 |
| Role 16 risk engine | Planned | Stage 4. Policy configured: 14 approved limits (four provisional, ADR-033), 11 pending |
| Roles 17, 18 | Planned | Stage 5 |
| Roles 19, 20 | Planned | Stages 6 and 3 |
| Role 22 supervisor | In development | Logging, failure capture and costs done; heartbeats and alerts in Stage 5 |
| Role 23 audit | In development | Audit chain and config log done; account-rule checks in Stage 4 |
| Git repository | Implemented | Initialized at the end of Stage 1. First commit `1e416c5` on main, made with owner approval; nothing pushed |

## Live run results (2026-11-24)
- **Ingestion:** 10 symbols, 28 days of 1-minute bars from Yahoo (preliminary), 169,245 bars, 210 day-files with lineage hashes.
- **Integrity:** all 10 passed. Notes: data not execution-grade (expected), zero-volume extended-hours bars, two genuine 10% moves flagged (NVDA premarket 2026-11-23, AMZN after hours 2026-10-29).
- **Found and fixed:** Yahoo returns a still-forming "live" bar stamped with the current time. Ingestion now excludes such bars and records a `developing_bars_excluded` incident. The cache was rebuilt, and the rebuild is recorded in the audit log.
- **Scanner:** all 10 eligible. Research attention: NVDA, AVGO.
- **Research:** news for both (13 and 18 items). Fundamentals, sentiment and macro unavailable, with stated reasons.
- **Deep research:** NVDA rated **Underweight** by TradingAgents in 177 s, on the ChatGPT plan. This is AI research output, not a recommendation.
- **Cost:** $0.00 (no paid API calls).

## Live run with AI switched on (2026-11-24, evening)
- **Run `run_0f13b179dd6b4b81`:** 10 symbols ingested, all passed integrity. Candidates AVGO and GOOGL. 29 tasks succeeded, 2 skipped (06, 12), 37 findings, 52 seconds.
- **Live AI:** role 03 graded the news and role 02 interpreted SEC metrics for both candidates, and role 01 wrote the brief. 5 calls (4 Haiku, 1 Sonnet), $0.018. No malformed output, and no injection attempts found in the news.
- **Still unavailable:** role 04 (sentiment adapters) and role 05 (FRED and calendar adapters), both Stage 2 work.

## Tests
98 passed: indicators 17, data quality 18, schemas and storage 22, config and registry 13, AI and adapters 16, orchestration, workflow, costs, logging and dashboard 12. All offline: brokers, providers and models are mocked. The suite never places trades.

## Blocked: owner actions
Done on 2026-11-24, each verified: SEC identity, Alpaca paper keys, Anthropic key and FRED key.

| Item | Unblocks |
|---|---|
| Confirm EMA intermediate/slow periods | Stage 3 research |
| Choose who labels the headline evaluation set, and its size | Item 2.C accuracy evaluation |
| Long-term sleeve: is its 30% still reserved? | The equity base for the 1% per-trade limit |
| Approve 11 remaining risk limits; reconcile the 15% live-readiness bar | Stage 5 paper trading |
| Long-term sleeve investor (deferred, ADR-034) | Long-term automation |

## Assumptions
- Yahoo 1-minute bars are good enough to exercise the pipeline. No research conclusion is drawn from them.
- The XNYS calendar from `exchange_calendars` is authoritative for sessions and early closes.
- Regular-session bars drive the technical indicators. Premarket levels are computed separately (ADR-015).

## Known limitations
- AI roles have run live once (`run_0f13b179dd6b4b81`). Role 01's AI input doesn't include the other roles' details yet, so the brief can't explain why candidates were chosen.
- Corporate actions, point-in-time universes and survivorship controls are not built yet (Stages 2–3).
- Yahoo's extended-hours volume is often zero. This affects only extended-anchor VWAP, which is off by default.
- Yahoo's regular-session 1-minute volume is overstated: 4 to 14 times for NVDA and 1 to 6 times for AAPL against Alpaca SIP (27 Oct to 23 Nov 2026), varying by day. Closes match within 0.04%. Relative volume, the scanner ranking and possibly VWAP are distorted until Alpaca SIP is the main source (ADR-029).
- The orchestrator uses threads, not a distributed queue. A timed-out task's thread can't be killed, but it's isolated and recorded.
- Dashboard charts are Altair (no crosshair sync). The React/Lightweight Charts upgrade trigger is documented.

## Next: Stage 2
Plan approved on 2026-11-24 ([stage-2-plan.md](stage-2-plan.md), ADR-039): ten work items (2.A to 2.J) on five contracts (C1 to C5). Implementation starts with 2.A, the SIP data foundation. Later-stage work is registered in [backlog.md](backlog.md).
