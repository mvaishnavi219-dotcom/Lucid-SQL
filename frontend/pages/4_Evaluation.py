"""Evaluation page — benchmark KPIs, difficulty charts, and filterable test case results."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from frontend.api_client import BackendClientError, LucidAPIClient, render_friendly_error
from frontend.components.sidebar import init_session_defaults
from frontend.components.ui import render_empty_state, render_kpi_card, render_table

init_session_defaults()
client = LucidAPIClient()
provider = st.session_state.get("provider", "gemini")

hdr_left, hdr_right = st.columns([2.9, 1.9])
with hdr_left:
    st.markdown(
        """
        <div style="margin-bottom:16px;">
          <h1 style="font-size:32px; font-weight:600; letter-spacing:-0.025em; margin:0; color:#E6EAF2;">Evaluation</h1>
          <p style="font-size:15px; color:#94A3B8; margin-top:6px;">
            Measure execution accuracy, determinism, SQL validity, and ambiguity handling across test suites.
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )
with hdr_right:
    suite_mode = st.selectbox(
        "Suite Scope",
        options=["Quick Sample (8 stratified)", "Full Suite (64 questions)"],
        label_visibility="collapsed",
    )
    run_eval_btn = st.button("Run Evaluation", type="primary", use_container_width=True)

if run_eval_btn:
    max_q = None if suite_mode.startswith("Full") else 8
    with st.spinner("Running benchmark evaluation against DuckDB (this may take a few minutes)..."):
        try:
            report = client.evaluate(provider=provider, max_questions=max_q, run_baseline=True)
            st.session_state["eval_report"] = report
            st.success(f"Evaluation completed across {report.get('total_questions', 0)} questions.")
        except BackendClientError as err:
            render_friendly_error(err)

if "eval_report" not in st.session_state:
    try:
        latest = client.latest_evaluation()
        if latest.get("has_results") and latest.get("report"):
            st.session_state["eval_report"] = latest["report"]
    except BackendClientError:
        pass

report: dict[str, Any] | None = st.session_state.get("eval_report")

# KPI Card Row
if not report:
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Execution Accuracy", "—", "Run an evaluation to see results", delay_ms=0)
    with k2:
        render_kpi_card("Consistency", "—", "Repeated-run stability", delay_ms=60)
    with k3:
        render_kpi_card("Invalid SQL Rate", "—", "Compiler rejection ratio", delay_ms=120)
    with k4:
        render_kpi_card("Ambiguity Handling", "—", "Clarification precision", delay_ms=180)

    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)
        render_empty_state(
            "Accuracy by difficulty",
            "Run an evaluation to see grouped comparison across easy, medium, hard, and ambiguous tiers.",
            icon="▥",
        )
    with c2:
        st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)
        render_empty_state(
            "Semantic vs Baseline Comparison",
            "Run an evaluation to compare accuracy, consistency, invalid SQL rate, and ambiguity handling.",
            icon="◈",
        )

    st.markdown("<div style='height:16px;'></div>", unsafe_allow_html=True)
    render_empty_state(
        "Test Cases",
        "Run an evaluation to inspect case-by-case SQL and results.",
        icon="☰",
    )
    st.stop()

sem = report["semantic_layer"]
base = report["baseline"]

k1, k2, k3, k4 = st.columns(4)
with k1:
    render_kpi_card(
        "Execution Accuracy",
        f"{sem['execution_accuracy']}%",
        f"Baseline: {base['execution_accuracy']}%",
        delay_ms=0,
        accent="#22D3EE",
    )
with k2:
    render_kpi_card(
        "Consistency",
        f"{sem['consistency']}%",
        f"Baseline: {base['consistency']}%",
        delay_ms=60,
        accent="#34D399",
    )
with k3:
    render_kpi_card(
        "Invalid SQL Rate",
        f"{sem['invalid_sql_rate']}%",
        f"Baseline: {base['invalid_sql_rate']}%",
        delay_ms=120,
        accent="#E6EAF2",
    )
with k4:
    render_kpi_card(
        "Ambiguity Handling",
        f"{sem['ambiguity_handling_rate']}%",
        f"Baseline: {base['ambiguity_handling_rate']}%",
        delay_ms=180,
        accent="#F59E0B",
    )

st.markdown("<div style='height:18px;'></div>", unsafe_allow_html=True)

# Charts row
chart_left, chart_right = st.columns(2, gap="large")
by_diff = report.get("by_difficulty", {})
tiers = ["easy", "medium", "hard", "ambiguous"]
sem_tier_vals = [by_diff.get(t, {}).get("semantic_accuracy", 0.0) for t in tiers]
base_tier_vals = [by_diff.get(t, {}).get("baseline_accuracy", 0.0) for t in tiers]

