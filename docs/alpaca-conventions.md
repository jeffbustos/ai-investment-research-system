# Alpaca market data conventions

**Status:** draft for review (Stage 2 item 2.A). Volume-sensitive work (2.G) waits until this document is reviewed.
**Last checked:** 24 Nov 2026. Observations below come from direct API checks on that date, mostly AAPL on Friday 20 Nov 2026 (SIP feed, raw prices) and NVDA on 7 Jun 2024. Statements from Alpaca staff come from the Alpaca community forum (2022 to 2024) and are cited; they aren't a formal specification and could change.

## 1. Feeds and the 15-minute delay

- **SIP** is the consolidated tape (every US exchange and off-exchange venue) and is the research feed (ADR-029). **IEX** is a single venue.
- On the free plan, Alpaca refuses SIP requests whose end falls inside the most recent 15 minutes ("subscription does not permit querying recent SIP data", verified 24 Nov 2026). Older SIP data is free.
- Alpaca staff say that when the feed isn't named and the request ends inside the last 15 minutes, the free plan returns bars built from IEX trades only. This system always names the feed, so it can't receive IEX data labeled as SIP.
- Every request ends at the entitlement-safe time: request time minus the configured delay (`settings.data.feed_delay_seconds.sip`, 900 s) minus a margin (`request_margin_seconds`, 60 s). A paid real-time plan would set the delay to 0 in configuration; nothing else changes.

## 2. How a minute bar is built

| Field | Convention | Evidence |
|---|---|---|
| Timestamp | The start of the minute; the bar covers trades from t to t + 1 minute, start included, end excluded. The bar completes at t + 1 minute. | Staff (forum thread 14272, May 2024); the 9:30 bar holds trades stamped 9:30:00 to 9:30:59. |
| Existence | A bar exists only for a minute with at least one valid trade. Missing minutes are normal in thin instruments and outside regular hours; they aren't errors by themselves. | Staff (thread 12024, 2023 and 2024). |
| Volume | Every trade except conditions **M** (market center official close), **Q** (market center official open) and **9** (corrected consolidated close). Odd lots, intermarket sweeps (F), extended-hours trades (T), derivatively priced trades (4), qualified contingent trades (7), average-price trades (W), prior-reference trades (P) and out-of-sequence trades (Z) are all included. | Staff (threads 14272 and 11750, 2024; thread 8255 in 2022 listed only M and Q). **Verified exactly:** AAPL 20 Nov 2026, 9:30 bar 3,717,902 shares, 16:00 bar 17,730,219, 8:00 bar 763, each equal to the sum of trades excluding M, Q and 9. |
| Trade count (`n`) | The number of trades in the bar, with the same exclusions as volume. | 9:30 bar: 15,067 trades, 2 of them Q, bar count 15,065. |
| Open, high, low, close | Exclude odd lots and other non-price-setting conditions. Staff list the conditions excluded from the close as B, W, 4, 7, 9, C, G, H, I, M, N, P, Q, R, T, U, V and Z. **But extended-hours minute bars do take their prices from Form T trades**: the 8:00 bar's 42 trades were all T, and the bar has prices. The T exclusion therefore doesn't apply to minute bars as the staff list suggests. | Staff (threads 12024, 14227, 8255); direct observation. |
| Bar VWAP (`vw`, stored as `bar_vwap`) | Volume-weighted average trade price over the bar's trades: sum of price × size divided by sum of size. It is computed over a **subset** of the trades in bar volume, not exactly the same set: our recomputation over the volume trades differed from `vw` by 0.05 to 6 basis points across five sampled bars. In two pre-market bars it matched exactly once odd lots were excluded. | Staff (thread 11750, Jul 2024; thread 14272); direct recomputation from trades. |

**Combining bar VWAPs.** Weighting each bar's `vw` by its volume approximates a session VWAP but doesn't reproduce a trade-level VWAP exactly, because the two fields cover different trade sets (a few basis points per bar in our sample). The indicator engine's session VWAP uses typical price, (high + low + close) / 3, weighted by bar volume, which is a further approximation.

Measured over five years of SIP regular-session bars (1,272 sessions each for AAPL and MSFT), the typical-price VWAP against the VWAP built from bar VWAPs:

| | AAPL | MSFT |
|---|---|---|
| Whole session, median difference | 0.28 bp | 0.35 bp |
| Whole session, 95th percentile | 1.25 bp | 1.39 bp |
| Running VWAP at each minute, median | 0.52 bp | 0.66 bp |
| Running VWAP at each minute, 95th / 99th percentile | 3.96 / 10.40 bp | 4.77 / 12.67 bp |
| Running VWAP, largest | 57 bp | 62 bp |

The end-of-day figures agree closely; the intraday running VWAP, which strategies use, can differ by 10 basis points or more, mostly early in the session when few bars have accumulated. Before 2.G relies on VWAP, 2.B should compare both against a trade-level VWAP and decide whether the indicator engine switches to bar VWAPs where the feed provides them.

## 3. Opening and closing auctions

Observed on AAPL, 20 Nov 2026:

