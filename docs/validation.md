# Validation Requirements

No strategy, model or agent change reaches paper or live trading on development results alone (R16, R5-20).

## Before any test
- Write the hypothesis, entry, exit, parameters, data, cost assumptions and **acceptance criteria** before the out-of-sample evaluation. Store them with the strategy version.
- Fix the chronological split: development (in-sample), validation (walk-forward), and a final holdout that is touched once.

## Data
- Validation-grade data only (consolidated, documented coverage). Preliminary data may only be used for plumbing and exploration.
- Point-in-time universes. Delistings, splits, dividends and other corporate actions handled, or the limitation disclosed.
- Timestamps verified against the exchange calendar. Indicators computed on completed candles only (ADR-017).

## Execution realism
- Entries at the next bar or later. No fills at prices that only appeared inside a candle.
- When the stop and the target both fall inside the same bar, assume the stop was hit first.
- Spread, slippage, commissions and regulatory fees modeled explicitly. Sensitivity reported at 2× the assumed costs.
- Paper results get a fill haircut, because Alpaca's paper fills ignore slippage and queue position.

## Statistics
- Walk-forward and out-of-sample tests, parameter sensitivity (stable plateaus, not spikes), bootstrap confidence intervals, stress periods, regime-specific results.
- Control multiple testing across variants and parameter sets (e.g., deflated Sharpe or Holm–Bonferroni on p-values). Report how many configurations were tried.
- At least 50 trades per variant before drawing conclusions. More when the result is marginal.
- Compare against cash, SPY, a simple rule and the non-AI variant (A).

## Agent contribution
- Ablation: variants A–D under identical risk, data and execution. Remove one component at a time and measure the out-of-sample change.
- Calibration: compare stated probabilities with observed frequencies before any probability is used for sizing.

## Gates
| Gate | Requirement |
|---|---|
| Stage 3 → 4 | A validation report per variant (costs, sensitivity, out-of-sample, sample size, limitations). Reproducible backtests |
| Stage 5 → 6 | 10 consecutive paper sessions with zero unreconciled orders. Emergency controls tested |
| Stage 6 → 7 (owner decision) | 4–6 weeks of paper trading, ≥ 50 trades per variant, profitable net of costs with the paper haircut, max drawdown < 15%, AI-vs-non-AI ablation, cost viability. Explicit owner approval |
