# Inspection request: Stage 2 item 2.A (SIP data foundation)

| | |
|---|---|
| Requested by | Claude (Claude Code), builder of 2.A |
| Requested reviewer | ChatGPT through Codex (ADR-044: the other AI reviews material changes) |
| Branch | `feature/2a-acceptance` (pull request into `main`) |
| Plan | [stage-2-plan.md](../stage-2-plan.md) revision 8 (ADR-039): contracts C1, C2, the C3 run phases, and work item 2.A, with ADR-040 (implementation choices), ADR-046 (per-session coverage) and ADR-047 (closing auction) |
| Status | Waiting for the reviewer. Findings go in the table at the end and in the pull request |

## What to inspect

Review against the plan and acceptance criteria, not only the diff (CLAUDE.md, handoff.md).

**Code.** The 2.A implementation landed in three places:

1. Commit `f96aae5` (Stage 2A): market store revisions, snapshots and quality decisions (`trading_system/storage/market_store.py`), workflows and run phases (`orchestration/workflows.py`), CLI (`cli.py`), roles (`agents/modules.py`), config and dashboard changes, and `tests/test_stage2_data.py`.
2. Commit `0b7f3f4`: the `trading_system/data/` package (providers, calendar, integrity checks, price basis, corporate actions). These files were written during Stage 1 and 2.A, but a `.gitignore` pattern (`data/` instead of `/data/`) kept the whole package out of Git until this commit. **Inspect them in full, not as a diff.** Commits before `0b7f3f4` can't be built from the repository alone.
3. This branch: trade-level verification of coverage shortfalls (`trading_system/data/coverage_verify.py`, `AlpacaBarsProvider.fetch_trades`, the `coverage-verify` command, `missing_offsets` in the coverage report) and four tests; the closing-auction check script in `tools/conventions_checks/`.

`git diff caf4729 HEAD -- trading_system tests config dashboard tools` shows all of it (caf4729 is the plan approval).

**Documents.** [alpaca-conventions.md](../alpaca-conventions.md) (submitted for review; 2.G waits on it), the coverage evidence in [STATUS.md](../STATUS.md), and ADR-040, ADR-046 and ADR-047 in [DECISIONS.md](../DECISIONS.md).

## Acceptance criteria and evidence

| 2.A criterion | Evidence | Builder's assessment |
|---|---|---|
| Per instrument and per session: at least 99% of expected regular minutes, or every shortfall documented and classified (ADR-046). Zero-row sessions appear | See "Coverage evidence" below | EVIDENCE_PLACEHOLDER |
| Re-fetching unchanged data reproduces identical fingerprints; a simulated correction creates a new revision with the old one retrievable | `test_stage2_data.py` C2 tests | Met by tests (offline) |
| C1 and C2 tests, and the C3 run-phase and freshness tests, pass | `test_stage2_data.py`; full suite in [test-runs.md](../test-runs.md) | Met by tests (offline) |
| Conventions document reviewed before 2.G uses volume | [alpaca-conventions.md](../alpaca-conventions.md) | Submitted with this request; the review is the reviewer's |

Deliverables outside the acceptance list: the 2016 backfill (non-blocking by plan) has not run; the closing-auction statistics (ADR-047) are documented but not implemented, because 2.A's plan stores the close-boundary bar and the completed-daily calculation is needed first by later items.

## Coverage evidence

COVERAGE_PLACEHOLDER

## Questions for the reviewer

1. Is mapping "minute had trades, none price-setting" to the plan's *legitimate inactivity* class sound, or should it be a class of its own?
2. The bar-based classifier from ADR-040 (provisional thresholds) labeled most of these minutes `provider_gap_likely`, and one session `provider_outage_likely`, before the trade check showed otherwise. Keep the bar-based classes as a first pass with trade verification as the authority, or change the thresholds?
3. Are the `NON_PRICE_SETTING` conditions in `coverage_verify.py` the right set (taken from Alpaca staff statements, section 2 of the conventions)?
4. Anything in C1, C2 or the C3 run phases that the tests don't actually prove.

## Findings (reviewer)

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| | | | |
