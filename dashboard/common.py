"""Shared helpers for the workspace pages. The dashboard reads storage only (presentation layer)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import altair as alt  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from trading_system.dashboard_data import DashboardData  # noqa: E402

UP, DOWN = "#26a69a", "#ef5350"


@st.cache_resource(ttl=30)
def data() -> DashboardData:
    return DashboardData.load()


def header(title: str, caption: str) -> DashboardData:
    st.title(title)
    st.caption(caption)
    d = data()
    if not d.ready:
        st.info("No operational database yet. Run `python -m trading_system init`, then a research workflow.")
    return d


def planned(text: str) -> None:
    st.info(f"Planned: {text}", icon=":material/schedule:")


def et_axis(ts: pd.Series) -> pd.Series:
    """Show New York wall-clock time regardless of the viewer's browser timezone."""
    return pd.to_datetime(ts, utc=True).dt.tz_convert("America/New_York").dt.tz_localize(None).dt.tz_localize("UTC")


def candle_chart(df: pd.DataFrame, title: str, overlays: list[str], height: int = 260) -> alt.LayerChart:
    frame = df.copy()
    frame["t"] = et_axis(frame["ts"])
    x = alt.X("t:T", title=None, scale=alt.Scale(type="utc"), axis=alt.Axis(format="%H:%M"))
    color = alt.condition("datum.open <= datum.close", alt.value(UP), alt.value(DOWN))
    base = alt.Chart(frame).encode(x=x)
    wick = base.mark_rule().encode(y=alt.Y("low:Q", scale=alt.Scale(zero=False), title=None), y2="high:Q",
                                   color=color)
    body = base.mark_bar().encode(y="open:Q", y2="close:Q", color=color,
                                  tooltip=["t:T", "open:Q", "high:Q", "low:Q", "close:Q", "volume:Q"])
    layers = [wick, body]
    cols = [c for c in overlays if c in frame.columns and frame[c].notna().any()]
    if cols:
        long = frame[["t"] + cols].melt("t", var_name="series", value_name="value").dropna()
        layers.append(alt.Chart(long).mark_line(strokeWidth=1.2).encode(
            x=x, y="value:Q", color=alt.Color("series:N", legend=alt.Legend(orient="bottom", title=None)),
            strokeDash=alt.condition("indexof(datum.series, 'band') >= 0 || indexof(datum.series, 'upper') >= 0 "
                                     "|| indexof(datum.series, 'lower') >= 0", alt.value([4, 3]), alt.value([1, 0]))))
    return alt.layer(*layers).properties(height=height, title=title)


def findings_frame(findings: list[dict]) -> pd.DataFrame:
    if not findings:
        return pd.DataFrame()
    return pd.DataFrame([{"time": f["analysis_ts"], "agent": f["agent_id"], "symbol": f.get("symbol"),
                          "availability": f["availability"], "direction": f["direction"],
                          "action": f["recommended_action"], "summary": (f.get("summary") or "")[:160],
                          "reason": f.get("unavailable_reason"), "finding_id": f["finding_id"]} for f in findings])


def show_finding(f: dict) -> None:
    st.markdown(f"**Role {f['agent_id']} · {f.get('symbol') or 'market'} · {f['availability']} · "
                f"direction: {f['direction']} · action: {f['recommended_action']}**")
    if f.get("unavailable_reason"):
        st.warning(f["unavailable_reason"])
    if f.get("summary"):
        st.text(f["summary"])
    kinds = {}
    for e in f.get("supporting_evidence", []) + f.get("contradictory_evidence", []):
        kinds.setdefault(e["kind"], []).append(e)
    for kind, items in kinds.items():
        with st.expander(f"{kind.replace('_', ' ')} ({len(items)})"):
            for e in items:
                src = e["sources"][0] if e.get("sources") else None
                when = f" · published {src['published_at']}" if src and src.get("published_at") else ""
                st.markdown(f"- {e['statement']}" + (f" · `{e['metric_key']}`" if e.get("metric_key") else "")
                            + when)
    if f.get("confidence_limitations"):
        st.caption("Limitations: " + " | ".join(f["confidence_limitations"]))
    st.caption(f"analysis {f['analysis_ts']} · data as of {f.get('data_freshness_ts')} · expires "
               f"{f.get('expires_at')} · finding {f['finding_id']}")