with chart_left:
    fig1 = go.Figure(
        data=[
            go.Bar(name="Semantic Layer", x=[t.title() for t in tiers], y=sem_tier_vals, marker_color="#22D3EE"),
            go.Bar(name="Baseline", x=[t.title() for t in tiers], y=base_tier_vals, marker_color="#475569"),
        ]
    )
    fig1.update_layout(
        title=dict(text="Accuracy by difficulty (%)", font=dict(size=15, color="#E6EAF2"), x=0.02, y=0.96, yanchor="top"),
        barmode="group",
        paper_bgcolor="#121A2E",
        plot_bgcolor="rgba(26,36,64,0.35)",
        font=dict(family="Inter, sans-serif", color="#94A3B8"),
        yaxis=dict(range=[0, 105], gridcolor="rgba(38,50,79,0.45)"),
        xaxis=dict(gridcolor="rgba(38,50,79,0.2)"),
        margin=dict(l=30, r=20, t=76, b=32),
        height=340,
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0.0),
    )
    st.plotly_chart(fig1, use_container_width=True, config={"displayModeBar": False})

with chart_right:
    metrics_labels = ["Execution Accuracy", "Consistency", "Valid SQL Rate", "Ambiguity Handling"]
    sem_comp = [
        sem["execution_accuracy"],
        sem["consistency"],
        round(100.0 - sem["invalid_sql_rate"], 1),
        sem["ambiguity_handling_rate"],
    ]
    base_comp = [
        base["execution_accuracy"],
        base["consistency"],
        round(100.0 - base["invalid_sql_rate"], 1),
        base["ambiguity_handling_rate"],
    ]
    fig2 = go.Figure(
        data=[
            go.Bar(name="Semantic Layer", x=metrics_labels, y=sem_comp, marker_color="#3B82F6"),
            go.Bar(name="Baseline", x=metrics_labels, y=base_comp, marker_color="#475569"),
        ]
    )
    fig2.update_layout(
        title=dict(text="Semantic vs Baseline Comparison (%)", font=dict(size=15, color="#E6EAF2"), x=0.02, y=0.96, yanchor="top"),
        barmode="group",
        paper_bgcolor="#121A2E",
        plot_bgcolor="rgba(26,36,64,0.35)",
        font=dict(family="Inter, sans-serif", color="#94A3B8"),
        yaxis=dict(range=[0, 105], gridcolor="rgba(38,50,79,0.45)"),
        margin=dict(l=30, r=20, t=76, b=32),
        height=340,
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0.0),
    )
    st.plotly_chart(fig2, use_container_width=True, config={"displayModeBar": False})

# Filterable results table
st.markdown(
    """
    <div style="margin:12px 0 10px;">
      <h2 style="font-size:18px; font-weight:600; margin:0; color:#E6EAF2;">Test Cases</h2>
      <p style="font-size:12px; color:#64748B; margin-top:2px;">Case-by-case comparison between governed compilation and baseline output</p>
    </div>
    """,
    unsafe_allow_html=True,
)

f1, f2 = st.columns(2)
with f1:
    diff_filter = st.multiselect(
        "Filter difficulty",
        options=["easy", "medium", "hard", "ambiguous"],
        default=["easy", "medium", "hard", "ambiguous"],
    )
with f2:
    outcome_filter = st.selectbox(
        "Filter outcome",
        options=["All cases", "Semantic passed", "Semantic failed", "Baseline failed"],
    )

rows_data = []
for r in report.get("results", []):
    if r["difficulty"] not in diff_filter:
        continue
    sem_ok = r["semantic"]["correct"]
    base_ok = r["baseline"]["correct"]
    if outcome_filter == "Semantic passed" and not sem_ok:
        continue
    if outcome_filter == "Semantic failed" and sem_ok:
        continue
    if outcome_filter == "Baseline failed" and base_ok:
        continue

    rows_data.append(
        [
            r["id"],
            r["difficulty"].title(),
            r["question"],
            "✓ Pass" if sem_ok else "✕ Fail",
            "✓ Pass" if base_ok else ("✕ Invalid SQL" if not r["baseline"]["valid"] else "✕ Wrong"),
            r["semantic"]["status"],
        ]
    )

if rows_data:
    render_table(
        ["ID", "Difficulty", "Question", "Semantic", "Baseline", "Status"],
        rows_data,
    )
else:
    render_empty_state("No matching test cases", "Adjust your difficulty or outcome filters.", icon="☰")