- **Opening auction.** The opening cross print (conditions O and X, 2,914,685 shares at $353.00) falls in the **9:30 bar** and made up 78% of that bar's volume. Its duplicate "official open" record (condition Q) is excluded, so the auction counts once.
- **The 9:30 bar's open isn't the auction price.** The bar opened at $352.865, the first valid trade of the minute. Alpaca staff confirm the rule: the open is the first trade that passes the price filter, not the opening auction price.
- **Closing auction.** The closing cross print (condition 6, 14,712,751 shares at $342.56) falls in the **16:00 bar** and made up 83% of that bar's volume. Its duplicate "official close" record (condition M) is excluded.
- **The 16:00 bar's prices come from after-hours trades.** The rest of that bar is Form T trades. Its close was $344.65 and its high $344.84, set by after-hours trades, not the $342.56 closing auction. Its VWAP ($342.56) is dominated by the auction.
- **The 15:59 bar's close is the last regular-hours trade**, not the official closing price.

**What this means here**
1. The 16:00 bar is stored and labeled `close_boundary`, outside the 390 regular minutes (2.A). Regular-session volume built from the 9:30 to 15:59 bars therefore **includes the opening auction but excludes the closing auction**, which is often the largest single print of the day. Including the 16:00 bar would add the closing auction plus up to a minute of after-hours trades. The owner decided on 2026-11-27 (ADR-047): the closing auction counts in completed daily volume and VWAP, and stays out of pre-close signals. Adding the whole 16:00 bar would also add after-hours trades, so only the eligible auction trades are added (§9).
2. The indicator engine's prior close (`prev_close`) is the close of the last regular-session bar, not the official closing auction price. Gaps measured against it can differ from gaps measured against the official close. The official open and close prices are available from Alpaca's auctions endpoint (`/v2/stocks/auctions`); 2.B should decide which reference the gap uses.

## 4. Odd lots

Odd lots (condition I, fewer than 100 shares) are included in volume and trade count but excluded from high and low. They are a large share of trades: 10,018 of the 15,067 trades in AAPL's 9:30 bar were odd lots.

## 5. Adjustments

- Alpaca serves `raw` (as traded), `split`, `dividend` and `all`. The system stores **raw** and **split** separately (contract C1).
- **Split-adjusted series** (verified on NVDA's 10-for-1 split, ex-date 10 Jun 2024, using the 15:00 bar of 7 Jun 2024): volume is multiplied by exactly 10 and trade count is unchanged. Prices are divided by 10 **and rounded to the cent**: raw close $1,206.033 became $120.60, not $120.6033, and the VWAP $1,204.9967 became $120.50. Provider-adjusted prices therefore lose sub-penny precision, about 4 basis points at most on a $120 price.
- **Research reads raw prices** (C3 price basis). Absolute gates such as the $5 minimum use raw prices. Comparisons across sessions use a split basis the system computes itself from raw prices and the corporate-actions table as of the cutoff (`trading_system/data/price_basis.py`): prices divided by the split ratio and volume multiplied by it, at full precision. Provider split-adjusted series are kept for labeled comparisons only.

## 6. Corporate actions

- Alpaca's corporate-actions endpoint returns cash dividends, splits and other actions with an `id`, the symbol, CUSIP, and ex, record, payable and process dates. **There is no declaration date.**
- **The request's start and end filter on the process date, not the ex-date** (verified 24 Nov 2026: AAPL's May 2024 dividend, ex-date 10 May, appears only when the window includes its process date, 16 May). Splits are processed on their ex-date; cash dividends on their payable date, which can be weeks later.
- The system pads fetch windows forward by 90 days, versions each action by content (a corrected action becomes a new version, and earlier versions stay readable), and records which process-date window each fetch covered (counting only process dates up to the day of the fetch).
- Under the C3 as-of rules, prospective runs and audit replay see only versions retrieved by the cutoff; archive research counts an action from its ex-date. If the corporate actions for a run's window aren't established, comparisons across sessions are reported as unavailable rather than computed on mixed price bases.
- **Known risk:** a split processed on its ex-date morning may not be in a fetch made earlier that morning. A run in that window would then show the split as a large overnight gap. Mitigation is open: an overnight-gap check in role 21, or refusing cross-session comparisons on a symbol's ex-dates until the action is processed.

## 7. Coverage

- Coverage is measured against the exchange calendar: 390 regular minutes per session, or fewer on early-close days (210 on a 1 p.m. close), with the 16:00 close-boundary bar tracked separately. Sessions with no rows are reported, not skipped.
- Shortfalls are classified from evidence: zero rows; likely provider outage (the same minutes missing for at least three symbols at once; no market-wide trading halt occurred in the five-year window); possible halt (a block of five or more minutes missing for one symbol only); likely provider gap (scattered missing minutes in an instrument trading at least 100 times a minute); inactivity or gap (scattered missing minutes in thinner trading). Confirming a halt needs the exchanges' halt history, which the system doesn't yet have.
- Example from the plan's facts: on 24 Nov 2021 SIP returned 311 of 391 bars for GOOGL, which is implausible for a liquid stock and points at a provider gap.

