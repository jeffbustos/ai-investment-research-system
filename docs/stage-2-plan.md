# Stage 2 Plan: Data and Market Intelligence

**Status:** revision 8, **approved by the owner on 2026-11-24** (ADR-039). Seven independent Codex review rounds ran (ADR-037; rounds 6 and 7 authorized by the owner beyond the five-round cap). The review ended without a formal APPROVED verdict: the final round raised one medium finding, fixed in revision 8 without re-review, as the owner agreed. See [stage-2-review-log.md](stage-2-review-log.md). Drafted 2026-11-24.

## Objective
Give the system trustworthy market data and reliable point-in-time catalyst records, so Stage 3 tests strategies on evidence rather than data artifacts. Automated trading stays the primary deliverable. Every item below feeds data quality, research quality, or later trading decisions.

## Scope
Exactly ten work items, 2.A to 2.J, built on five cross-cutting contracts (C1 to C5). Later-stage recommendations live in [backlog.md](backlog.md) and are not built in Stage 2. Real-time trading decisions are out of scope; Stage 2 research runs on delayed consolidated data.

## Decisions in force
ADR-029 (SIP is the primary intraday source), ADR-030 (Stage 1 accepted as infrastructure only), ADR-031 (all available SIP history, five years first, per-instrument coverage), ADR-032 (TradingAgents advisory), ADR-033 (provisional risk limits), ADR-034 (long-term sleeve deferred), ADR-035 (swing separate), ADR-036 (experimental account size), ADR-037 (ten items plus independent review), ADR-038 (fast and slow paths, authority table).

