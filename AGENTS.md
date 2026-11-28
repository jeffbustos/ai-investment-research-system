# Agent Briefing

This file briefs any AI coding agent (Codex, Claude Code or another tool) working in this repository. It points to the authoritative documents and doesn't repeat them. When this file and a linked document disagree, the linked document wins. Tell the owner about the conflict.

## The project in two sentences

A multi-agent research system for liquid US equities, organized as 23 specialist roles under hard-coded rules. It is in early development (Stage 2 of 8), it does not trade, and no strategy has been validated.

## Read first, in this order

1. [docs/STATUS.md](docs/STATUS.md): what works today, with evidence, and what comes next
2. [PLAN.md](PLAN.md): stages and acceptance criteria
3. [docs/DECISIONS.md](docs/DECISIONS.md): approved decisions and who made them
4. [docs/handoff.md](docs/handoff.md): how work starts, ends and gets reviewed
5. [docs/confidentiality.md](docs/confidentiality.md): what must never be committed

Then as the task needs: [docs/architecture.md](docs/architecture.md), [docs/agents.md](docs/agents.md), [docs/requirements.md](docs/requirements.md), [docs/risk-policy.md](docs/risk-policy.md), [docs/validation.md](docs/validation.md), [docs/stage-2-plan.md](docs/stage-2-plan.md), [docs/backlog.md](docs/backlog.md), [docs/alpaca-conventions.md](docs/alpaca-conventions.md).

## Hard rules

- **Never enable live trading or add an order path.** Live mode is rejected in code (ADR-004). Paper trading waits for the Stage 4 risk engine.
- **Never commit secrets, market data, account records or AI run outputs.** Keys live in `.env`. Data lives in `data/`. Both are git-ignored.
- **Don't change an approved decision, risk limit or acceptance criterion on your own.** Propose it, and the owner decides. Record the outcome as a new ADR.
- **Stay inside the approved stage plan.** Work outside it goes to `docs/backlog.md` as a proposal.
- **Don't rewrite Git history or force-push.** That needs separate owner approval.
- **Don't claim more than the evidence shows.** Use the status vocabulary in `docs/STATUS.md`. Tested isn't validated, and configured isn't tested.

## Setup and tests

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-lock.txt
.venv/bin/python -m pytest
```

The suite is offline and needs no API keys. It must pass before any pull request is merged. GitHub Actions runs it on every pull request.

## Every change

Follow the checklist in [docs/handoff.md](docs/handoff.md). In short, use a feature branch and a pull request, get an independent review for material changes, update STATUS with evidence, record decisions as ADRs, log test runs in `docs/test-runs.md`, and keep research reproducible.
