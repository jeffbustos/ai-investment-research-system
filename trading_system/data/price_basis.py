"""Price basis (contract C3).

Absolute price gates (the $5 minimum) use raw prices, the prices that traded. Comparisons across sessions (gaps,
prior-session levels, multi-session indicators, average volume) put every bar on one split basis: the split
factors effective at the cutoff, from the corporate-actions table as of that cutoff. A later split therefore
can't change an earlier qualification, and a split can't look like a price move. Bars after the last split are
unchanged, so the latest price is the raw price.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .calendar import NY

SPLIT_TYPES = ("forward_split", "reverse_split")


def split_factors(actions: list[dict], cutoff_day: str) -> list[tuple[str, float]]:
    """(ex_date, new_rate / old_rate) for splits effective on or before the cutoff's session day."""
    out = []
    for a in actions:
        if a.get("action_type") not in SPLIT_TYPES:
            continue
        details = a.get("details") or {}
        ex = a.get("ex_date") or details.get("ex_date")
        old, new = float(details.get("old_rate") or 0), float(details.get("new_rate") or 0)
        if not ex or ex > cutoff_day or old <= 0 or new <= 0 or old == new:
            continue
        out.append((str(ex), new / old))
    return sorted(out)


def to_split_basis(bars: pd.DataFrame, factors: list[tuple[str, float]]) -> pd.DataFrame:
    """Restate bars before each split's ex-date in post-split shares: prices / factor, volume * factor.
    Trade counts are unchanged (a split doesn't change how many trades happened)."""
    if bars.empty or not factors:
        return bars
    out = bars.copy()
    day = pd.to_datetime(out["ts"], utc=True).dt.tz_convert(NY).dt.strftime("%Y-%m-%d").to_numpy()
    mult = np.ones(len(out))
    for ex, factor in factors:
        mult = np.where(day < ex, mult * factor, mult)
    for col in ("open", "high", "low", "close", "bar_vwap"):
        if col in out.columns:
            out[col] = out[col].astype(float) / mult
    out["volume"] = out["volume"].astype(float) * mult
    return out
