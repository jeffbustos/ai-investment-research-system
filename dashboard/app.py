"""Trading system workspace (Streamlit, presentation layer only). Run: python -m trading_system dashboard"""
import streamlit as st

st.set_page_config(page_title="Trading System", page_icon=":material/monitoring:", layout="wide")
pages = [
    st.Page("workspaces/a_overview.py", title="A · Executive overview", icon=":material/dashboard:", default=True),
    st.Page("workspaces/b_trading_desk.py", title="B · Trading desk", icon=":material/candlestick_chart:"),
    st.Page("workspaces/c_market_intelligence.py", title="C · Market intelligence", icon=":material/newspaper:"),
    st.Page("workspaces/d_agents.py", title="D · Agent command center", icon=":material/hub:"),
    st.Page("workspaces/e_quant_lab.py", title="E · Quant laboratory", icon=":material/science:"),
    st.Page("workspaces/f_risk.py", title="F · Risk center", icon=":material/shield:"),
    st.Page("workspaces/g_performance.py", title="G · Performance analytics", icon=":material/query_stats:"),
    st.Page("workspaces/h_journal.py", title="H · Trade journal", icon=":material/menu_book:"),
    st.Page("workspaces/i_admin.py", title="I · Administration", icon=":material/settings:"),
]
st.sidebar.caption("Mode: research · Live trading disabled in code")
st.navigation(pages).run()
