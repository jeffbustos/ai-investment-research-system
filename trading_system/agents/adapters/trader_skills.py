"""Adapter for the installed trader skills (ADR-008). Runs their scripts as separate processes with --json.

Only read-only research scripts are exposed (news, facts). Order-related skills (trader-broker) are deliberately
not wrapped: external components have no execution authority (R26.2).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Callable

from . import AdapterError, AdapterUnavailable

DEFAULT_SKILLS_DIR = Path.home() / ".claude" / "skills"


class TraderSkillsAdapter:
    def __init__(self, project_root: Path, state_dir: Path, skills_dir: Path | None = None,
                 python: str | None = None, runner: Callable = subprocess.run, timeout: float = 120.0):
        self.project_root = Path(project_root)
        self.state_dir = Path(state_dir)
        self.skills_dir = Path(skills_dir or os.environ.get("TS_SKILLS_DIR", DEFAULT_SKILLS_DIR))
        self.python = python or sys.executable
        self.runner = runner
        self.timeout = timeout

    @property
    def config_path(self) -> Path:
        return self.project_root / "trader" / "config.json"

    def _script(self, skill: str, name: str) -> Path:
        path = self.skills_dir / skill / name
        if not path.is_file():
            raise AdapterUnavailable(f"{skill} is not installed ({path} missing)")
        return path

    def sec_identity(self) -> str | None:
        env = os.environ.get("SEC_USER_AGENT", "").strip()
        if env:
            return env
        try:
            value = json.loads(self.config_path.read_text()).get("sec_user_agent", "").strip()
        except (OSError, json.JSONDecodeError):
            return None
        return value or None

    def _run(self, cmd: list[str]) -> subprocess.CompletedProcess:
        try:
            return self.runner(cmd, cwd=str(self.project_root), capture_output=True, text=True,
                               timeout=self.timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired as exc:
            raise AdapterError(f"{Path(cmd[1]).parent.name} timed out after {self.timeout:.0f}s") from exc

    def news(self, tickers: list[str], hours: float = 72) -> dict:
        """Recent headlines (and SEC 8-Ks when an SEC identity is configured). The agent keeps its own state file."""
        script = self._script("trader-news", "news.py")
        self.state_dir.mkdir(parents=True, exist_ok=True)
        cmd = [self.python, str(script), "--tickers", *tickers, "--hours", str(hours), "--all", "--json",
               "--state", str(self.state_dir / "news_state.json"), "--config", str(self.config_path)]
        if not self.sec_identity():
            cmd.append("--no-sec")
        proc = self._run(cmd)
        if proc.returncode not in (0, 1):  # 0 = new items, 1 = nothing new
            raise AdapterError(f"trader-news exited {proc.returncode}: {proc.stderr.strip()[-300:]}")
        try:
            data = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise AdapterError("trader-news returned invalid JSON") from exc
        data["sec_included"] = bool(self.sec_identity())
        return data

    def facts(self, ticker: str, quarters: int = 6) -> dict:
        """SEC XBRL fundamentals for one company. Requires the owner's SEC identity."""
        if not self.sec_identity():
            raise AdapterUnavailable("SEC identity not configured (owner action: set SEC_USER_AGENT or "
                                     "sec_user_agent in trader/config.json to 'Name email')")
        script = self._script("trader-analyst", "facts.py")
        proc = self._run([self.python, str(script), ticker, "--quarters", str(quarters), "--json",
                          "--config", str(self.config_path)])
        if proc.returncode != 0:
            raise AdapterError(f"trader-analyst exited {proc.returncode}: {proc.stderr.strip()[-300:]}")
        try:
            results = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise AdapterError("trader-analyst returned invalid JSON") from exc
        if not results:
            raise AdapterError(f"no SEC facts for {ticker}")
        return results[0]
