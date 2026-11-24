import pandas as pd
import streamlit as st

from common import header, planned

d = header("Risk center", "Owner-approved limits, pending limits and emergency controls.")
risk = d.bundle.risk
rows = [{"limit": k, "value": None if v.value is None else str(v.value), "unit": v.unit, "approved": v.approved, "note": v.note}
        for k, v in risk.limits.items()]
c = st.columns(3)
c[0].metric("Approved limits", sum(r["approved"] and r["value"] is not None for r in rows))
c[1].metric("Pending owner approval", len(risk.pending()))
c[2].metric("STOP file", "present (halt)" if d.stop_file().exists() else "absent")
st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
st.caption("Pending limits block paper trading: the Stage 4 risk engine refuses to start while any required limit "
           "is pending (ADR-019).")
st.subheader("Account policy")
st.json(risk.account)
st.subheader("Emergency controls")
st.markdown("| Control | Status |\n|---|---|\n| STOP file halts all trading | policy approved; enforced from Stage 4 |\n"
            "| Pause system / block new positions | Stage 4 |\n| Disable strategy or role | Stage 4-5 |\n"
            "| Cancel open orders / liquidation procedure | Stage 5 |\n| Revoke execution / revert to paper-only | "
            "Stage 5 (live is disabled in code today) |")
planned("deterministic risk engine with exposure, concentration, settlement and drawdown checks (Stage 4).")