## Facts this plan builds on (verified 2026-11-24)
- Alpaca SIP 1-minute bars exist from 4 Jan 2016 for all 13 symbols: the 10 candidate stocks plus SPY, QQQ and SMH. Each bar carries open, high, low, close, volume, trade count (`n`) and the provider's bar VWAP (`vw`).
- **The free account refuses SIP data from the most recent 15 minutes** ("subscription does not permit querying recent SIP data"); data 16 or more minutes old is returned. SIP is therefore a delayed feed for this project.
- A complete regular session returns 391 bars from 9:30 to 16:00 inclusive: 390 regular minutes plus a 16:00 bar, probably closing-auction prints. The current session filter drops the 16:00 bar, so daily volume currently excludes the closing auction.
- Coverage is uneven on some days. On 24 Nov 2021, a full session, SIP returned 311 bars between 9:30 and 16:00 inclusive for GOOGL, 366 for AVGO, 378 for NFLX and 388 for AMZN; the other nine symbols returned all 391.
- Alpaca bars support `raw`, `split`, `dividend` and `all` adjustments. Alpaca's corporate-actions endpoint returns cash dividends and splits with ex-date, record date, payable date and process date, but no declaration date.
- The existing store holds only Yahoo rows: 177,282 rows labeled `yahoo_chart`, preliminary. Yahoo's intraday adjustment convention is undocumented.
- Yahoo's 1-minute volume runs 4 to 14 times SIP for NVDA and 1 to 6 times for AAPL (27 Oct to 23 Nov 2026), varying by day; closes agree within 0.04%. No split occurred in that window (NVDA raw and split-adjusted prices are identical).
- Alpaca's news endpoint works on the free account but returned no items for NVDA in test windows in 2017 and 2021.
- SEC EDGAR filing indexes give exact acceptance times (NVDA's 23 Nov 8-K: 8:57:54 a.m. ET). NVDA's price jumped in the 8:55 bar, and Alpaca's news headline arrived at 9:31. With the 15-minute delay, a prospective run could first see the bar labeled 8:55 (completed 8:56) at about 9:11, after the filing.
- SEC company-facts data carries each fact's filing date and accession number, so fundamentals can be rebuilt as of a past date.
- The current indicator engine computes session VWAP from typical price, (high + low + close) / 3, weighted by bar volume. That approximates, and can differ from, a VWAP built from the provider's bar VWAPs.
- Current code the contracts must change: `MarketStore.write_bars` replaces rows by timestamp within a symbol-day partition and writes through a fixed temporary filename; partitions aren't keyed by feed; roles 21 and 09 call `load_bars` independently; the CLI and workflow default to Yahoo and ingest after the run starts; roles 02 to 05 receive no decision cutoff; the news adapter shares one `news_state.json`; the TradingAgents adapter attaches the newest report folder for a symbol; the AI budget is checked before a call and recorded after it, and pricing charges input and output tokens; the Anthropic adapter raises on refusal, truncation, missing text and invalid JSON before it captures usage, uses SDK retries (2), and enables a server-side fallback for non-Haiku models priced at the primary model's rate; the orchestrator can time out a task while its worker thread continues.

## Cross-cutting contracts

### C1. Feed and adjustment isolation
- Market data is stored as separate series keyed by feed (`sip`, `iex`, `yahoo`, `synthetic`) and adjustment (`raw`, `split`, or `unknown` for legacy data whose convention isn't established). Feed and adjustment are part of the storage path and of every record.
- Every read names the feed and adjustment it expects and fails if they're missing. There is no silent fallback to another feed or adjustment.
- Research, scanning and the dashboard default to SIP. The CLI defaults change from Yahoo to SIP. Yahoo ingests are diagnostic and write only to the Yahoo series.
- **Legacy migration:** first inventory every legacy row by source and adjustment (today: Yahoo only). Keep the original files and their checksums as read-only audit artifacts. Migrated rows get new fingerprints under `feed=yahoo, adjustment=unknown`. Unknown-adjustment rows never enter like-for-like quality verdicts; they can only produce diagnostic comparisons (2.B). Any overlap the old timestamp replacement destroyed is recorded as unrecoverable. Authoritative SIP history is rebuilt from the provider, never converted from legacy rows.
- **Test:** a Yahoo ingest after a SIP ingest leaves every SIP research input byte-identical; the migration inventory matches the legacy row counts.

### C2. Immutable revisions, quality decisions and pinned snapshots
- Each write publishes a new immutable revision of a partition, identified by its content fingerprint. Publication is atomic: a uniquely named temporary file, then an atomic switch of the partition's current-revision pointer under a per-partition lock. Concurrent writers to one partition are serialized, so no update is lost; old revisions stay readable.
- Each revision records its **visibility time**: when it became the current revision. The pointer history is retained.
- The content fingerprint covers normalized bar data only (symbol, feed, adjustment, timestamp, OHLCV, trade count, VWAP). Identical data always yields the same fingerprint. A provider correction yields a new revision, logged as a revision rather than an error. Retrieval metadata (request parameters, retrieval time) is stored beside the revision, outside the hash.
- A snapshot for a cutoff holds, for each partition, the latest revision whose visibility time is at or before the cutoff.
- **Quality decisions are versioned records** (admit, warn, quarantine), each naming the revision IDs it covers and its decision time. A run's manifest records the decisions that admitted its inputs.
- **Enforcement:** new research and strategy runs read through the current quality decisions and refuse quarantined revisions. Audit replay (C3) reads a run's original inputs under the decisions in its manifest and reports any later quarantine of those inputs, without silently changing the original record.
- **Tests:** with revision A visible Monday and correction B Tuesday, a Monday cutoff selects A and a Wednesday cutoff selects B; a revision published mid-run doesn't change the run's inputs; a simultaneous backfill and refresh of one partition lose no data; new runs refuse a quarantined revision; replaying Monday after a Tuesday quarantine reproduces Monday's inputs and reports the quarantine.

### C3. Run phases, cutoffs, artifacts and as-of reads
**Run phases**
1. **Preparation:** ingestion and refreshes finish.
2. **Evidence cutoff:** a live run's cutoff is the end of preparation. A historical run keeps the cutoff it was given. The cutoff governs external evidence: bars, revisions, news, filings, corporate actions, macro data and verifications.
3. **Snapshot:** the run pins the C2 snapshot for that cutoff.
4. **Decisions:** every role, 02 to 05 included, receives the cutoff and reads external evidence only through the snapshot and the as-of rules below.

**Same-run artifacts:** outputs a run generates (classifications, findings, scans, briefs) are stored as immutable artifacts with their generation times. Each downstream step records the exact artifact IDs it consumed, so role 01's brief lists the findings it used. A generated artifact may be consumed by later steps of the same run even though it was created after the evidence cutoff; it may not consume external evidence from after the cutoff. TradingAgents reports that finish after the run ends attach as separate records, outside the original decision record.

**SIP request window:** every SIP request ends at an entitlement-safe time, the request time minus the 15-minute delay minus a configured safety margin. This is separate from the evidence cutoff, and both CLI ingestion and research preparation use it, so a default run never asks for the restricted window.

**Freshness by feed:** a SIP run on the free account expects data up to 15 minutes before the cutoff, and its staleness threshold is that delay plus a configured tolerance. The existing 180-second staleness check applies only to real-time feeds (IEX now, a paid real-time feed later). Real-time decisions are out of Stage 2 scope; 2.I informs the Stage 5 feed choice.

**Three times per bar:** each bar keeps its label (the provider's bar start, for example 8:55), its completion (label plus one minute, 8:56) and its visibility (when the revision containing it became visible; on the delayed feed, no earlier than completion plus 15 minutes, about 9:11). A bar's event time is its completion, and nothing can detect it before its visibility. News and filing events likewise keep event, publication and first-detection times separately.

**Three replay and research modes, recorded in each run's manifest**
- **Prospective:** live research runs and the forward log. Every external input must have been visible at the cutoff (revision visibility, evidence availability, verification time).
- **Audit replay:** rebuilds a past run from its manifest: the same snapshot revisions, evidence versions, quality decisions and stored artifacts. Model calls are never re-executed; the stored artifacts are reused. Replay reports, but doesn't apply, quality decisions made after the run.
- **Archive research** (Stage 3 on backfilled history): bars count from their completion time under the existing completed-candle rules (ADR-017), even though the archive was retrieved later. The manifest and every export record the archive vintage (the retrieval and visibility dates of the revisions used). Results are labeled archive research and never presented as contemporaneous evidence. Current quality decisions apply.

**Price basis, in every mode:** absolute price gates, such as the $5 minimum price, use raw prices, the prices that actually traded. Comparisons across sessions (opening gaps, prior-session levels, multi-session indicators) put both sides on one split basis, built from the split factors effective at the cutoff according to the corporate-actions table as of that cutoff. A later split therefore can't change an earlier qualification, and a split can't look like a price move. If a needed corporate action can't be established, the comparison is unavailable. Provider-adjusted series stay available only for labeled comparisons.

**As-of rules for slow-changing and derived data:** corporate actions, macro series, company filing facts (SEC facts with accession numbers and filing dates), and derived catalyst records (groupings, classifications, verification records) are versioned with valid-from times, and reads use only versions valid at the cutoff. Metrics computed from them (quarterly, trailing and growth figures) are computed only from inputs valid at the cutoff. A filing fact's availability is its accession's EDGAR acceptance time in historical runs, and its observed retrieval time in prospective runs. If only a filing date is known, the fact is excluded for intraday cutoffs on that date. A verification counts only if both its verification time and its evidence's availability time are at or before the cutoff. Macro series use FRED vintage history (ALFRED real-time periods) where available, and are marked revisable where not. In archive research, a corporate action counts as known no earlier than its ex-date, because Alpaca supplies no declaration date.

**Inputs without timestamps:** in prospective runs, retrieval time is recorded as availability time. In audit replay, an input with no availability time is unavailable.

**Manifest:** each run freezes an input manifest: the mode, the cutoff, snapshot revision IDs, the admitting quality decisions, evidence IDs with availability times, versions of corporate-action, macro, filing-fact and catalyst records, consumed artifact IDs, model IDs, prompt hashes, configuration versions and, for archive research, the archive vintage.

**Tests:** the default CLI research path on an empty store ingests, then pins a snapshot containing what it just ingested, using an adapter fixture that rejects any request ending inside the restricted window; a delayed SIP feed passes the delayed freshness policy and still fails when older than delay plus tolerance; news published after the cutoff is excluded; a classification generated mid-run is consumed by the brief and recorded by artifact ID; audit replay reproduces the brief's inputs from stored artifacts without calling a model; replay before and after a verification differs correctly; a dividend corrected after an integrity decision doesn't change that decision on replay; a revised macro release doesn't leak into an earlier cutoff.

### C4. Verification authority and untrusted content
- "Verified" exists only as a separate verification record, written by deterministic code after it fetches a primary-source document and matches it to a **specific claim**: the issuer's identity (the SEC CIK mapped to the ticker), the event type (for an 8-K, the item number), and a supporting passage or structured field. Press releases count only when attributed to the issuer, on the issuer's own domain or a newswire release naming the issuer as source. Ambiguous matches stay unverified.
- The record keeps the claim, the document reference, the matched passage or field, retrieval time and verification time.
- AI classifications, brief text and sentiment can't create, change or imply verification. Catalyst gates read only verification records, under the C3 as-of rule.
- Text from outside the system (headlines, summaries, filing text, TradingAgents report text) stays marked untrusted through every role handoff, including into role 01's prompt.
- **Tests:** a schema-valid AI output citing a fabricated filing creates no verification; an authentic but unrelated filing from the same company and morning doesn't verify the claim; a release attributed to a third party doesn't verify; an injected headline's claims never reach the brief or a gate as verified.

### C5. AI cost accounting and the monthly cap
- Every AI call is a durable attempt record, created before the request with an attempt ID. Response and usage metadata are captured before any parsing, so refusals, truncations, missing text and invalid JSON are billed and logged like any other response.
- **Bounded requests only.** For budgeted calls, the server-side fallback is disabled (the `refusal_fallback` setting goes to false), so each attempt is exactly one request to one model, and SDK automatic retries are disabled; a retry is a new attempt with its own reservation. A refusal is recorded as unavailable. Fallback returns only if its total multi-iteration billing can be bounded.
- **Reservation:** before each attempt, its worst-case cost is reserved atomically in the operational database: the counted (or conservatively over-estimated) input tokens at the model's input price, plus the request's maximum output tokens at its output price, plus any other token charges the pricing applies.
- **Reconciliation** is by attempt ID, using the billed model and usage the provider reports. If the outcome is unknown (for example, a worker still running after its task timed out), the reservation stays held until the worker returns or a maximum hold period expires, and is then charged at the reserved bound.
- Calls skipped for budget are recorded, including skipped assessments from the predefined sample (2.D).
- **Metrics:** the schema-validity rate is schema-valid outputs divided by completed, non-refusal responses. Refusals, truncations, provider errors, timeouts and budget skips are counted and reported separately.
- **Tests:** concurrent attempts near the cap never exceed it; a large input near the remaining balance is reserved correctly or skipped; refusal, truncated and malformed responses are billed; fallback can't be invoked on a budgeted call; a worker returning after its timeout reconciles correctly; every skip is recorded.

## Work items

### 2.A SIP data foundation (effort: large)
**Deliverables**
- C1, C2 and the C3 run phases in the market store, the providers, the CLI, the workflow and every reader, with the legacy migration.
- SIP ingestion for the union of candidates and benchmarks (13 symbols), five years first (Nov 2021 onward), then a backfill to 2016 that doesn't block Stage 3. Raw and split-adjusted series, with trade count and bar VWAP. The 16:00 bar is stored and labeled as the close-boundary bar, outside the 390-minute regular count. Completed daily volume and VWAP include the eligible closing-auction trades; pre-close signals don't (ADR-047).
- A versioned corporate-actions table (cash dividends, splits and other actions, with ex, record, payable and process dates) from Alpaca's corporate-actions endpoint, read under the C3 as-of rules.
- A coverage report that enumerates expected sessions from the exchange calendar, including sessions with zero rows. It reports per instrument, per session type and per period, against 390 regular minutes (or the early-close length), with the close-boundary bar tracked separately. Each shortfall is classified as a halt, an early close, legitimate inactivity, or a provider gap, with evidence.
- A conventions document covering Alpaca's trade-condition filtering, volume definition, bar VWAP (and whether bar volume is the right weight for combining bar VWAPs), odd lots, opening and closing auctions (including the 16:00 bar), adjustments and the 15-minute delay. Volume-sensitive work (2.G) waits for its review.

**Acceptance**
- **(Amended by ADR-046, 2026-11-27.)** For every symbol, each expected session has at least 99% of its expected regular minutes (390, or the early-close length), or its shortfall is documented and classified with evidence. Zero-row sessions appear in the report. The five-year aggregate per symbol is supplementary evidence. Original wording: "Every symbol has at least 99% of expected regular minutes over the five-year window, or every shortfall is documented per session with its classification."
- Re-fetching unchanged data reproduces identical fingerprints; a simulated correction creates a new revision with the old one retrievable.
- The C1 and C2 tests and the C3 run-phase and freshness tests pass.
- The conventions document is reviewed before 2.G uses volume.

**Coverage clarification (2026-11-27, approved as ADR-046).** The original acceptance wording could pass on one five-year aggregate per symbol, while exit criterion 2.1, ADR-031 and R13.8 measure coverage per instrument and per session. The owner approved the per-session test above. In practice, a full session missing 4 or more minutes (below 386.1 of 390) must carry a classification. The coverage report already classifies every session with any missing minute, but its `meets_99pct` summary column is the aggregate figure, so acceptance evidence must cite the per-session report.

**Tests:** the contract tests above; raw vs split separation; zero-row sessions and early closes in coverage; close-boundary labeling; resumable backfill under rate limits.

**Cost:** $0. Storage is estimated at roughly 0.1 GB per year of history, about 1 GB for 2016 onward.

### 2.B Financial-accuracy checks (medium)
**Deliverables**
- Level 2 checks beside the existing 14 structural (Level 1) checks: cross-source price and volume comparison on complete, like-for-like sessions (same window, a known and matching adjustment, same aggregation); abnormal turnover; trade-count anomalies; split detection from raw vs split-adjusted divergence; dividend handling from the corporate-actions table; unexplained price discontinuities.
- **Two comparison outcomes.** Like-for-like comparisons (both adjustments known and matching) can produce quality verdicts, which feed the severity table. Comparisons involving unknown-adjustment data produce a **diagnostic mismatch** only: it records the discrepancy and the adjustment uncertainty, and passes no verdict on either source.
- A severity-to-outcome table for like-for-like verdicts: warn, quarantine a revision, block a strategy, or halt. Outcomes are versioned quality decisions bound to revision IDs (C2).
- A discrepancy opens an investigation record; it doesn't automatically declare either source wrong.
- If corporate-action data is unavailable for a symbol and period, discontinuities near possible ex-dates are flagged as unexplained, and the affected window is quarantined for backtests until resolved.

**Acceptance**
- The Oct to Nov 2026 Yahoo volume discrepancy for NVDA and AAPL produces a diagnostic mismatch automatically from stored fixtures, with Yahoo's adjustment recorded as unknown and no quality verdict.
- A separate known-adjustment fixture (both sides' adjustments known and matching, with a planted volume discrepancy) produces a quality verdict and drives the severity outcomes, including a quarantine that research runs then refuse.
- A planted split is detected from price divergence. A planted cash dividend (identical raw and split-adjusted prices) is explained through the corporate-actions table rather than flagged as unexplained.

**Tests:** the NVDA diagnostic fixture as a permanent regression; the known-adjustment fixture; split, dividend and missing-corporate-action fixtures; outcome enforcement through the pinned snapshot.

### 2.C News and catalyst records (large)
**Deliverables**
- A durable event store fed by Alpaca news, the Yahoo headline feed and SEC EDGAR 8-K filings. It is the only authority for deduplication and first detection. Items have idempotent source keys (provider plus provider item ID, or a normalized URL hash). A source's polling checkpoint advances in the same transaction that commits its items. Role 03 reads committed records instead of polling, and the legacy `news_state.json` no longer decides first detection.
- Each item keeps source, URL or document ID, headline, summary where licensing allows, event time where known, publication, retrieval and first-detection times. Full article text is stored only where the license permits.
- Event grouping and deduplication of recycled stories, versioned under C3.
- **Two detection modes.** News-first: a newly committed item names a symbol. Market-first: unusual price or volume (gap, abnormal one-minute move, abnormal premarket volume) opens an investigation even with no news, re-checked as sources arrive. Market-first investigations record the market event time and the detection time separately (C3).
- **Three separate judgments in separate fields:** classification (event type, from AI, a C3 artifact), verification (a C4 record, claim-specific, with verification time), and directional interpretation. A verified positive announcement doesn't imply a profitable long trade.
- **Accuracy evaluation separate from format validity:** an independently labeled set of real headlines and events, labeled by a person rather than the model under test, scores catalyst identification, classification, source attribution, materiality and unsupported claims.

**Acceptance**
- The NVDA timeline of 23 Nov 2026 can be rebuilt from stored records: 6:31 a.m. headline, the 8:55 price move, 8:57:54 filing acceptance with a claim-specific verification record (issuer CIK, 8-K Item 5.02, supporting passage), 9:31 headline.
- Simulated prospectively on the delayed SIP feed, market-first detection flags the move from the bar labeled 8:55 (completed 8:56), with a detection time no earlier than that bar's simulated visibility (about 9:11), and records that the filing was already public at detection.
- At least 95% of AI classifications are schema-valid by the C5 definition (criterion 2.3), reported separately from accuracy on the labeled set.
- Injection tests pass on real headlines (criterion 2.4); the C4 tests pass.
- Overlapping polls and an interruption before checkpointing neither lose an item nor change its first-detection time.

**Tests:** timeline regression, including delayed-delivery detection; deduplication; market-first trigger; injection; C4; overlapping polls and interrupted checkpoints; format vs accuracy reporting.

**Cost:** about $1 to $3 a month of AI at current scale (estimate, to be measured).

### 2.D Forward observation log (medium)
**Deliverables**
- Built on C3 in prospective mode. Each run stores its frozen input manifest with point-in-time market observations, every eligible candidate (not only the top-ranked), the AI artifacts it consumed, and their evidence references.
- It starts as soon as 2.A provides pinned SIP snapshots, with market-data inputs only. News, filing and macro inputs join as 2.C and 2.H land; until then they're recorded as "not collected", never filled in afterward.
- **Outcomes** are written to a separate table keyed by observation, with two labeled return types:
    - **From the observed price:** the baseline is the last bar visible in the run's pinned snapshot (on the delayed feed, about 15 minutes before the cutoff). It measures what happened after the price the system actually saw.
    - **Tradable:** the baseline is the open of the first eligible bar that starts at or after the decision time of the specific qualification or recommendation being evaluated, meaning the generation time of the artifact that records it (C3). Eligible bars are regular-session minutes in the sessions the horizon covers; the 16:00 close-boundary bar is never a baseline. The baseline must open before the horizon's endpoint. If no eligible bar can, the tradable outcome is recorded as not applicable. It never includes moves that happened before the decision existed.
- Each horizon defines its endpoint and covered sessions in configuration. For example, the same-session horizon ends at the close of the session's last regular-minute bar (labeled 15:59, or the last minute before an early close). Every outcome records the exact baseline and endpoint revisions it used.
- **Share basis for outcomes:** the decision cutoff governs qualification, not outcome math. An outcome puts its baseline and endpoint on the same share basis using the splits effective between them, pins the corporate-action versions it used, and is unavailable if a required adjustment can't be established. A 2-for-1 split between a $100 baseline and a $50 endpoint is therefore a 0% return, not a 50% loss.
- An endpoint stays **pending** while it's within the expected delivery window (the feed delay plus tolerance). The outcome is completed idempotently once the endpoint revision is visible and admitted by the quality checks. It's declared **missing**, with the reason, only after a configured deadline, and is never computed from an earlier bar.
- A predefined sampling rule, fixed in configuration before collection starts, sends some candidates outside the top ranks to AI assessment within budget (C5), to reduce selection bias.

**Acceptance:** observation records and manifests are append-only and never updated; outcomes can't be completed before their endpoint is visible and admitted; both return types are labeled and pin their revisions; pending outcomes complete on arrival, and missing outcomes are declared only after the deadline; the sampling rule is versioned and deterministic; audit replay of an observation reproduces its inputs (C3).

**Tests:** point-in-time guard; on delayed SIP, the observed-price baseline is the last visible bar; in a run whose processing spans several bars (cutoff 10:00:05, qualification recorded 10:02:20), the tradable baseline is the open of the bar starting 10:03; a decision at 15:59:40 for the same-session horizon, a decision exactly at the endpoint, and a decision after the endpoint all yield a not-applicable tradable outcome; a split between the baseline and a next-session endpoint is normalized out, and a missing split record makes the return unavailable; an endpoint inside the delivery window stays pending, then completes once admitted; an endpoint past the deadline is recorded missing; audit replay; sampling determinism; separation of outcomes from observations; budget skips recorded.

**Cost:** sampled AI assessments add an estimated $0.01 to $0.02 per run.

### 2.E Structured inputs for the brief, and metric definitions (small)
**Deliverables:** role 01 receives each role's key findings in a bounded structured form (key facts, metrics with definitions, contradictions, reasons for unavailability), with untrusted text kept marked (C4), and records the artifact IDs it consumed (C3). Every financial metric carries its definition, period and source: basic vs diluted EPS, GAAP vs adjusted, quarterly vs trailing, original vs restated, period end and filing date. The EPS mismatch found on 24 Nov is resolved.

**Point-in-time fundamentals:** role 02 computes its quarterly, trailing and growth metrics in our own code from SEC filing facts, filtered by each accession's availability time at the cutoff (EDGAR acceptance time historically, observed retrieval time prospectively; C3), rather than relying on precomputed figures. The manifest records the contributing facts by accession number. A metric whose inputs can't be reconstructed as of the cutoff is marked unavailable.

**Acceptance:** the brief explains why each candidate was selected, citing findings by artifact ID; every financial number shows definition, period and source; brief text can't set or imply verification (C4); a regression test covers the EPS case; a restatement filed after the cutoff doesn't change trailing EPS or year-over-year growth computed for that cutoff, including a restatement accepted at 16:05 against a 10:00 cutoff on the same date.

### 2.F Deep research off the critical path (small)
**Deliverables:** TradingAgents runs as a separate job with its own output directory, passed to the launcher per job. The job, run, symbol and trade date are stored together, and the report's identity is verified before it attaches, as a separate record, to its originating run (C3). Retries are idempotent. A research run finishes without waiting. TradingAgents remains advisory (ADR-032).

**Acceptance:** research-run duration is unaffected by deep research; overlapping jobs for the same symbol each attach their own report; a late report links to its originating run without entering that run's decision record; no veto path exists.

**Tests:** overlapping same-symbol jobs; retry idempotency; report identity check.

### 2.G Strategy-specific scanning, version 1 (medium)
**Deliverables**
- Candidate and benchmark sets defined separately in `config/universe.yaml` (candidates: the 10 stocks; benchmarks: SPY, QQQ, SMH). The union is ingested and validated; only candidates can qualify for strategies.
- Separate layers for hard eligibility, attention ranking and per-strategy qualification (gap-and-go; opening-range breakout at 5, 15 and 30 minutes, direct vs retest; VWAP pullback; VWAP reclaim). Relative strength against the benchmarks. Factor priorities are provisional; no composite score is presented as a prediction.
- **Qualification VWAP:** a session VWAP anchored at 9:30, built from the provider's bar VWAPs weighted by bar volume over regular minutes, subject to the conventions review in 2.A. The 16:00 close-boundary bar and the closing auction are excluded: this is a pre-close signal (ADR-047). If any minute between the anchor and the evaluation time is missing, VWAP is marked incomplete and VWAP strategies don't qualify. The existing typical-price VWAP stays available as a labeled approximation (for feeds without bar VWAP and for comparison with charting platforms) and is never used for SIP qualification.
- Missing-data rules: an opening range is invalid if any minute of its window is missing; a relative-volume baseline uses only sessions complete over the compared window and needs the configured minimum number of them; if a time-aligned benchmark bar is missing or stale, relative strength is unavailable and strategies that need it don't qualify.
- **Gap reference bars:** the opening gap needs the bar labeled 9:30 and the prior session's last regular-minute bar (labeled 15:59 on a full day, or the last minute before an early close), both present and admitted. The 16:00 close-boundary bar isn't used as the prior close unless the owner decides otherwise. Both reference prices are put on one split basis (C3). If either reference bar is missing, or a split between them can't be established, the gap is unavailable and gap-and-go doesn't qualify.
- Runs on SIP data after the conventions review in 2.A.

**Acceptance:** rule tests for each strategy; qualification reasons recorded; benchmarks never qualify; the missing-data rules hold; qualification uses the defined VWAP and the defined gap reference bars.

**Tests:** per-strategy rules; a missing 9:30 bar or a missing prior-session last bar makes the gap unavailable and blocks gap-and-go; the prior close after an early-close session uses the last minute before the early close; in archive research, the $5 price gate evaluated on both sides of a split, with an archive retrieved after the split, uses raw prices and gives the historically correct result; in a prospective scan across a 1-for-10 reverse split with no underlying price move (raw prior close $2, raw open $20), the gap is about 0%, not 900%; a gap at 9:30 invalidates the opening range; incomplete sessions are excluded from relative-volume baselines; a missing benchmark makes relative strength unavailable; a fixture where provider-VWAP and typical-price VWAP give opposite VWAP-reclaim results qualifies by the provider VWAP only.

### 2.H Macro, calendars and light sentiment (medium)
**Deliverables:** FRED series with vintage history where available, and FRED release dates as the economic calendar; earnings dates from a free source chosen during the stage; sentiment used only as an attention signal, never as verification (C4). Every input carries an availability time and follows the C3 as-of rules.

**Acceptance:** adapters tested with recorded responses; role 05 produces findings; sentiment never creates a verification record; a revised macro release doesn't leak into an earlier cutoff.

### 2.I IEX vs SIP comparison (small)
**Deliverables:** a repeatable comparison over a historical overlap. It reports data availability over all expected overlapping symbol-sessions, with exclusions counted by feed and reason; metric disagreements (relative volume, the qualification VWAP defined in 2.G, opening ranges) on complete matched windows; scanner qualification disagreements; and a separate count of SIP qualifications that IEX can't evaluate. It informs the Stage 5 real-time feed decision.

### 2.J Documentation (small)
**Deliverables:** the conventions document from 2.A; the maintained backlog; a handoff package template and the Stage 2 handoff; a trimmed status vocabulary (adds tested on simulated data vs tested on real data, validated under stated criteria, suspended and retired); a machine-readable research export format that carries the research mode and archive vintage (C3).

## Sequence
1. 2.A with C1, C2 and the C3 run phases, then 2.B.
2. 2.D begins as soon as 2.A provides pinned SIP snapshots, with the rest of C3, starting with market-data inputs.
3. 2.C with C4 and C5.
4. 2.E and 2.F.
5. 2.G and 2.H.
6. 2.I and 2.J, then the Stage 2 acceptance review.

## Stage 2 exit criteria (revising PLAN.md 2.1 to 2.4)
- **2.1** Five years of SIP 1-minute history for all 13 symbols. Coverage, against expected sessions from the calendar (including zero-row sessions) and 390 regular minutes per full session, is at least 99% per instrument and session, or every gap is documented and classified; the five-year aggregate is supplementary (ADR-046). Conventions documented, including the closing-auction calculation (ADR-047).
- **2.2** Data-source registry entries verified for price, coverage, latency (including the 15-minute SIP delay) and licensing, news and corporate-action sources included.
- **2.3** At least 95% schema-valid AI outputs by the C5 definition, reported separately from accuracy on an independently labeled set; every billable attempt, including refusals and malformed responses, is in the cost log; the monthly cap holds under concurrency, large inputs and timeouts.
- **2.4** News items carry event, publication, first-detection and retrieval times, plus novelty and materiality labels; verified catalysts carry a claim-specific verification record and time; injection tests pass on real headlines.
- **2.5** The forward observation log runs in prospective mode with frozen input manifests; outcomes are stored separately, labeled by return type, with pinned baseline and endpoint revisions, pending outcomes completed on arrival and missing outcomes declared only after the deadline.
- **2.6** The financial-accuracy checks flag the NVDA case automatically as a diagnostic mismatch, and the like-for-like fixture drives quality verdicts.
- **2.7** The C1 to C5 contract tests pass.
- **2.8** The full test suite passes; the status register and handoff package are updated.

## Open questions for the owner
1. Is the deferred long-term sleeve's 30% still reserved, or is the full account available for intraday trading? It changes the equity base for the 1% per-trade limit from 70% to 100% of the configured account size.
2. The 15% live-readiness drawdown bar is now looser than the 10% kill switch. Align it?
3. Who labels the evaluation set for 2.C, and how large should it be? It has to be labeled independently of the model under test.
4. ~~Should session volume and VWAP include the 16:00 close-boundary bar?~~ **Decided 2026-11-27 (ADR-047):** stored separately; eligible closing-auction trades count in completed daily volume and VWAP, never in pre-close signals.
5. ~~Confirm the per-session reading of the 2.A coverage acceptance.~~ **Decided 2026-11-27 (ADR-046):** per instrument and per session; the aggregate is supplementary.

## Risks
- Backfill volume and rate limits: jobs must be resumable.
- Alpaca's conventions may differ from charting platforms, so values may not match the owner's charts exactly.
- The contracts touch every market-data reader and the AI cost path, so 2.A and C5 are the largest pieces; the existing 98 tests guard against regressions.
- The 15-minute SIP delay means Stage 2 research is not real-time, and market-first detection on that feed is at least 15 minutes late. The real-time feed is a Stage 5 decision.
- Disabling the server-side fallback means a refusal leaves a role unavailable for that run rather than retried on another model.
- Scope creep: anything outside 2.A to 2.J and C1 to C5 goes to the backlog.

## Sources and context for reviewers
- Decisions: [DECISIONS.md](DECISIONS.md) ADR-029 to ADR-038. Requirements: [requirements.md](requirements.md) R8.3 to R8.5, R13.5 to R13.12, R14.3 to R14.5, R16.4 to R16.8, R20.4. Roadmap: [../PLAN.md](../PLAN.md). Status: [STATUS.md](STATUS.md). Risk: [risk-policy.md](risk-policy.md) and [../config/risk.yaml](../config/risk.yaml). Deferred work: [backlog.md](backlog.md). Review history: [stage-2-review-log.md](stage-2-review-log.md).
- Existing code this plan changes: `trading_system/data/providers/`, `trading_system/storage/market_store.py`, `trading_system/data/integrity.py`, `trading_system/indicators/core.py`, `trading_system/quant/scanner.py`, `trading_system/orchestration/` (workflows and the orchestrator's timeout handling), `trading_system/agents/` (modules, `base.py`, `llm.py`, adapters), `trading_system/costs.py`, `trading_system/storage/ops_db.py`, `trading_system/cli.py`, `dashboard/`, `config/universe.yaml`, `config/data_sources.yaml`, `config/settings.yaml`.
- Verification for every item: `.venv/bin/python -m pytest -q` (98 tests pass today), each item's own regression and contract tests, and a live research run on SIP data at the end of 2.A and again at the end of Stage 2.
