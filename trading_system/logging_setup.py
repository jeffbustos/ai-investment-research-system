"""Structured JSON logging with secret redaction (R21.1)."""

from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

_SECRET_NAME = re.compile(r"(KEY|SECRET|TOKEN|PASSWORD|PASSPHRASE)", re.IGNORECASE)
_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"(?i)((?:api[_-]?key|secret|token|password)\s*[=:]\s*)([^\s,;]+)"),
    re.compile(r"(?i)(authorization:\s*bearer\s+)(\S+)"),
]
REDACTED = "[REDACTED]"


def redact(text: str, secrets: list[str] | None = None) -> str:
    if secrets is None:
        secrets = [v for k, v in os.environ.items() if _SECRET_NAME.search(k) and v and len(v) >= 8]
    for s in secrets:
        text = text.replace(s, REDACTED)
    text = _PATTERNS[0].sub(REDACTED, text)
    for p in _PATTERNS[1:]:
        text = p.sub(lambda m: m.group(1) + REDACTED, text)
    return text


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = ()
        ctx = getattr(record, "context", None)
        if isinstance(ctx, dict):
            record.context = json.loads(redact(json.dumps(ctx, default=str)))
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {"ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
                 "level": record.levelname, "logger": record.name, "msg": record.getMessage()}
        ctx = getattr(record, "context", None)
        if ctx:
            entry["context"] = ctx
        if record.exc_info:
            entry["exc"] = redact(self.formatException(record.exc_info))
        return json.dumps(entry, default=str)


def setup_logging(logs_dir: Path, level: str = "INFO", console: bool = True) -> logging.Logger:
    logger = logging.getLogger("trading_system")
    logger.setLevel(level)
    logger.propagate = False
    for h in list(logger.handlers):
        logger.removeHandler(h)
        h.close()
    logs_dir = Path(logs_dir)
    logs_dir.mkdir(parents=True, exist_ok=True)
    fh = RotatingFileHandler(logs_dir / "system.jsonl", maxBytes=5_000_000, backupCount=5, encoding="utf-8")
    fh.setFormatter(JsonFormatter())
    fh.addFilter(RedactingFilter())
    logger.addHandler(fh)
    if console:
        ch = logging.StreamHandler()
        ch.setLevel("WARNING")
        ch.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        ch.addFilter(RedactingFilter())
        logger.addHandler(ch)
    return logger


def get_logger(name: str = "") -> logging.Logger:
    return logging.getLogger("trading_system" + (f".{name}" if name else ""))
