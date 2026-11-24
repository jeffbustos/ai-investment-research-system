import streamlit as st

from common import findings_frame, header, show_finding

d = header("Market intelligence", "Findings from every research role, with evidence labels, sources and timestamps.")
if d.ready:
    runs = d.runs()
    run_ids = ["(all recent)"] + runs["run_id"].tolist() if not runs.empty else ["(all recent)"]
    c = st.columns(4)
    run_id = c[0].selectbox("Run", run_ids)
    findings = d.findings(None if run_id == "(all recent)" else run_id)
    df = findings_frame(findings)
    if df.empty:
        st.info("No findings yet.")
    else:
        sym = c[1].multiselect("Symbol", sorted(df["symbol"].dropna().unique()))
        agent = c[2].multiselect("Role", sorted(df["agent"].unique()))
        avail = c[3].multiselect("Availability", ["available", "partial", "unavailable"])
        view = df
        if sym:
            view = view[view["symbol"].isin(sym)]
        if agent:
            view = view[view["agent"].isin(agent)]
        if avail:
            view = view[view["availability"].isin(avail)]
        st.dataframe(view.drop(columns=["finding_id"]), hide_index=True, width="stretch")
        choice = st.selectbox("Inspect finding", view["finding_id"].tolist(),
                              format_func=lambda fid: f"{fid} · " + view.set_index("finding_id").loc[fid, "summary"][:80])
        if choice:
            show_finding(next(f for f in findings if f["finding_id"] == choice))
st.caption("Text from news, filings and social sources is untrusted data: it can never authorize actions.")
