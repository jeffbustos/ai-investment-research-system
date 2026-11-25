# Data Sources and Data Quality

The machine-readable registry is [`config/data_sources.yaml`](../config/data_sources.yaml). Every stored bar carries its `source` and `classification`. Integrity checks flag data below the tier a task requires, and treat that as **critical** (fail closed) (ADR-012).

## Tiers
| Tier | Meaning | Allowed uses |
|---|---|---|
| `test_only` | Generated data | Tests and offline demos |
| `preliminary` | Free, partial, unofficial or single-venue | Plumbing, exploratory research. Never validation evidence or execution |
| `validation` | Consolidated history with documented coverage | Backtests and strategy validation |
| `execution` | Real-time consolidated feed | Paper and live decisions |

## Sources
| Source | Tier | What it covers | Main limitation | Cost | Status |
|---|---|---|---|---|---|
| Synthetic generator | test_only | Any symbol | Not market data | 0 | Integrated |
| Yahoo chart endpoint | preliminary | 1-minute bars incl. extended hours, about 30 days | Unofficial, personal use, may change. 1-minute volume overstated 1–14x against consolidated data; prices match (ADR-029) | 0 | Integrated (Stage 1 demos) |
| Alpaca IEX | preliminary | Real-time and historical, IEX venue only | About 2–3% of volume: distorts VWAP and relative volume | 0 | Keys configured, API verified (2026-11-24) |
| Alpaca SIP | validation, execution | Consolidated; 1-minute history at least 12 months back on the free account (verified) | Real time requires the paid plan (about $99/month, to verify) | 0 historical (verified) | Keys configured, API verified (2026-11-24) |
| SEC EDGAR | validation | XBRL facts, filings, 8-K feed | 8-K items have no body text; publication time only | 0 | Integrated (live since 2026-11-24) |
| Yahoo headline RSS | preliminary | Per-ticker headlines | Publication time only | 0 | Integrated |
| TradingAgents vendors | preliminary | Research context for deep dives | Reddit returned HTTP 404 in testing; FRED needs a key | 0 | Integrated |
| FRED | validation | Macro series | Point-in-time needs ALFRED; the adapter is Stage 2 work | 0 | Key configured and verified (2026-11-24) |
| Quiver Quant | preliminary | Congress, insider, dark-pool data | No subscription | 0 | Not used |
| Premium candidates | validation, execution | Tick, Level 2, options, news, estimates | Owner approval required | To verify | Not evaluated |

## Integrity checks (role 21)
`required_columns`, `empty`, `duplicate_timestamps`, `non_monotonic`, `ohlc_consistency`, `non_positive_price`, `negative_volume`, `minute_alignment`, `outside_sessions`, `session_coverage` (against the exchange calendar, including early closes), `stale` (during the regular session), `abnormal_move`, `source_grade`, `zero_volume_regular`. Critical findings block that symbol's downstream analysis. Ingestion records lineage (provider, tier, rows, file hash) for every file written. It removes duplicates explicitly and records an incident when it does.

## Known limitations (Stage 1)
- Free sources are preliminary. Stage 1 results show that the pipeline works. They say nothing about whether any strategy works.
- Yahoo's 1-minute volume is overstated. Checked against Alpaca SIP for 27 Oct to 23 Nov 2026, it ran 4 to 14 times too high for NVDA and 1 to 6 times for AAPL, varying by day, while closes matched within 0.04%. Relative volume, the scanner ranking and possibly VWAP are distorted on Yahoo data. Alpaca SIP becomes the primary intraday source first thing in Stage 2 (ADR-029).
- Corporate actions are not yet checked (Stage 2). Yahoo and Alpaca adjustments must be verified before any split-spanning backtest.
- No point-in-time universe or delisted-symbol data yet (survivorship-bias control comes in Stage 2–3).
- Sentiment, macro and calendar adapters are planned for Stage 2.
