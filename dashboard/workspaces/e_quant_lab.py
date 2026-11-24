import pandas as pd
import streamlit as st

from common import header, planned

d = header("Quantitative laboratory", "Strategy registry, experiment design and indicator configuration.")
rows = [{"id": s["id"], "name": s["name"], "version": s["version"], "status": s["status"],
         "variants": ", ".join(v["id"] for v in s.get("variants", [])),
         "experiments": ", ".join(s.get("experiment_design", []))} for s in d.strategies()]
st.subheader("Strategy registry")
st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
for s in d.strategies():
    with st.expander(f"{s['name']} · rationale and research factors"):
        st.write(s.get("rationale", ""))
        st.write("Research factors: " + ", ".join(s.get("research_factors", [])))
st.subheader("Experiment design (per family)")
st.markdown("- **A** simple non-AI baseline\n- **B** enhanced multi-timeframe technical version\n"
            "- **C** AI-assisted version (market intelligence)\n- **D** full decision system (regime, research, "
            "portfolio selection, risk review)\n\nSame risk limits, data and execution assumptions across A-D.")
st.subheader("Indicator configuration")
ind = d.bundle.indicators
st.json(ind.model_dump(), expanded=False)
st.warning(f"Provisional parameters pending owner confirmation: {', '.join(ind.ema.provisional)} EMA periods.")
planned("event-driven backtester, walk-forward and out-of-sample validation, experiment tracking and the strategy "
        "approval workflow (Stage 3).")
