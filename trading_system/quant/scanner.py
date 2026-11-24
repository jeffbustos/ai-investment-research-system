"""Market scanner v0 (role 08). Hard eligibility rules plus a provisional attention order.

The attention order (time-of-day relative volume, then absolute gap) only decides which names get research
first. It is not a trading score and carries no weights (R11.1). Strategy-specific ranking comes in Stage 2-3.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ScanResult:
    symbol: str
    eligible: bool
    reasons: list[str] = field(default_factory=list)
    rank: int | None = None
    metrics: dict = field(default_factory=dict)


def scan(snapshots: dict[str, dict], integrity_passed: dict[str, bool], *, min_price: float,
         min_avg_daily_volume: float, min_volume_sessions: int = 2) -> list[ScanResult]:
    results: list[ScanResult] = []
    for symbol, snap in sorted(snapshots.items()):
        r = ScanResult(symbol=symbol, eligible=True)
        keys = ("price", "gap_pct", "rvol_tod", "avg_daily_volume", "avg_daily_volume_sessions",
                "price_vs_vwap_pct", "atr_pct", "m15_ema_stack_bullish", "m15_ema_stack_bearish")
        r.metrics = {k: snap.get(k) for k in keys}
        if not integrity_passed.get(symbol, False):
            r.eligible = False
            r.reasons.append("failed data integrity checks")
        if not snap.get("available"):
            r.eligible = False
            r.reasons.append(snap.get("reason", "no technical snapshot"))
        price = snap.get("price")
        if price is None or price < min_price:
            r.eligible = False
            r.reasons.append(f"price below ${min_price:g} or unavailable")
        sessions = snap.get("avg_daily_volume_sessions") or 0
        adv = snap.get("avg_daily_volume")
        if sessions < min_volume_sessions or adv is None:
            r.eligible = False
            r.reasons.append(f"fewer than {min_volume_sessions} completed sessions to measure volume")
        elif adv < min_avg_daily_volume:
            r.eligible = False
            r.reasons.append(f"average daily volume {adv:,.0f} below {min_avg_daily_volume:,.0f}")
        results.append(r)

    def attention(res: ScanResult) -> tuple:
        rvol = res.metrics.get("rvol_tod")
        gap = res.metrics.get("gap_pct")
        return (rvol is None, -(rvol or 0.0), -(abs(gap) if gap is not None else 0.0), res.symbol)

    for i, res in enumerate(sorted((r for r in results if r.eligible), key=attention), start=1):
        res.rank = i
    return sorted(results, key=lambda r: (r.rank is None, r.rank or 0, r.symbol))
