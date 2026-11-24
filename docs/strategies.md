# Strategy Definitions

Strategy configurations live in [`config/strategies/`](../config/strategies). All are **planned**: research starts in Stage 3 once validation-grade data and the backtester exist (ADR-014). Nothing here is a claim that a strategy works.

## Shared methodology (owner's framework)
- **Timeframes:** 15-minute for trend and structure, 5-minute for setup, 1-minute for entry and exit timing.
- **Indicators** (from `config/indicators.yaml`, computed by code on completed candles):
  - three EMAs: fast 8; intermediate and slow are provisional placeholders (21 and 50) pending owner confirmation
  - session VWAP with ±1 and ±2 standard-deviation bands
  - RSI 14 and ATR 14 (provisional)
  - time-of-day relative volume
  - opening-range levels (5, 15, 30 minutes)
  - prior-session high, low and close; premarket high and low
- **Eligibility vs. scoring:** each strategy defines hard eligibility rules and its own scoring. No indicator or agent has to confirm every trade. Research decides which signals add predictive value. Correlated indicators don't count as independent confirmation (R11.1).

## Families
| ID | Family | Variants | Key research questions |
|---|---|---|---|
| `orb` | Opening-range breakout | Direct breakout; breakout then retest (tested separately). Ranges of 5/15/30 minutes | Do relative volume, liquidity, market direction, VWAP position, volatility or catalyst strength improve results? |
| `vwap` | VWAP pullback continuation; VWAP reclaim | Two independent hypotheses | Trend strength, EMA structure, relative volume, momentum recovery, behavior around VWAP |
| `gap_and_go` | Gap-and-go | Continuation after a qualifying premarket gap | Gap size, catalyst strength, relative volume, liquidity, market conditions. Does AI catalyst grading help? |

## Experiment design (per family)
| Variant | Contents |
|---|---|
| A | Simple non-AI baseline |
| B | Enhanced multi-timeframe technical version |
| C | B plus AI-assisted market intelligence (news, fundamentals, sentiment, behavioral) |
| D | Full decision system: regime, independent bull/bear research, portfolio selection, risk review |

A–D use identical risk limits, datasets, execution and cost assumptions. Ablation studies measure each component's contribution. Acceptance criteria are written down before out-of-sample tests ([validation.md](validation.md)).

## Later
Mean reversion and range-market strategies are added only after the research and validation infrastructure works reliably (R10.5).
