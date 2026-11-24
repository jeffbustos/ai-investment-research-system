import json

import streamlit as st

from common import header

d = header("Agent command center", "All 23 roles: implementation, AI mode, status, activity, cost, configuration.")
stats = d.agent_stats()
st.dataframe(stats, hide_index=True, width="stretch")
role = st.selectbox("Inspect role", [a.id for a in d.registry], format_func=lambda i: f"{i} · {d.registry.get(i).name}")
a = d.registry.get(role)
c1, c2 = st.columns(2)
with c1:
    st.subheader("Configuration")
    st.json(json.loads(a.model_dump_json()), expanded=False)
    if a.status_note:
        st.caption(a.status_note)
with c2:
    st.subheader("System prompt")
    st.text(a.prompt_text() or "Deterministic role: no prompt.")
if d.ready:
    recent = d.q("SELECT run_id, status, created_at, duration_ms, error FROM tasks WHERE agent_id=? "
                 "ORDER BY created_at DESC LIMIT 20", (role,))
    st.subheader("Recent tasks")
    st.dataframe(recent, hide_index=True, width="stretch")
st.subheader("Research workflow")
st.graphviz_chart("""
digraph {
  rankdir=LR; node [shape=box, style=rounded, fontsize=10];
  ingest [label="Ingest (lineage)"]; i21 [label="21 Data integrity"]; r12 [label="12 Regime (Stage 3)", style=dashed];
  t09 [label="09 Technical"]; s08 [label="08 Scanner"];
  f02 [label="02 Fundamental"]; n03 [label="03 News"]; s04 [label="04 Sentiment"]; m05 [label="05 Macro"];
  d15 [label="15 Deep research\\n(13 bull / 14 bear)"]; c01 [label="01 Research brief"];
  k16 [label="16 Risk engine (Stage 4)", style=dashed]; e17 [label="17 Execution (Stage 5)", style=dashed];
  ingest -> i21 -> r12 -> t09 -> s08; s08 -> f02; s08 -> n03; s08 -> s04; s08 -> m05; s08 -> d15;
  f02 -> c01; n03 -> c01; s04 -> c01; m05 -> c01; d15 -> c01; c01 -> k16 [style=dashed]; k16 -> e17 [style=dashed];
}""")
st.caption("Enabling and disabling roles from this page is planned for Stage 5; configuration changes go through "
           "config files and are recorded in the configuration log.")
