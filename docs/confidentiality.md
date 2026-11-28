# Public and Confidential Material

This repository is public. Anything committed here is visible to anyone, permanently, including in Git history. This policy decides what belongs here.

## Public (belongs in this repository)

- Source code, tests, configuration templates and role definitions
- Architecture, plans, requirements, the decision log, the status register and review logs
- Research methods, validation procedures and data conventions
- Aggregate, non-reproducible summaries of findings (for example "Yahoo volume was overstated 4 to 14 times against SIP")

## Confidential (never committed)

| Material | Where it stays |
|---|---|
| API keys, tokens, passwords | `.env` on the owner's machine (git-ignored) |
| Market data from Alpaca, Yahoo or any licensed source | `data/` (git-ignored). Provider terms limit redistribution |
| Broker account IDs, statements, balances, personal trading records | Outside the repository |
| Paper and live trade logs, P&L, fills | `data/` until the owner decides, before Stage 5, whether any summary is published |
| AI research reports and run logs with market data | `data/` |
| Strategy parameters or findings that show a statistically validated edge | A separate private repository |
| Employer materials of any kind | Never in this project |
| Local tool settings (`.claude/`, `.codex/`) | The owner's machine |

## Rules

1. **When unsure, keep it private.** Moving something from private to public is easy. The reverse isn't, because Git history is permanent.
2. **Validated edges move private.** If a strategy passes Stage 6 validation, its parameters and supporting analysis move to a private repository before any further commits. The public repository keeps the method and the fact that validation happened, not the edge itself.
3. **Account figures are assumptions.** Public docs refer to the configured experimental account (`config/risk.yaml`), not personal finances.
4. **Check before every commit.** Review `git status` and the diff for keys, data files, account details and personal information.
5. **A leak means rotate first.** If a secret is ever committed, revoke and replace it immediately. Removing it from history comes second and needs owner approval, because it requires a force push.
