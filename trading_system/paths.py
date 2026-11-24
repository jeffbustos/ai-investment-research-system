"""Project locations. TS_PROJECT_ROOT and TS_DATA_ROOT override the defaults (used by tests)."""

from __future__ import annotations

import os
from pathlib import Path


def project_root() -> Path:
    env = os.environ.get("TS_PROJECT_ROOT")
    return Path(env).resolve() if env else Path(__file__).resolve().parents[1]


def config_dir() -> Path:
    return project_root() / "config"


def prompts_dir() -> Path:
    return project_root() / "prompts"
