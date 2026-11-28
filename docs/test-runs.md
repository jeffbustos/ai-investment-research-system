# Test Run Log

Append-only. One entry per recorded run of the offline suite. Newest first.

| Date | Commit | Environment | Command | Result | Notes |
|---|---|---|---|---|---|
| 2026-11-27 | `9b90a37` (branch `docs/repo-corrections`) | macOS, Python 3.12.16, project `.venv` | `.venv/bin/python -m pytest -q` | **123 passed** in 32 s | Documentation and CI-workflow changes only; no code changed. Run by Claude Code |
| 2026-11-27 | `08ff941` (merge of PR #1 into `main`) | GitHub Actions, `ubuntu-latest`, Python 3.12 | `python -m pytest -q` (workflow `Tests`, job `offline-tests`, push event) | **Success** | [Run 46098259170](https://github.com/jeffbustos/ai-investment-research-system/actions/runs/46098259170), 02:28:43 to 02:29:43 UTC on 28 Nov (21:28 ET on 27 Nov). Checked through the public GitHub API by Claude Code. The passed-test count is in the job log, which needs a signed-in GitHub account, so it isn't recorded here. One warning: Node.js 20 deprecation for `actions/checkout@v4` and `actions/setup-python@v5`, fixed on `docs/repo-corrections`. The PR #1 head `2836492` also passed ([run 46095854144](https://github.com/jeffbustos/ai-investment-research-system/actions/runs/46095854144)) |
| 2026-11-27 | `0b7f3f4` | Linux, Python 3.12.16, fresh install from `requirements-lock.txt` | `python -m pytest -q` | **123 passed** in 52 s | Clean export of the commit, matching the GitHub Actions setup. By file: Stage 2 data 24, schemas and storage 23, data quality 18, indicators 17, AI and adapters 16, config and registry 13, orchestration and workflow 12 |
| 2026-11-24 | `18d456b` | macOS, Python 3.12, project `.venv` | `python -m pytest` | 98 passed | End of Stage 1, from STATUS.md. Recorded before this log existed |
