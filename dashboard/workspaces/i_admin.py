import pandas as pd
import streamlit as st

from common import header

d = header("Administration", "Providers, data sources, configuration, system mode and audit integrity.")
st.subheader("System mode")
s = d.bundle.settings
st.write(f"Mode **{s.system.mode}** · live trading **disabled in code** · timezone {s.system.timezone} · "
         f"data root `{s.data_root()}`")
st.subheader("Credentials and integrations (presence only, values never shown)")
st.dataframe(pd.DataFrame(d.provider_status().items(), columns=["item", "configured"]), hide_index=True)
st.subheader("Data sources")
st.dataframe(pd.DataFrame([x.model_dump() for x in d.bundle.data_sources.sources]).astype(str), hide_index=True,
             width="stretch")
st.subheader("Cost register")
st.dataframe(pd.DataFrame([x.model_dump() for x in d.bundle.cost_register.recurring]), hide_index=True,
             width="stretch")
st.subheader("Configuration files")
name = st.selectbox("File", ["settings.yaml", "risk.yaml", "indicators.yaml", "universe.yaml", "data_sources.yaml",
                             "cost_register.yaml", "ai_pricing.yaml"])
st.code(d.config_text(name), language="yaml")
if d.ready:
    st.subheader("Configuration change log")
    st.dataframe(d.q("SELECT kind, version, sha256, recorded_at FROM config_versions ORDER BY id DESC"),
                 hide_index=True, width="stretch")
    ok, bad = d.audit_ok()
    if ok:
        st.success("Audit hash chain intact")
    else:
        st.error(f"Audit chain broken at entry {bad}")
st.caption("Changes are made in config files (versioned and logged), not from this page. Owner approval is "
           "required for risk limits, budget, brokerage permissions and live trading.")
