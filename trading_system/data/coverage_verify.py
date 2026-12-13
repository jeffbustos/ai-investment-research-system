"""Trade-level verification of coverage shortfalls (Stage 2 item 2.A, ADR-046).

The coverage report finds regular minutes without a bar and classifies them from bar data alone. This module checks
each missing minute against the provider's individual trades and records what it finds:

- `no_price_setting_trade`: the minute had trades, but every one was an odd lot or carried a condition that can't
  set a bar's price (see `NON_PRICE_SETTING`). The provider builds no bar for such a minute. This is legitimate
  inactivity in price terms, not missing data, though the minute's volume is absent from bar-based totals.
- `no_trades`: the provider has no trade at all in the minute. For a liquid instrument this is a provider gap or a
  trading halt; telling the two apart needs the exchanges' halt history, which the system doesn't have.
- `unexplained_missing_bar`: the minute had at least one price-setting trade, yet no bar. A provider bar gap.

A session's verified class is the most serious class among its missing minutes: unexplained, then no trades, then
no price-setting trade.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pandas as pd

from .calendar import MarketCalendar

# Conditions Alpaca staff list as excluded from a bar's prices (alpaca-conventions.md section 2). T (extended
# hours) is kept because this module only checks regular minutes. Odd lots are also identified by size.
NON_PRICE_SETTING = frozenset("B W 4 7 9 C G H I M N P Q R T U V Z".split())
# Conditions excluded from bar volume (alpaca-conventions.md section 2).
VOLUME_EXCLUDED = frozenset({"M", "Q", "9"})
ROUND_LOT = 100

MINUTE_CLASSES = ("no_price_setting_trade", "no_trades", "unexplained_missing_bar")
SESSION_CLASS = {"unexplained_missing_bar": "provider_bar_gap", "no_trades": "no_trades_provider_gap_or_halt",
                 "no_price_setting_trade": "inactivity_no_price_setting_trade"}
SEVERITY = {"unexplained_missing_bar": 3, "no_trades": 2, "no_price_setting_trade": 1}

TradeFetcher = Callable[[str, pd.Timestamp, pd.Timestamp], pd.DataFrame]


def is_price_setting(size: float, conditions) -> bool:
    return size >= ROUND_LOT and not (set(conditions or ()) & NON_PRICE_SETTING)


def classify_minute(trades: pd.DataFrame) -> dict:
    """Classify one bar-less minute from its trades."""
    if trades is None or trades.empty:
        return {"minute_class": "no_trades", "trades": 0, "odd_lot_trades": 0, "volume": 0.0, "conditions": ""}
    price_setting = [is_price_setting(s, c) for s, c in zip(trades["size"], trades["conditions"])]
    counted = [not (set(c or ()) & VOLUME_EXCLUDED) for c in trades["conditions"]]
    codes = sorted({c for cs in trades["conditions"] for c in (cs or ())})
    return {"minute_class": "unexplained_missing_bar" if any(price_setting) else "no_price_setting_trade",
            "trades": int(len(trades)), "odd_lot_trades": int((trades["size"] < ROUND_LOT).sum()),
            "volume": float(trades.loc[counted, "size"].sum()), "conditions": " ".join(codes)}


def _blocks(offsets: list[int]) -> list[tuple[int, int]]:
    """Contiguous runs of minute offsets, as (first, last) inclusive."""
    out: list[tuple[int, int]] = []
    for m in sorted(offsets):
        if out and m == out[-1][1] + 1:
            out[-1] = (out[-1][0], m)
        else:
            out.append((m, m))
    return out


@dataclass
class Verification:
    minutes: pd.DataFrame    # one row per missing minute
    sessions: pd.DataFrame   # one row per verified shortfall session


def verify_shortfalls(report: pd.DataFrame, fetch_trades: TradeFetcher, calendar: MarketCalendar, *,
                      checkpoint: Path | None = None, progress: Callable[[int, int], None] | None = None
                      ) -> Verification:
    """Check every missing minute of every shortfall session in a coverage report against trades.

    Zero-row sessions are skipped (there is no partial bar set to explain). With `checkpoint`, each finished
    session is appended to a JSON-lines file and skipped on a rerun, so a stopped verification resumes."""
    todo = report[(report["status"] != "complete") & (report["status"] != "zero_rows")]
    done: dict[tuple[str, str], list[dict]] = {}
    if checkpoint is not None and checkpoint.exists():
        for line in checkpoint.read_text().splitlines():
            if line.strip():
                rec = json.loads(line)
                done[(rec["symbol"], rec["session"])] = rec["minutes"]
    rows: list[dict] = []
    total = len(todo)
    for i, r in enumerate(todo.itertuples(index=False), 1):
        key = (str(r.symbol), str(r.session))
        if key in done:
            rows.extend(done[key])
        else:
            offsets = [int(x) for x in str(r.missing_offsets).split()] if str(r.missing_offsets) not in ("", "nan") \
                else []
            open_ = calendar.bounds(pd.Timestamp(r.session).date()).open
            session_rows = []
            for first, last in _blocks(offsets):
                start = open_ + pd.Timedelta(minutes=first)
                end = open_ + pd.Timedelta(minutes=last + 1)
                trades = fetch_trades(key[0], start, end)
                minute = ((trades["ts"] - open_).dt.total_seconds() // 60).astype(int) if len(trades) else None
                for m in range(first, last + 1):
                    t = trades[minute == m] if minute is not None else None
                    session_rows.append({"symbol": key[0], "session": key[1], "offset": m,
                                         "minute_et": (open_ + pd.Timedelta(minutes=m)).tz_convert(
                                             "America/New_York").strftime("%H:%M"), **classify_minute(t)})
            rows.extend(session_rows)
            if checkpoint is not None:
                with checkpoint.open("a") as fh:
                    fh.write(json.dumps({"symbol": key[0], "session": key[1], "minutes": session_rows}) + "\n")
        if progress:
            progress(i, total)
    minutes = pd.DataFrame(rows, columns=["symbol", "session", "offset", "minute_et", "minute_class", "trades",
                                          "odd_lot_trades", "volume", "conditions"])
    return Verification(minutes=minutes, sessions=summarize(report, minutes))


def summarize(report: pd.DataFrame, minutes: pd.DataFrame) -> pd.DataFrame:
    """One row per verified session: counts by minute class, the session's verified class, and the volume that
    traded in minutes without a bar."""
    if minutes.empty:
        return pd.DataFrame(columns=["symbol", "session", "verified_class"])
    counts = minutes.pivot_table(index=["symbol", "session"], columns="minute_class", values="offset",
                                 aggfunc="count", fill_value=0)
    for c in MINUTE_CLASSES:
        if c not in counts:
            counts[c] = 0
    counts = counts[list(MINUTE_CLASSES)]
    worst = minutes.assign(sev=minutes["minute_class"].map(SEVERITY)).groupby(["symbol", "session"])["sev"].max()
    inverse = {v: k for k, v in SEVERITY.items()}
    out = counts.join(minutes.groupby(["symbol", "session"])["volume"].sum().rename("barless_volume"))
    out["verified_class"] = worst.map(lambda s: SESSION_CLASS[inverse[s]])
    out = out.reset_index()
    keep = ["symbol", "session", "year", "expected_regular", "present_regular", "coverage", "status"]
    return report[keep].merge(out, on=["symbol", "session"], how="inner")
