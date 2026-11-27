import pandas as pd
import streamlit as st

from common import header, planned

d = header("Performance analytics", "Net-of-cost performance, operating costs and data coverage.")
st.info("No trades yet: paper trading starts in Stage 5. Per-share and position P/L will be labeled separately.")
if d.ready:
    rep = d.costs_report()
    st.subheader(f"Operating costs · {rep['month']}")
    c = st.columns(3)
    c[0].metric("Total this month", f"${rep['total_usd']:.2f}")
    c[1].metric("AI budget remaining", f"${rep['ai_budget_remaining_usd']:.2f}")
    c[2].metric("Items awaiting approval", len(rep["pending_approval"]))
    spend = pd.DataFrame({"variable": rep["variable_spend"], "committed": rep["committed_recurring"]})
    st.dataframe(spend, width="stretch")
    by_agent = pd.DataFrame(rep["by_agent"])
    if not by_agent.empty:
        st.subheader("AI usage by role")
        st.dataframe(by_agent, hide_index=True, width="stretch")
    st.download_button("Export cost events (CSV)", d.q("SELECT * FROM cost_events").to_csv(index=False),
                       "cost_events.csv", "text/csv")
st.subheader("Market data coverage")
for feed, adjustment in d.series():
    st.caption(f"{feed} / {adjustment}")
    st.dataframe(d.coverage(feed, adjustment), hide_index=True, width="stretch")
planned("equity curve, drawdowns, win rate, profit factor, expectancy, Sharpe/Sortino, attribution by strategy, "
        "time, regime and role (Stages 5-6).")
