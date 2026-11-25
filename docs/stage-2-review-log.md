# Stage 2 plan review log

Append-only record of the independent plan review (ADR-037).

## Setup (2026-11-24)
- **Roles:** host and planner Claude (Claude Code); plan reviewer Codex (CLI 0.171.0-alpha.13); builder Claude; final code inspector a fresh Codex session.
- **Plan:** `docs/stage-2-plan.md`. **Mode:** review of an existing plan. **Round limit:** 5.
- **Models:** no explicit reviewer model or effort requested; the Codex CLI default applies and is reported from the run record.
- **Authorization:** the owner asked for an independent plan review before Stage 2. Implementation is not authorized until the owner approves the reviewed plan.
- **Diagnostics:** kept outside the repository, in the session scratchpad.

## Round 1 (2026-11-24)
- **Run:** Codex CLI 0.171.0-alpha.13, effective model `gpt-6.2-sol` (from the run record), read-only sandbox, 67 seconds. Plan SHA-256 `37b5b16ee773fb9588ec880cd9e5fb08ec38f906b77cbb0900363fb2a1aa3d30`.
- **Verdict:** REVISE. Summary: the plan needed explicit contracts for the SIP cutover, point-in-time replay, quarantine enforcement and catalyst verification.
- **Reviewer coverage:** traced CLI ingestion and research entry points, Parquet writes, integrity and technical reads, scanner inputs, dashboard reads, news polling state, prompt rendering and merging, brief aggregation, cost checks, TradingAgents report discovery. Limitations: static review only; provider facts treated as claims.

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| S2-01 | High | Store partitions aren't keyed by feed; a Yahoo diagnostic ingest can overwrite SIP minutes; reads have no feed selector; CLI defaults to Yahoo | Accepted. New contract C1 (feed and adjustment isolation, no silent fallback, SIP default, legacy migration, isolation test); 2.A delivers it |
| S2-02 | High | Roles 02 to 05 get no cutoff; role 03 fetches news at run time; role 21 reads full history; observations can record later evidence | Accepted. New contract C3 (single decision cutoff for all roles, availability filtering before validation, frozen input manifest, replay test); 2.D built on C3 and records not-yet-collected inputs as such |
| S2-03 | High | Roles 21 and 09 read independently; writer uses a shared temp filename and read-merge-replace; quarantine not bound to a revision | Accepted, verified in code (`market_store.py` writes `path.with_suffix(".parquet.tmp")`). New contract C2 (immutable revisions, atomic pointer switch under a per-partition lock, pinned run snapshots, quarantine bound to revision IDs, concurrency tests) |
| S2-04 | High | Verification could be claimed by AI text; untrusted designation not preserved across handoffs; verification time missing | Accepted. New contract C4 (verification only as a deterministic record from a fetched primary source with verification time; AI, brief and sentiment can't set it; untrusted marking preserved; fabricated-citation tests) |
| S2-05 | Medium | Shared `news_state.json` and polling own first detection; interruption can lose items | Accepted. 2.C: the event store owns dedup and first detection, idempotent source keys, checkpoint advanced in the same transaction; role 03 reads committed records |
| S2-06 | Medium | Zero-row sessions invisible to coverage; gaps distort opening ranges and RVOL; 391 vs 390 inconsistency | Accepted. 2.A coverage enumerates calendar sessions including zero-row ones, 390-minute denominator with the 16:00 bar tracked separately; 2.G missing-data rules; 2.I compares complete sessions only; facts section corrected |
| S2-07 | Medium | Raw vs split divergence can't detect cash dividends | Accepted. Verified that Alpaca's corporate-actions endpoint returns cash dividends on the free account and that bars support dividend and all adjustments. 2.A loads a corporate-actions table; 2.B explains dividends through it, with a defined unavailable-source outcome and a dividend fixture |
| S2-08 | Medium | Async TradingAgents jobs can attach each other's reports | Accepted, verified in code (adapter picks the newest new folder for a symbol). 2.F: per-job output directory, persisted job identity, identity check before attaching, idempotent retries, overlapping-job test |
| S2-09 | Medium | Budget check then record allows concurrent overspend; 95% denominator undefined | Accepted, verified in code (`can_spend_ai` before the call, `record` after). New contract C5 (atomic reservation and reconciliation, recorded skips, defined denominator with failures reported separately) |
| S2-10 | Medium | SMH missing from config; benchmark routing unspecified; ETFs could qualify | Accepted, verified (`universe.yaml` lists SPY and QQQ only). 2.G: separate candidate and benchmark sets, union ingested, only candidates qualify, missing or stale benchmark makes relative strength unavailable |

- **Other changes:** requirements gained R8.5, R13.11, R13.12, R14.5 and R20.4 to match the contracts; exit criteria gained 2.7 (contract tests).

## Round 2 (2026-11-24)
- **Run:** resumed the round 1 session; effective model `gpt-6.2-sol`, 57 seconds. Plan SHA-256 `678d8f8bdd7fc81f891027290c2ef966a75e13f1683c4f784131babbf8370c5c` (revision 2).
- **Verdict:** REVISE. Summary: revision 2 addressed the first review's core concerns; material defects remained in run startup, historical availability, legacy migration and billable AI failures.
- **Host checks before revising:** the free account refuses SIP data from the last 15 minutes (HTTP 403, "subscription does not permit querying recent SIP data"); the legacy store holds only Yahoo rows (177,282, preliminary); `llm.py` raises on refusal, truncation, missing text and invalid JSON before reading usage, with SDK retries (2) and a server-side fallback for non-Haiku models.

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| S2-R2-01 | High | Snapshot pinned at run start but ingestion happens after it; a clean install has no eligible snapshot; the 180 s staleness check conflicts with a delayed free SIP feed | Accepted. C3 now defines run phases (preparation, cutoff, snapshot, decisions) and a per-feed freshness policy (SIP: 15-minute delay plus tolerance; 180 s only for real-time feeds); tests for the default CLI path on an empty store and for a delayed feed. Delay verified live |
| S2-R2-02 | High | No rule to select the revision visible at a historical cutoff; literal C3 would exclude the whole backfill from historical research | Accepted. C2 records each revision's visibility time and selects the latest revision visible at the cutoff. C3 splits prospective/exact replay from archive research, with the archive vintage recorded in manifests and exports |
| S2-R2-03 | High | Migrating mixed legacy partitions under feed=yahoo mislabels rows; Yahoo adjustment unknown | Accepted. Inventory confirmed only Yahoo rows exist today. C1 migration now inventories by source and adjustment, keeps originals and checksums as audit artifacts, assigns new fingerprints under adjustment=unknown, excludes unknown-adjustment rows from like-for-like comparisons, records unrecoverable overlaps, and rebuilds SIP from the provider |
| S2-R2-04 | High | Corporate actions, macro vintages and derived catalyst records lack as-of reads; ex-dates don't establish knowledge time | Accepted. C3 as-of rules: versioned records with valid-from times; verification counts only if verification and evidence times precede the cutoff; FRED vintages where available; in archive research corporate actions count from ex-date at the earliest (no declaration date from Alpaca); tests for verification timing, corrected dividends and revised macro releases |
| S2-R2-05 | High | Billable refusals, truncations and malformed responses vanish from the cost log; retries and fallback break the reservation bound; timed-out workers | Accepted, verified in code. C5 rewritten: durable attempt records created before each call, usage captured before parsing, worst-case reservation including the fallback model, SDK auto-retries disabled for budgeted calls, reservations held until the billing outcome is known; tests for each failure path and late workers |
| S2-R2-06 | Medium | Document-level matching can verify the wrong claim | Accepted. C4 binds verification to a specific claim, issuer CIK, event type (8-K item) and supporting passage; press releases must be issuer-attributed; ambiguous matches stay unverified; tests for an unrelated same-morning filing and a third-party release. NVDA acceptance now names Item 5.02 and the passage |
| S2-R2-07 | Medium | IEX comparison on complete sessions only can hide IEX's unavailability | Accepted. 2.I reports availability over all expected symbol-sessions with exclusion reasons, disagreements on complete matched windows, and a separate count of SIP qualifications IEX can't evaluate |

- **Other changes:** requirement R14.5 extended with the two research modes and as-of reads; the data-source registry now records the verified 15-minute SIP delay.

## Round 3 (2026-11-24)
- **Run:** resumed session; effective model `gpt-6.2-sol`, 39 seconds. Plan SHA-256 `a87221658d77c36b8414d2bc844955b03ca52caaac3c6e48c0cfd78a1a97957a` (revision 3).
- **Verdict:** REVISE. Summary: revision 3 resolved startup ordering, legacy isolation, claim-level verification and IEX availability reporting; remaining defects in point-in-time replay, delayed-feed outcomes, the accuracy regression and the spending cap.

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| S2-R3-01 | High | Same-run classifications are generated after the cutoff but consumed by the brief; model IDs and prompt hashes can't reproduce them | Accepted. C3 separates the evidence cutoff from generation time: same-run outputs are immutable artifacts with generation times, downstream steps record consumed artifact IDs, audit replay reuses stored artifacts without calling models, late TradingAgents reports attach outside the decision record |
| S2-R3-02 | High | On the delayed feed the 8:55 bar can't trigger detection at 8:55; outcome writers may lack the endpoint bar | Accepted. C3 stores event time separately from detection time; 2.C's NVDA acceptance now simulates delayed delivery (detection about 9:10, after the filing); 2.D defines baselines (cutoff bar, never the event bar) and endpoints, waits for a visible, admitted endpoint revision, and records missing outcomes |
| S2-R3-03 | High | Quarantine enforcement conflicts with exact replay of a run that used a later-quarantined revision | Accepted. C2 versions quality decisions; manifests record admitting decisions; new runs enforce current quarantine; audit replay reproduces original inputs and reports later quarantines; test added |
| S2-R3-04 | Medium | The NVDA regression relies on unknown-adjustment Yahoo rows, which C1 excludes from like-for-like comparisons | Accepted. 2.B adds a diagnostic-mismatch outcome for unknown-adjustment comparisons (no quality verdict) and a separate known-adjustment fixture that drives verdicts and enforcement; exit criterion 2.6 updated |
| S2-R3-05 | High | Output-only reservation ignores input tokens and fallback iterations | Accepted. C5 disables the server-side fallback and SDK auto-retries for budgeted calls (one request, one model per attempt); the reservation covers counted or over-estimated input plus maximum output; reconciliation uses billed model and usage; test for a large input near the balance. R20.4 updated |
| S2-R3-06 | Medium | Scanner and comparison could use the typical-price VWAP approximation | Accepted. 2.G defines the qualification VWAP (9:30 anchor, provider bar VWAPs weighted by volume, 16:00 bar excluded pending the owner, incomplete if any minute missing); the typical-price VWAP stays a labeled approximation; opposite-result fixture added; 2.I uses the defined VWAP |

## Round 4 (2026-11-24)
- **Run:** resumed session; effective model `gpt-6.2-sol`, 39 seconds. Plan SHA-256 `ec93d53d35ee21ec92f7180730e22f1ed008434de48d5dbaa398f6a9c8fd0b63` (revision 4).
- **Verdict:** REVISE. Summary: revision 4 resolved the round 3 findings (quarantine replay, diagnostic comparisons, AI reservation bounds, qualification VWAP); remaining issues in the delayed SIP request path, forward outcome rules and two point-in-time input paths.

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| S2-R4-01 | High | Default ingestion requests end "now", which the free account rejects | Accepted. C3 defines an entitlement-safe SIP request end (request time minus the delay minus a margin), separate from the cutoff, used by CLI ingestion and preparation; the empty-store test uses an adapter fixture that rejects restricted-window requests |
| S2-R4-02 | High | Outcome baselines could use bars not visible at the observation; pending endpoints were declared missing too early | Accepted. 2.D defines two labeled returns (from the observed snapshot price; tradable from the first bar at or after the cutoff), pins baseline and endpoint revisions, keeps endpoints pending within the delivery window, completes them idempotently, and declares missing only after a deadline; tests and exit criterion 2.5 updated |
| S2-R4-03 | High | Role 02's metrics come from current facts and could include restatements filed after the cutoff | Accepted. C3 adds company filing facts to the as-of rules; 2.E computes quarterly, trailing and growth metrics in our code from facts filtered by filing date, records contributing accession numbers, marks unreconstructable metrics unavailable; restatement regression added. R14.5 updated |
| S2-R4-04 | Medium | Gap-and-go could compute a gap from a missing 9:30 bar or a gappy prior close | Accepted. 2.G requires the 9:30 bar and the prior session's last regular-minute bar (last minute before an early close), both admitted; the 16:00 bar isn't the prior close unless the owner decides; tests for missing reference bars and early closes |
| S2-R4-05 | Medium | The NVDA fixture mixed a bar's label with its completion time | Accepted. C3 keeps three times per bar (label, completion, visibility); 2.C's acceptance uses label 8:55, completion 8:56, detection no earlier than simulated visibility (about 9:11) |

## Round 5, final under the cap (2026-11-24)
- **Run:** resumed session; effective model `gpt-6.2-sol`, 26 seconds. Plan SHA-256 `7beb828ce8cfb2875626c9ba92dae89a4b20763bd521e3538cf041b435f24f89` (revision 5).
- **Verdict:** REVISE. Summary: revision 5 fixed the SIP request window, delayed endpoint handling, gap reference bars and the bar timestamp convention; two earlier fixes were incomplete, and the archive contract let later splits affect historical qualification.

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| S2-R5-01 | High | The tradable baseline started at the evidence cutoff, before the decision existed | Accepted in revision 6. The baseline is the open of the first bar starting at or after the decision time (the generation time of the artifact recording the qualification or recommendation); a decision after the endpoint gives a not-applicable outcome; tests for multi-bar processing and late decisions |
| S2-R5-02 | High | Date-only filing filters can admit a same-day afternoon restatement into a morning cutoff | Accepted in revision 6. Filing-fact availability is the accession's EDGAR acceptance time historically and observed retrieval time prospectively; date-only facts are excluded for same-day intraday cutoffs; same-day regression (16:05 restatement, 10:00 cutoff) |
| S2-R5-03 | Medium | Backfilled split-adjusted prices can move historical symbols across the $5 price gate before a split was effective | Accepted in revision 6. Archive research uses raw prices for absolute gates and only split factors effective at the simulated cutoff for continuous series; provider-adjusted series only for labeled comparisons; split-crossing test |

- **Outcome of the review:** the five-round cap is reached without an APPROVED verdict. Revision 6 addresses every finding raised, but it hasn't been independently re-reviewed, so it isn't approved. The owner decides whether to allow one more round or to proceed with a recorded override.

## Owner authorization (2026-11-24)
The owner authorized one round beyond the five-round cap ("Yes, run round 6") to seek formal approval of revision 6.

## Round 6, authorized by the owner (2026-11-24)
- **Run:** resumed session; effective model `gpt-6.2-sol`, 23 seconds. Plan SHA-256 `325bdb88e1e2f30b9046253bfff7a5e7ee17cd9ae30a73539731d6a362b395f5` (revision 6).
- **Verdict:** REVISE, with no high-severity findings. Summary: revision 6 resolved the same-day filing cutoff and the archive price basis; two edge cases remained.

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| S2-R6-01 | Medium | A decision in the final regular minute can have its first eligible baseline at or after the endpoint | Accepted in revision 7. Tradable baselines must be eligible regular-session bars opening before the endpoint (never the 16:00 bar), horizons define covered sessions and endpoints, otherwise not applicable; tests for 15:59:40, exactly-at-endpoint and after-endpoint decisions |
| S2-R6-02 | Medium | Prospective gap scans could treat a split as a price move | Accepted in revision 7. The C3 price basis now applies in every mode: raw prices for absolute gates; cross-session comparisons on one split basis effective at the cutoff; unavailable when a needed action can't be established. 2.G gap references share that basis; reverse-split test (raw $2 prior close, $20 open, gap about 0%) |

## Owner authorization (2026-11-24)
The owner authorized one final confirmation round ("Yes, final round"), after which the review stops regardless of the verdict. Any minor finding from it is fixed and recorded rather than re-reviewed.

## Round 7, final confirmation (2026-11-24)
- **Run:** resumed session; effective model `gpt-6.2-sol`, 17 seconds. Plan SHA-256 `0a276b66c12808402a5ad004e058ca4dc8a0a481c31fae516d6e4aa062a62819` (revision 7).
- **Verdict:** REVISE. Summary: revision 7 resolved both round 6 findings; one material edge case remained in multi-session outcomes.

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| S2-R7-01 | Medium | Outcome math used the decision cutoff's split basis, so a split during the horizon could look like a loss | Accepted and fixed in revision 8 without re-review, as the owner agreed. 2.D normalizes baseline and endpoint to one share basis using splits effective between them, pins the corporate-action versions, and marks the return unavailable if an adjustment can't be established; regression added for a split between baseline and a next-session endpoint |

## Review outcome
- **Rounds:** 7 (5 under the cap plus 2 authorized by the owner). **Findings:** 34 raised (10, 7, 6, 5, 3, 2, 1), all accepted. High-severity findings stopped after round 5.
- **Status:** no formal APPROVED verdict. Revision 8 contains every fix; its last change (S2-R7-01) was not independently re-reviewed. This is recorded as the owner's override, not as approval.
- **Next safeguard:** after implementation, a fresh Codex session inspects the code independently (claudex-loop build phase).
