# Status Register

Last updated: 2026-11-27 (Stage 2 in progress: 2.A implemented and tested, acceptance pending; repository published). Earlier sections dated 2026-11-24 record the end of Stage 1. Statuses: planned → in development → implemented → tested → validated. Also blocked and deferred. **Tested** means automated tests passed, plus live runs where stated. **Validated** (out-of-sample, statistical) applies to nothing yet. Configured is not tested.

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
| Market store (Parquet + DuckDB) | Tested | Stage 2.A: feed and adjustment isolation (C1), immutable revisions with pinned run snapshots (C2), point-in-time cutoffs (C3), legacy migration. Contract tests in `test_stage2_data.py` |
| Market calendar | Tested | Holidays, early closes, DST, extended hours |
| Yahoo provider (preliminary) | Tested | Live. Still-forming bars excluded at ingestion and recorded. Prices verified against Alpaca SIP; 1-minute volume overstated 1–14x (ADR-029) |
| Alpaca provider (IEX/SIP) | Tested | Default research feed (SIP). Five-year SIP backfill ran locally on 2026-11-24/25: 13 symbols, Nov 2021 to Nov 2026, raw and split series, 166 corporate actions, no failed chunks (local log `data/logs/backfill-sip-2026-11-24.log`, not in the repository). Resumable month-chunk backfill tested |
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
| Git repository | Implemented | Public on GitHub as `jeffbustos/ai-investment-research-system` since 2026-11-27. Workflow in [handoff.md](handoff.md); confidentiality rules in [confidentiality.md](confidentiality.md) |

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
**2026-11-27: 123 passed** on Python 3.12.16 (Linux), with library versions pinned to the project's macOS environment, run against a clean export of the repository: Stage 2 data contracts 24, schemas and storage 23, data quality 18, indicators 17, AI and adapters 16, config and registry 13, orchestration, workflow, costs, logging and dashboard 12. Evidence in [test-runs.md](test-runs.md).

All tests are offline: brokers, providers and models are mocked or replaced with fixtures. The suite never places trades. Passing tests show the software behaves as specified. They are not evidence that any strategy works (that is Stage 6).

**GitHub Actions:** the merge commit `08ff941` on `main` passed (run 46098259170, 2026-11-27). The 2026-11-27 corrections branch also passes locally (123 passed, macOS). Details in [test-runs.md](test-runs.md).

Earlier: 98 passed at the end of Stage 1 (2026-11-24).

## Blocked: owner actions
Done on 2026-11-24, each verified: SEC identity, Alpaca paper keys, Anthropic key and FRED key.

| Item | Unblocks |
|---|---|
| Confirm EMA intermediate/slow periods | Stage 3 research |
| Choose who labels the headline evaluation set, and its size | Item 2.C accuracy evaluation |
| Long-term sleeve: is its 30% still reserved? | The equity base for the 1% per-trade limit |
| Approve 11 remaining risk limits; reconcile the 15% live-readiness bar | Stage 5 paper trading |
| Should session volume and VWAP include the 16:00 close-boundary bar (closing auction)? Default until decided: stored separately, excluded | 2.A conventions review; 2.G qualification VWAP and gap reference |
| Confirm the per-session reading of the 2.A coverage acceptance ([stage-2-plan.md](stage-2-plan.md), 2.A) | 2.A acceptance |
| Long-term sleeve investor (deferred, ADR-034) | Long-term automation |

## Assumptions
- Yahoo 1-minute bars are good enough to exercise the pipeline. No research conclusion is drawn from them.
- The XNYS calendar from `exchange_calendars` is authoritative for sessions and early closes.
- Regular-session bars drive the technical indicators. Premarket levels are computed separately (ADR-015).

## Known limitations
- AI roles have run live once (`run_0f13b179dd6b4b81`). Role 01's AI input doesn't include the other roles' details yet, so the brief can't explain why candidates were chosen.
- Corporate actions are stored as versioned records (2.A). Point-in-time universes and survivorship controls are not built yet (Stage 3).
- Yahoo's extended-hours volume is often zero. This affects only extended-anchor VWAP, which is off by default.
- Yahoo's regular-session 1-minute volume is overstated: 4 to 14 times for NVDA and 1 to 6 times for AAPL against Alpaca SIP (27 Oct to 23 Nov 2026), varying by day. Closes match within 0.04%. This distorted relative volume and the scanner ranking on Yahoo data. Since 2.A, research defaults to Alpaca SIP, and Yahoo is kept for diagnostics (ADR-029, ADR-040).
- The orchestrator uses threads, not a distributed queue. A timed-out task's thread can't be killed, but it's isolated and recorded.
- Dashboard charts are Altair (no crosshair sync). The React/Lightweight Charts upgrade trigger is documented.

## Stage 2 progress
Plan approved on 2026-11-24 ([stage-2-plan.md](stage-2-plan.md), ADR-039): ten work items (2.A to 2.J) on five contracts (C1 to C5). Later-stage work is registered in [backlog.md](backlog.md).

| Item | Status | Evidence and open points |
|---|---|---|
| 2.A SIP data foundation | Implemented and tested. **Acceptance pending** | Contracts C1, C2 and the C3 run phases built (ADR-040), 24 Stage 2 tests pass, five-year backfill complete locally. Open: (1) coverage evidence is not yet recorded; it must be the per-instrument, per-session result with every shortfall classified, not the five-year aggregate alone (clarification in [stage-2-plan.md](stage-2-plan.md), pending owner confirmation), (2) [alpaca-conventions.md](alpaca-conventions.md) is a draft awaiting review, (3) the independent Codex code inspection planned after implementation has not run, (4) the 2016 backfill (non-blocking) has not run |
| 2.B to 2.J | Planned | Not started. 2.B adds the cross-source accuracy checks |

## Next
1. Owner: review and merge the 2026-11-27 corrections pull request, confirm the per-session coverage reading, and decide the 16:00 close-boundary question.
2. Record the 2.A per-session coverage evidence and review the conventions document.
3. Run the independent Codex code inspection of 2.A through a pull request ([handoff.md](handoff.md)).
4. Then 2.B, financial-accuracy checks.
