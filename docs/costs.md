# Operating Costs

Recurring items live in [`config/cost_register.yaml`](../config/cost_register.yaml). Variable AI spend is recorded per call in the `cost_events` table, by role, run and task. See `python -m trading_system costs`, or workspace G. Material recurring expenses need owner approval (ADR-011).

## Current register
| Item | Category | $/month | Status |
|---|---|---|---|
| Owner's Mac | infrastructure | 0 | Active |
| ChatGPT plan (TradingAgents deep research) | ai_inference | 0 attributed | Active. Existing subscription; runs count toward plan limits |
| Anthropic API (primary AI modules) | ai_inference | Variable, capped at 15 | Active since 2026-11-24 (ADR-027) |
| Alpaca paper brokerage | brokerage | 0 | Account open |
| Alpaca market data (IEX + historical SIP) | market_data | 0 | Active |
| Alpaca real-time SIP | market_data | ~99 (to verify) | Deferred, needs approval |
| Cloud server | infrastructure | ~5–10 | Deferred, before Stage 7 |
| SEC EDGAR, FRED | market_data | 0 | Active |

## Estimates by usage level
| Level | What runs | Estimated $/month |
|---|---|---|
| Stage 1–2 (now) | Free data, offline AI or a few cheap model calls, deep dives on the ChatGPT plan | 0–15 |
| Research with live AI modules | Haiku 5.5 for catalyst and fundamental checks (about $0.10 / $0.50 per million input/output tokens), Sonnet 5.5 for briefs ($2 / $10), around 1,000 calls a month | 5–15 (under the cap) |
| Trustworthy paper results | Above + real-time consolidated feed + cloud server | ~110–130 |
| Full specification | Level 2, options and positioning data, premium news, X API | Hundreds+ |

Model prices come from the Claude API reference (cached 2026-11-03). Data prices are unverified until the Stage 2 evaluation.

## Measured
- **TradingAgents deep dive:** 164 s for one ticker (AAPL, 2026-11-24), on the ChatGPT plan, so no per-call charge.
- **Stage 1 research run (10 symbols, Yahoo data):** 19 s and $0.00 without a deep dive; 3 min 20 s and $0.00 with one deep dive (2026-11-24).
- **First research run with live AI (2026-11-24):** 5 AI calls (4 on Haiku 5.5, 1 on Sonnet 5.5), $0.018, 52 seconds. The Sonnet brief was 80% of the cost. At one run per trading day, that's about $0.40 a month.
- **Month to date:** $0.018.

## Viability
On a small experimental account, any recurring cost above a few dollars a month exceeds plausible returns. Until a strategy shows a validated edge, the system is a research investment, and costs stay at the free tier. The economics are re-evaluated at each stage gate (R20.2).
