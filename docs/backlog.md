# Backlog

Later-stage work registered from the independent review and the owner's decisions of 2026-11-24 (ADR-037). Nothing here is built in Stage 2. Each item names the stage where it belongs.

## Before and during Stage 3: quantitative research
- **Focused source review before the backtester is built:** QuantDinger's statistical-validation code (Benjamini-Hochberg false-discovery control, probability of backtest overfitting, deflated Sharpe ratio, block-bootstrap Monte Carlo) and QuantConnect LEAN's fill, fee and slippage models. Prefer established statistical libraries over custom implementations of complex methods. Any reuse passes license, dependency, security and suitability review. The README-level look of 24 Nov 2026 is not a source-code assessment.
- **Backtester:** next-bar entries, conservative handling when stop and target fall in one bar, spreads, slippage and fees, chronological train, validation and holdout splits, walk-forward testing, multiple-testing control, and dependence across correlated signals (ten stocks moving on one event are not ten independent observations). Parameter sensitivity favors stable regions over isolated optima.
- **Quote sampling:** historical quotes sampled by rules fixed in advance at actual signal timestamps, never chosen by outcome, to build conservative spread and execution-cost estimates.
- **Broader research universe** using point-in-time historical constituents where available. Today's survivors alone don't remove survivorship bias.
- **Provisional portfolio and risk assumptions** (sizing, capital limits, correlated exposure, simultaneous positions) fixed before any portfolio-level backtest.
- **Historical AI experiments** are labeled exploratory: pretrained knowledge may contaminate them. Prospective results from the forward log carry more weight.
- **Regime classifier v1** with no future information.

## Stage 4: decision and risk
- **Opportunity ledger:** every evaluated opportunity, including those rejected by risk, by AI, for capital, for data quality, or missed through latency, with hypothetical outcomes under predefined execution assumptions.
- **Risk engine details:** settled-cash and buying-power tracking, correlated and aggregate exposure, and for each limit whether it blocks new entries or forces cancellation or liquidation.
- **STOP semantics:** pause new entries, cancel pending orders, keep managing open positions, emergency liquidation. Never disable protection for open positions.
- **Remaining risk decisions:** the 11 pending limits, and reconciling the 15% live-readiness drawdown bar with the 10% kill switch.
- **Long-term sleeve allocation:** reserved 30% or the full account intraday (open question).

## Stage 5: automated paper trading
- **Level 3 data checks:** freshness, feed latency, spreads, halts, market status, provider outages.
- **Latency targets** (provisional: movement detection under 2 seconds after bar receipt, news retrieval about 1 to 5 seconds, primary-source retrieval about 2 to 10 seconds, AI classification about 3 to 15 seconds), measured rather than assumed.
- **Broker verification:** fractional market, limit, stop and stop-limit orders, durations, bracket orders, minimum notional, extended-hours rules. Risks of client-side stops if protective orders aren't supported for fractional shares.
- **Two readiness gates:** engineering readiness (safe simulated brokerage operations) separate from strategy readiness (evidence that justifies forward testing).
- **Resilience:** network and API outages, process crashes, interrupted runs, Mac sleep and shutdown, broker disconnection, AI outages (protective actions keep working without AI), notifications.
- **Results kept three ways:** actual paper results, conservatively adjusted results, and backtested expectations, never overwritten.
- **Real-time feed decision,** informed by the IEX vs SIP study (Stage 2, item 2.I).

## Stage 6: performance and learning
- **TradingAgents treatment comparison** through shadow portfolios: A) no TradingAgents, B) context only, C) affects ranking, D) affects size within limits, E) bearish rating vetoes. Judged on net profit, expectancy, profit factor, drawdown, missed winners, avoided losses, latency and cost, not accuracy alone.
- **Agent contribution and ablation;** confidence calibration.
- **Learning cadence:** daily, weekly, monthly and quarterly reviews; continuous drift and degradation monitoring.
- **Reporting:** gross, after execution costs, and after all operating costs, with AI cost by role.

## Stage 8, or when a measured need justifies it
- Bearish strategies (opening-range breakdown, VWAP rejection, gap-down continuation), mean reversion, range, relative strength and weakness, market-neutral approaches.
- Inverse ETFs, unleveraged first. Leveraged ones are separate instruments with daily-reset behavior.
- Options (unsuitable for a very small account), order-book data, machine learning and reinforcement learning, premium data, cloud hosting, dashboard redesign, multi-user and commercial features.
- Long-term sleeve implementation, after automated intraday paper trading works (ADR-034).

## Research hypotheses
Registered as questions, not conclusions:
1. Do management-change catalysts behave differently from earnings catalysts in gap-and-go?
2. Do verified catalysts outperform unverified ones?
3. Do extreme gaps favor continuation or reversal?
4. Does catalyst novelty predict intraday follow-through?
5. Does relative strength against SMH or QQQ improve selection?
6. Do long-horizon bearish ratings predict weak intraday momentum?
7. Does abnormal premarket volume make opening-range breakouts more reliable?
8. How much does inaccurate volume change which stocks qualify?
9. How often do IEX and SIP disagree on signals and their timing?
10. How far apart are the price move, the official filing and the news headline?
11. Does TradingAgents help as context, in ranking, in sizing, or as a veto?
