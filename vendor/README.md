# Third-Party Code

## TradingAgents

| Item | Detail |
|---|---|
| Project | TradingAgents: Multi-Agents LLM Financial Trading Framework |
| Author | Tauric Research |
| Repository | https://github.com/TauricResearch/TradingAgents |
| Version | v0.7.1 |
| Upstream commit | `9fa1196fffbcfd9de5146d2dd2869df84ab99838` |
| Commit date | 2026-11-04 ("announce Trading-R1 official release", v0.7.1 plus a README update) |
| License | Apache License 2.0, kept unmodified at [`TradingAgents/LICENSE`](TradingAgents/LICENSE). Upstream has no NOTICE file |
| Location | `vendor/TradingAgents/` |

### Changes from upstream

Verified on 2026-11-27 by comparing this copy file by file against the upstream commit above.

- **Source code:** no modifications.
- **Omitted:** the top-level `assets/` folder (README images) and `.env.enterprise.example` (an empty Azure configuration template). Both are excluded by this repository's `.gitignore`. The package's own `tradingagents/assets/` folder is included.
- **Added outside the vendor folder:** `bin/tradingagents`, a wrapper script written for this project that sets runtime options and keeps TradingAgents' data under `data/tradingagents`.

### How this project uses it

TradingAgents runs as an optional deep-research step. Its output is advisory only (ADR-032). It has no order path and can't override this project's risk rules.

### Updating

Replace the folder with a newer upstream commit only in its own pull request, re-run the comparison, and update this file.
