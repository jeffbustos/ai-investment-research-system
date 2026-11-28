"""Alpaca corporate actions (Stage 2 item 2.A; read under the C3 as-of rules).

Observed conventions (verified 2026-11-24):
- Each action carries an `id`, the symbol, CUSIP, and ex, record, payable and process dates; there is no
  declaration date.
- The request's start and end filter on the process date, not the ex-date. Splits are processed on their ex-date;
  cash dividends on their payable date, which can be weeks after the ex-date. Fetch windows are therefore padded
  forward, and the store records which process-date window each fetch covered.
"""

from __future__ import annotations

import os
import time
from datetime import date, timedelta

from .providers.base import ProviderUnavailable

SOURCE = "alpaca_corporate_actions"
DIVIDEND_PROCESS_PAD_DAYS = 90          # ex-date to process (payable) date lag covered by a fetch window
_SYMBOL_FIELDS = ("symbol", "source_symbol", "old_symbol", "acquiree_symbol", "target_symbol", "new_symbol",
                  "acquirer_symbol")


def _singular(group: str) -> str:
    return group[:-1] if group.endswith("s") else group


def flatten(raw: dict) -> list[dict]:
    """Alpaca's grouped response ({"forward_splits": [...], "cash_dividends": [...]}) as one list of actions."""
    out = []
    for group, items in sorted((raw or {}).items()):
        for item in items or []:
            symbol = next((item[f] for f in _SYMBOL_FIELDS if item.get(f)), None)
            if not symbol:
                continue
            action_type = _singular(group)
            key = item.get("id") or f"{action_type}|{symbol}|{item.get('ex_date')}|{item.get('process_date')}"
            out.append({**item, "action_key": str(key), "action_type": action_type, "symbol": str(symbol).upper()})
    return out


class AlpacaCorporateActions:
    source = SOURCE

    def __init__(self, client=None, key_env: str = "ALPACA_API_KEY", secret_env: str = "ALPACA_SECRET_KEY",
                 max_retries: int = 5, retry_wait: float = 2.0):
        self._client = client
        self.key_env, self.secret_env = key_env, secret_env
        self.max_retries, self.retry_wait = max_retries, retry_wait

    def _get_client(self):
        if self._client is not None:
            return self._client
        key, secret = os.environ.get(self.key_env), os.environ.get(self.secret_env)
        if not key or not secret:
            raise ProviderUnavailable("alpaca corporate actions: API keys not configured")
        from alpaca.data.historical.corporate_actions import CorporateActionsClient
        self._client = CorporateActionsClient(key, secret, raw_data=True)
        return self._client

    @staticmethod
    def window(first_ex: date, last_ex: date) -> tuple[date, date]:
        """Process-date window that covers actions with ex-dates in [first_ex, last_ex]."""
        return first_ex, last_ex + timedelta(days=DIVIDEND_PROCESS_PAD_DAYS)

    def fetch(self, symbols: list[str], start: date, end: date) -> list[dict]:
        """Actions whose process date falls in [start, end] (Alpaca's filter), for these symbols."""
        from alpaca.data.requests import CorporateActionsRequest
        request = CorporateActionsRequest(symbols=[s.upper() for s in symbols], start=start, end=end)
        client = self._get_client()
        for attempt in range(self.max_retries + 1):
            try:
                raw = client.get_corporate_actions(request)
                break
            except Exception as exc:
                text = str(exc).lower()
                if ("429" in text or "rate limit" in text or "too many requests" in text) and \
                        attempt < self.max_retries:
                    time.sleep(self.retry_wait * (2 ** attempt))
                    continue
                raise ProviderUnavailable(f"alpaca corporate actions: {type(exc).__name__}: {exc}") from exc
        return flatten(raw if isinstance(raw, dict) else {})
