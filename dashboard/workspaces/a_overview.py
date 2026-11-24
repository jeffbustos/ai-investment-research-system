import json

import streamlit as st

from common import header

d = header("Executive overview", "System state, latest research, alerts. Live trading is disabled in code.")
if d.ready:
    run = d.latest_run()
    costs = d.costs_report()
    inc = d.incidents()
    stats = d.agent_stats()
    c = st.columns(6)
    c[0].metric("Mode", d.bundle.settings.system.mode)
    c[1].metric("Live trading", "disabled")
    c[2].metric("Latest run", run["status"] if run else "none")
    c[3].metric("Critical incidents", int((inc["severity"] == "critical").sum()) if not inc.empty else 0)
    c[4].metric("AI spend this month", f"${costs['variable_spend']['ai_inference']:.2f}",
                help=f"Budget ${costs['ai_budget_usd']:.0f}")
    c[5].metric("Roles registered", len(stats))

    st.subheader("Account")
    st.info("Paper trading is not connected yet (Stage 5). Equity, cash, buying power, exposure and P/L appear "
            "here once the Alpaca paper account is linked and the risk engine (Stage 4) is approved.")

    st.subheader("Latest research brief")
    brief = next((f for f in d.findings(run["run_id"]) if f["agent_id"] == "01"), None) if run else None
    st.text(brief["summary"] if brief else "No research brief yet.")

    st.subheader("Agent health")
    counts = stats.groupby("status").size().to_dict()
    cols = st.columns(max(len(counts), 1))
    for col, (status, n) in zip(cols, sorted(counts.items())):
        col.metric(status.replace("_", " "), n)

    st.subheader("Alerts")
    failed = d.q("SELECT run_id, agent_id, error, finished_at FROM tasks WHERE status='failed' "
                 "ORDER BY finished_at DESC LIMIT 20")
    crit = inc[inc["severity"] == "critical"] if not inc.empty else inc
    if failed.empty and crit.empty:
        st.success("No failed tasks or critical data incidents.")
    if not failed.empty:
        st.error("Failed tasks")
        st.dataframe(failed, hide_index=True, width="stretch")
    if not crit.empty:
        st.error("Critical data incidents")
        st.dataframe(crit, hide_index=True, width="stretch")
    if run:
        st.caption(f"Run {run['run_id']} · started {run['started_at']} · summary {json.loads(run['summary'] or '{}')}")
