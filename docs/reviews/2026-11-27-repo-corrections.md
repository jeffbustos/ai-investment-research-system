# Review: repository corrections before resuming Stage 2A (PR #2)

| | |
|---|---|
| Pull request | [PR #2](https://github.com/jeffbustos/ai-investment-research-system/pull/2), branch `docs/repo-corrections` |
| Builder | Claude (Claude Code) |
| Reviewer | ChatGPT, independent of the builder (ADR-044) |
| Reviewed commit | `6242963` |
| Scope | All eight changed files: `.github/workflows/tests.yml`, `PLAN.md`, `docs/DECISIONS.md`, `docs/STATUS.md`, `docs/ai-access.md`, `docs/handoff.md`, `docs/stage-2-plan.md`, `docs/test-runs.md` |
| CI | GitHub Actions `offline-tests` passed on `6242963` ([run 46099849871](https://github.com/jeffbustos/ai-investment-research-system/actions/runs/46099849871)), the first run on `actions/checkout@v7` and `actions/setup-python@v7`. No Node.js 20 deprecation annotation |
| Source | The owner relayed the review on 2026-11-27. No review comments were posted on the pull request itself |

## Findings

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| R2-1 | Minor | `docs/ai-access.md` doesn't distinguish Claude's GitHub connector, which is connected, from verified access. Only anonymous repository access has been verified for Claude; authenticated access through the connector has not | Accepted and fixed in the follow-up commit on `docs/repo-corrections`: a separate "Claude (claude.ai, GitHub connector)" row marked connected, not verified |

No other findings.

## Owner decisions made alongside the review (2026-11-27)

- ADR-044 (AI roles) and ADR-045 (document precedence) approved.
- ADR-046: coverage of at least 99% per instrument and per expected session, or the shortfall documented and classified; the five-year aggregate is supplementary.
- ADR-047: closing auction stored separately, included in completed daily volume and VWAP, excluded from pre-close signals. Calculation in [alpaca-conventions.md](../alpaca-conventions.md) §9.

## Re-review

The fix for R2-1 and the documentation that records ADR-046 and ADR-047 were added after the review and have not been re-reviewed. ADR-047's calculation conventions (§9) are new methodology documentation and should be checked by the reviewer before the code implements them.
