"""Closing-auction checks for alpaca-conventions.md section 9 (ADR-047).

For each symbol and session: the closing-cross prints (condition 6) in the SIP trades around the close, the
close-boundary bar (16:00, or 13:00 on an early close), and the closing auction from Alpaca's auctions endpoint.
Reports whether the cross falls inside the boundary bar and whether the two sources agree.

Usage: .venv/bin/python -I tools/conventions_checks/closing_auction.py AAPL:2026-11-20 NVDA:2025-11-28 ...
Reads ALPACA_API_KEY / ALPACA_SECRET_KEY from .env; prints no credentials. Output is evidence for the
conventions review, not stored data.
"""
import datetime as dt
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
env = dict(l.split("=", 1) for l in (ROOT / ".env").read_text().splitlines() if "=" in l and not l.startswith("#"))
H = {"APCA-API-KEY-ID": env["ALPACA_API_KEY"].strip().strip('"'),
     "APCA-API-SECRET-KEY": env["ALPACA_SECRET_KEY"].strip().strip('"')}
NY, UTC = ZoneInfo("America/New_York"), ZoneInfo("UTC")


def get(path, key, **q):
    out, tok = [], None
    while True:
        qq = dict(q, limit=10000, feed="sip")
        if tok:
            qq["page_token"] = tok
        url = f"https://data.alpaca.markets/v2/stocks/{path}?" + urllib.parse.urlencode(qq)
        d = json.load(urllib.request.urlopen(urllib.request.Request(url, headers=H)))
        part = d.get(key) or []
        if isinstance(part, dict):   # multi-symbol endpoints key by symbol
            part = [x for v in part.values() for x in v]
        out += part
        tok = d.get("next_page_token")
        if not tok:
            return out


def check(sym, day, close_time):
    d = dt.date.fromisoformat(day)
    close = dt.datetime.combine(d, close_time, NY)
    lo, hi = close - dt.timedelta(minutes=1), close + dt.timedelta(minutes=10)
    trades = get(f"{sym}/trades", "trades", start=lo.isoformat(), end=hi.isoformat())
    cross = [t for t in trades if "6" in (t.get("c") or [])]
    official = [t for t in trades if "M" in (t.get("c") or [])]
    bars = get(f"{sym}/bars", "bars", timeframe="1Min", adjustment="raw", start=close.isoformat(),
               end=(close + dt.timedelta(minutes=1) - dt.timedelta(seconds=1)).isoformat())
    auctions = get("auctions", "auctions", symbols=sym, start=day, end=day)
    closing = [x for a in auctions for x in (a.get("c") or [])]
    bar = bars[0] if bars else None
    in_bar = all(close <= dt.datetime.fromisoformat(t["t"].replace("Z", "+00:00")) < close + dt.timedelta(minutes=1)
                 for t in cross)
    cross_size = sum(t["s"] for t in cross)
    cross_px = (sum(t["p"] * t["s"] for t in cross) / cross_size) if cross_size else None
    return {"symbol": sym, "session": day, "close": close.strftime("%H:%M"), "cross_prints": len(cross),
            "cross_size": cross_size, "cross_price": cross_px,
            "cross_times": sorted({t["t"][11:23] for t in cross}), "cross_exchanges": sorted({t["x"] for t in cross}),
            "cross_in_boundary_bar": bool(cross) and in_bar,
            "official_close_M": [(t["p"], t["s"], t["x"]) for t in official][:3],
            "boundary_bar": {k: bar[k] for k in ("t", "c", "v", "vw", "n")} if bar else None,
            "cross_share_of_bar_volume": round(cross_size / bar["v"], 3) if bar and bar["v"] else None,
            "auctions_endpoint_closing": closing[:6]}


if __name__ == "__main__":
    from datetime import time
    import exchange_calendars as xc
    cal = xc.get_calendar("XNYS")
    for arg in sys.argv[1:]:
        sym, day = arg.split(":")
        close_time = cal.session_close(day).tz_convert(NY).time()
        print(json.dumps(check(sym, day, close_time), default=str))