## 8. Open items

1. ~~Owner decision on the 16:00 bar.~~ Decided 2026-11-27 (ADR-047); calculation in §9. Still to verify: the source of auction records (below).
2. 2.B: gap reference (the last regular trade, or the official close from the auctions endpoint); VWAP accuracy against trade-level VWAP over full sessions.
3. Which exact conditions the bar VWAP excludes (it differs slightly from the volume set).
4. Whether late-reported or corrected trades (conditions Z, U, 9) change bars Alpaca has already published, and how fast. The C2 revision history will record any change when data is refetched.
5. A halt-history source, to confirm or rule out halts in the coverage report.

## 9. Closing auction in daily statistics (ADR-047)

Approved by the owner on 2026-11-27. Not yet implemented in code.

**Session boundaries.** Times are US Eastern; a bar's label is the start of its minute and it completes one minute later.

| Segment | Bars (full day) | Bars (1 p.m. early close) | Stored label |
|---|---|---|---|
| Premarket | 4:00 to 9:29 | 4:00 to 9:29 | `pre` |
| Regular minutes (390, or 210) | 9:30 to 15:59 | 9:30 to 12:59 | `regular` |
| Close-boundary bar | 16:00 | 13:00 | `close_boundary` |
| After hours | 16:01 to 19:59 | 13:01 to 16:59 | `post` |

The opening auction falls in the 9:30 bar and is already part of the regular minutes (§3). The closing auction falls in the close-boundary bar, which also holds after-hours (Form T) trades.

**Eligible closing-auction trades.** The closing-cross prints for that session from the primary listing exchange (condition 6 on SIP). Excluded: the duplicate official-close record (condition M, which Alpaca already drops from volume), the corrected consolidated close (condition 9), and every other trade in the close-boundary bar, including Form T after-hours trades. The close-boundary bar as a whole is never added, because its volume, close and high include after-hours trades.

**Calculation.** For one symbol and one session, with regular-minute bars *i* (volume *v<sub>i</sub>*, provider bar VWAP *w<sub>i</sub>*) and closing-auction volume *A* at price *P*:

- Regular-minute volume: *V<sub>reg</sub>* = Σ *v<sub>i</sub>*
- **Completed daily volume:** *V<sub>day</sub>* = *V<sub>reg</sub>* + *A*
- **Completed daily VWAP:** (Σ *w<sub>i</sub>* · *v<sub>i</sub>* + *P* · *A*) / *V<sub>day</sub>*

If several eligible auction prints exist, *A* is their total size and *P* their size-weighted price. On the free SIP feed a completed daily statistic exists only after the session's close plus the feed delay and margin (ADR-040), once the auction record is visible in the run's snapshot.

**Where the auction is excluded.** Every pre-close intraday signal uses regular minutes only: the running session VWAP and the qualification VWAP (2.G), cumulative time-of-day relative volume, opening ranges, intraday scans, and forward-log baselines (2.D). Relative-volume baselines built from completed sessions compare like with like: cumulative regular-minute volume up to the same time of day, never completed daily volume against a partial session.

**Not changed by ADR-047.** The gap's prior-close reference stays the last regular-minute bar (15:59, or the last minute before an early close); whether to use the official closing price instead is still open for 2.B (§3). Coverage still counts regular minutes only, with the close-boundary bar tracked separately (§7).

**Missing auction data.** If the auction record for a session isn't available, completed daily volume and VWAP are marked incomplete. The regular-minute figures stay available under their own labels; they are never presented as the completed daily figure.

**Open before implementation.**
1. Source: trade-level condition-6 prints (exact, but needs a trades request per session) or Alpaca's auctions endpoint (`/v2/stocks/auctions`, one request per range). Check that both agree on a sample before choosing.
2. Confirm on several symbols and dates, including an early close, that the closing cross always lands in the close-boundary bar.

## Sources

- Alpaca community forum, staff posts (Dan Whitnable, Alpaca): [Historical VWAP data very wrong](https://forum.alpaca.markets/t/historical-vwap-data-very-wrong/14272) (May 2024); [How to re-calculate VWAP from daily history bar](https://forum.alpaca.markets/t/how-to-re-calcuate-vwap-from-daily-history-bar/11750) (2023 to 2024); [Open/Close daily bar prices vs auction prices](https://forum.alpaca.markets/t/open-close-daily-bar-prices-vs-open-close-auction-prices-on-primary-exchange/14227) (May 2024); [Get most recent bars](https://forum.alpaca.markets/t/get-most-recent-bars/12024) (2023 to 2024); [Duplicates in historic trades](https://forum.alpaca.markets/t/duplicates-in-historic-trades/8255) (Feb 2022).
- A user's reconstruction of the exclusion sets (not an Alpaca specification): [Trade or bars data inaccuracy](https://forum.alpaca.markets/t/trade-or-bars-data-inaccuracy/13850) (Mar 2024).
- Direct checks against Alpaca's historical trades, bars and corporate-actions endpoints, 24 Nov 2026 (scripts not kept; rerun on request).
