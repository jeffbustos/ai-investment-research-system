# Handoff and Review Process

Work on this project moves between the owner, Claude (Claude Code) and ChatGPT (Codex). None of them can see the others' conversations. This repository is the only shared memory, so every session must leave it in a state the next one can pick up cold.

## Roles

| Role | Who | Responsibility |
|---|---|---|
| Owner | Jefferson Bustos | Sets direction, approves decisions, plans and merges, accepts stages |
| Builder | Usually Claude Code | Implements approved work on a feature branch |
| Reviewer | Usually Codex, or whichever tool didn't build | Reviews independently against the plan and acceptance criteria |

The builder and reviewer roles can swap. The rule is that the reviewer is never the tool or session that wrote the change.

## Starting a session

1. Pull the latest `main`.
2. Read the "Next" section of [STATUS.md](STATUS.md) and the most recent entries in [DECISIONS.md](DECISIONS.md).
3. Check open pull requests and their review comments.
4. Confirm the task is in the approved plan. If it isn't, propose it to the owner first.

## Ending a session (the handoff)

Before stopping, the working tool makes sure:

1. **The work is committed** on a feature branch and pushed, with a pull request opened or updated.
2. **The pull request description** says what changed, why, how it was tested, what's still open, and the next step. It follows the template.
3. **[STATUS.md](STATUS.md) is updated** with evidence for any status change: a test name, run ID, commit or log reference.
4. **Decisions are recorded** in [DECISIONS.md](DECISIONS.md) as new ADRs, with who decided. Approved ADRs aren't edited. A change is a new ADR that amends the old one.
5. **Test runs are logged** in [test-runs.md](test-runs.md): date, commit, environment, command, result.

A new session should be able to continue from the repository alone.

## Branches and pull requests

- Substantial changes use a feature branch named `type/short-description` (for example `feature/2b-accuracy-checks`, `fix/coverage-report`, `docs/status-update`) and a pull request into `main`.
- The offline test suite must pass in GitHub Actions before merging.
- Only the owner merges into `main`.
- **Exception:** minor documentation fixes (typos, links, wording that doesn't change meaning) may go straight to `main`.

## When independent review is required

A pull request needs an independent review before merging if it changes any of:

- Architecture or contracts between components
- Data handling: ingestion, revisions, cutoffs, quality checks
- Statistical methods, backtesting or validation
- Risk limits, risk enforcement or account rules
- Anything on the path toward order execution
- AI role permissions, prompts that affect decisions, or cost controls

Other code changes get a review when the owner asks for one.

## Recording reviews

- Findings and their resolutions go in the pull request conversation **and** in a review log in `docs/reviews/` (one file per review, named `YYYY-MM-DD-topic.md`). The Stage 2 plan review is recorded in [stage-2-review-log.md](stage-2-review-log.md).
- Each finding gets an ID, a severity, the finding itself, and a disposition: accepted and fixed (with the commit), rejected with a reason, or deferred to the backlog.
- If a fix isn't re-reviewed, the log says so and records the owner's decision to proceed.

## Reproducible research

Any research result recorded in the repository must say what produced it:

- Commit SHA and config versions
- Data feed, revision or snapshot IDs, and the decision cutoff
- Run ID, AI model IDs and prompt versions
- Random seeds, where used

A result that can't be traced to these isn't evidence. The underlying data stays local under [confidentiality.md](confidentiality.md). The repository records the references, not the data.

## Tool access

What each tool can actually reach is tracked in [ai-access.md](ai-access.md). It separates verified access from assumed compatibility.
