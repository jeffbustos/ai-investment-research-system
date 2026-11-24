# Risk Management Policy

Source of truth: [`config/risk.yaml`](../config/risk.yaml). Only the owner changes it, and every change is recorded in the configuration log. The deterministic risk engine (role 16) arrives in Stage 4. **Stage 1 has no order path**, so no limit is enforced on orders yet. Limits are configuration plus tests.

## Approved by the owner
| Limit | Value |
|---|---|
| Risk per trade | 2% of sleeve equity |
| Daily loss stop | 5% of equity; no new trades for the rest of the day |
| Drawdown kill switch | 20% from peak; trading stops until the owner resets it |
| Max position | 25% of equity |
| Max orders per day | 10 |
| Liquidity | Price ≥ $5, average daily volume ≥ 1,000,000 shares |
| Intraday positions flat by | 15:55 ET |
| Short selling, options, margin | Off |
| STOP file | A file named `STOP` in the project root halts trading |
| Live-readiness drawdown bar | Under 15% during paper validation |
| Capital | $100 test stake, 70% intraday/swing and 30% long-term |

## Pending owner approval (value null, so paper trading stays blocked)
Weekly loss, monthly loss, max simultaneous positions, sector exposure, correlated exposure, max order size (intraday sleeve), max spread, max slippage, minimum data freshness, max holding time, earnings-event policy, economic-event policy. The Stage 4 engine refuses to enable paper trading while any required limit is pending (ADR-019).

## Account rules the engine must enforce
- **Cash account:** money from a sale settles in one business day. Buying with unsettled proceeds and then selling before they settle is a good-faith violation, and repeated violations restrict the account. With a small cash account, this limits how often capital can be reused in a day.
- **Margin-type account:** the pattern day trader rule applies to accounts below the current threshold. The 2025–26 rule changes are to be verified when the account is opened.
- Whichever applies is verified at account opening (ADR-002) and encoded in the engine.

## Principles
- A stop is not a guaranteed maximum loss: gaps, halts and fast markets can fill worse. Sizing assumes stop slippage.
- Partial fills, rejections, duplicates and stale data are handled deterministically. When in doubt, the engine rejects.
- AI can veto or flag. It can never approve a trade past these limits or change them.
- Emergency controls (pause everything, block new positions, disable strategies or roles, cancel orders, liquidate, revoke execution, revert to paper-only) are built and tested before any live deployment (Stage 4–5, R12.3).
