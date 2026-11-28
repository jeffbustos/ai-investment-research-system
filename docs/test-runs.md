# Test Run Log

Append-only. One entry per recorded run of the offline suite. Newest first.

| Date | Commit | Environment | Command | Result | Notes |
|---|---|---|---|---|---|
| 2026-11-27 | `0b7f3f4` | Linux, Python 3.12.16, fresh install from `requirements-lock.txt` | `python -m pytest -q` | **123 passed** in 52 s | Clean export of the commit, matching the GitHub Actions setup. By file: Stage 2 data 24, schemas and storage 23, data quality 18, indicators 17, AI and adapters 16, config and registry 13, orchestration and workflow 12 |
| 2026-11-24 | `18d456b` | macOS, Python 3.12, project `.venv` | `python -m pytest` | 98 passed | End of Stage 1, from STATUS.md. Recorded before this log existed |
