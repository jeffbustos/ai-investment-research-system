import pandas as pd
import streamlit as st

from common import findings_frame, header, planned

d = header("Trade journal", "Every run and decision, reconstructed from records stored at the time.")
if d.ready:
    st.subheader("Trade proposals")
    props = d.q("SELECT id, symbol, status, created_at FROM trade_proposals ORDER BY created_at DESC")
    if props.empty:
        st.caption("No trade proposals yet (Stage 4).")
    else:
        st.dataframe(props, hide_index=True, width="stretch")
    st.subheader("Research runs")
    runs = d.runs()
    if runs.empty:
        st.info("No runs yet.")
    else:
        st.dataframe(runs, hide_index=True, width="stretch")
        run_id = st.selectbox("Reconstruct run", runs["run_id"].tolist())
        tasks = d.tasks(run_id)
        st.markdown("**Decision sequence (tasks in order)**")
        st.dataframe(tasks, hide_index=True, width="stretch")
        st.markdown("**Findings available during this run**")
        st.dataframe(findings_frame(d.findings(run_id)).drop(columns=["finding_id"], errors="ignore"),
                     hide_index=True, width="stretch")
        inc = d.incidents(run_id)
        if not inc.empty:
            st.markdown("**Data incidents**")
            st.dataframe(inc, hide_index=True, width="stretch")
        n = d.q("SELECT COUNT(*) AS n FROM messages WHERE run_id=?", (run_id,))
        st.caption(f"{int(n['n'].iloc[0]) if not n.empty else 0} structured messages recorded for this run. "
                   "Records are append-only, so later information never changes this view.")
planned("orders, executions, position changes, exit rationale, outcomes and lessons learned (Stages 4-6).")
