import pandas as pd
import streamlit as st

from common import candle_chart, header, planned

d = header("Trading desk", "Synchronized 15/5/1-minute charts with indicators computed by code on completed candles.")
series = d.series()
left, right = st.columns([1, 3])
if series:
    feed, adjustment = left.selectbox("Data series", series, format_func=lambda s: f"{s[0]} / {s[1]}",
                                      help="Feeds are stored separately and never mixed (C1). SIP is the research "
                                           "feed; Yahoo is diagnostic only.")
    symbols = d.symbols(feed, adjustment)
else:
    symbols = []
if not symbols:
    st.info("No market data stored yet. Run `python -m trading_system ingest` or a research workflow.")
else:
    symbol = left.selectbox("Symbol", symbols)
    frames = d.frames(symbol, feed, adjustment)
    if frames is None or frames.m1.empty:
        st.warning("No completed regular-session bars for this symbol.")
    else:
        sessions = sorted(frames.m1["session_date"].unique())
        day = left.selectbox("Session", sessions, index=len(sessions) - 1, format_func=str)
        cov = d.coverage(feed, adjustment)
        tier = cov.loc[cov["symbol"] == symbol, "classifications"].iloc[0] if not cov.empty else "?"
        left.caption(f"Data tier: **{tier}** (not execution-grade unless 'execution')")
        overlays = ["ema_fast", "ema_intermediate", "ema_slow", "vwap"]
        bands = [c for c in frames.m1.columns if c.startswith("vwap_upper_") or c.startswith("vwap_lower_")]
        m15 = frames.m15[frames.m15["session_date"] == day]
        m5 = frames.m5[frames.m5["session_date"] == day]
        m1 = frames.m1[frames.m1["session_date"] == day]
        with right:
            st.altair_chart(candle_chart(m15, "15-minute · trend and structure", overlays + bands[:2]),
                            width="stretch")
            st.altair_chart(candle_chart(m5, "5-minute · setup", overlays + bands[:2]), width="stretch")
            st.altair_chart(candle_chart(m1, "1-minute · entry and exit timing", overlays + bands),
                            width="stretch")
        last = m1.iloc[-1]
        levels = {k: last.get(k) for k in ["prev_high", "prev_low", "prev_close", "pm_high", "pm_low", "or_high_5",
                                           "or_low_5", "or_high_15", "or_low_15", "or_high_30", "or_low_30"]}
        left.subheader("Levels")
        left.dataframe(pd.DataFrame(levels.items(), columns=["level", "value"]), hide_index=True)
        left.subheader("Last bar")
        left.dataframe(pd.DataFrame({k: [last.get(k)] for k in ["close", "rsi", "atr", "rvol_tod", "vwap"]}).T,
                       width="stretch")
    run = d.latest_run()
    if run:
        scans = [f for f in d.findings(run["run_id"]) if f["agent_id"] == "08"]
        if scans:
            st.subheader("Scanner (latest run)")
            st.dataframe(pd.DataFrame([{**{"symbol": f["symbol"]}, **f["metrics"]} for f in scans]), hide_index=True,
                         width="stretch")
planned("trade proposals, approved and rejected trades (Stage 4); open orders, positions and labeled entry, "
        "stop and target levels on charts (Stage 5).")
