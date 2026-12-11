"""Compare page — side-by-side Semantic Layer vs Raw Text-to-SQL Baseline."""

from __future__ import annotations

from html import escape
from typing import Any

import pandas as pd
import streamlit as st

from frontend.api_client import BackendClientError, LucidAPIClient, render_friendly_error
from frontend.components.sidebar import init_session_defaults
from frontend.components.ui import render_badge, render_empty_state, render_table

init_session_defaults()
client = LucidAPIClient()
provider = st.session_state.get("provider", "gemini")

st.markdown(
    """
    <div style="margin-bottom:22px;">
      <h1 style="font-size:32px; font-weight:600; letter-spacing:-0.025em; margin:0; color:#E6EAF2;">Compare</h1>
      <p style="font-size:15px; color:#94A3B8; margin-top:6px;">
        Evaluate governed semantic compilation side by side against a direct text-to-SQL baseline.
      </p>
    </div>
    """,
    unsafe_allow_html=True,
)

# Shared Question Bar
q_col, rep_col, btn_col = st.columns([3.6, 1.3, 1.3])
with q_col:
    question = st.text_input(
        "Comparison question",
        value=st.session_state.get("compare_question", ""),
        placeholder="Enter a plain-English analytical question to run through both pipelines...",
        label_visibility="collapsed",
    )
with rep_col:
    repeat_3x = st.toggle("Repeat 3×", value=True)
with btn_col:
    run_clicked = st.button("Run both", type="primary", use_container_width=True)

if run_clicked:
    if not question.strip():
        st.warning("Enter an analytical question first.")
    else:
        st.session_state["compare_question"] = question.strip()
        repeat_n = 3 if repeat_3x else 1
        with st.spinner(f"Running both pipelines ({repeat_n}×)..."):
            try:
                res = client.compare(
                    question=question.strip(),
                    repeat=repeat_n,
                    provider=provider,
                    remembered_choices=st.session_state.get("remembered_choices", {}),
                )
                st.session_state["compare_result"] = res
            except BackendClientError as err:
                render_friendly_error(err)

comp: dict[str, Any] | None = st.session_state.get("compare_result")


def _render_compare_column(
    title: str,
    badge_text: str,
    badge_variant: str,
    top_border_css: str,
    header_bg_css: str,
    sys_data: dict[str, Any] | None,
    is_semantic: bool,
) -> None:
    st.markdown(
        f"""
        <div class="lucid-card" style="padding:0; overflow:hidden; margin-bottom:14px;">
          <div style="height:3px; width:100%; background:{top_border_css};"></div>
          <div style="padding:14px 18px; min-height:58px; background:{header_bg_css}; border-bottom:1px solid rgba(38,50,79,0.65); display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:8px;">
            <span style="font-size:15px; font-weight:600; color:{'#E6EAF2' if is_semantic else '#94A3B8'};">{escape(title)}</span>
            {render_badge(badge_text, badge_variant)}
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if sys_data is None:
        render_empty_state(
            "Your results will appear here",
            "Run a question above to compare generated SQL, execution results, and multi-run consistency.",
            icon="◫",
        )
        return

    runs = sys_data.get("runs", [])
    consistent = sys_data.get("consistent", False)
    uniq_res = sys_data.get("unique_result_count", 0)
    uniq_sql = sys_data.get("unique_sql_count", 0)
    clar_needed = sys_data.get("clarification_needed", False)

    # First run output
    first = runs[0] if runs else {}
    if clar_needed:
        st.warning(
            f"**Clarification Triggered:** `{sys_data.get('clarification_term')}` is ambiguous. "
            "Unlike the baseline, the semantic layer refuses to guess."
        )
    elif first.get("valid"):
        cols = first.get("columns", [])
        rows = first.get("rows", [])
        if rows:
            render_table(cols, rows)
        else:
            st.info("Query returned 0 rows.")
    else:
        st.error(f"**Execution Failed:** {first.get('error', 'Invalid SQL')}")

    st.markdown(
        '<div style="font-size:11px; font-weight:500; text-transform:uppercase; letter-spacing:0.06em; color:#64748B; margin:12px 0 6px;">SQL (Run 1)</div>',
        unsafe_allow_html=True,
    )
    if first.get("sql"):
        st.code(first["sql"], language="sql")
    else:
        st.markdown(
            '<div class="font-mono" style="background:#0B1020; border:1px solid rgba(38,50,79,0.65); border-radius:12px; padding:12px; color:#64748B; font-size:12px;">-- No SQL compiled</div>',
            unsafe_allow_html=True,
        )

    # Consistency summary
    if clar_needed:
        cons_badge = render_badge("Clarification Consistent", "ambiguous")
    elif consistent:
        cons_badge = render_badge(f"Consistent ({len(runs)}/{len(runs)} identical)", "validated")
    else:
        cons_badge = render_badge(
            f"Inconsistent ({uniq_res} distinct results / {uniq_sql} SQL variants)",
            "error",
        )

    run_cards = []
    for r in runs:
        if clar_needed:
            status_lbl = "Clarify"
            c_col = "#F59E0B"
        elif r.get("valid"):
            status_lbl = f"{len(r.get('rows', []))} rows"
            c_col = "#34D399" if consistent else "#F59E0B"
        else:
            status_lbl = "Error"
            c_col = "#F87171"

        run_cards.append(
            f'<div style="flex:1; min-width:0; background:#121A2E; border:1px solid rgba(38,50,79,0.65); border-radius:9px; padding:8px 10px; display:flex; align-items:center; justify-content:space-between; gap:6px;">'
            f'  <span class="font-mono" style="font-size:11px; color:#64748B; white-space:nowrap;">Run {r["run_index"]}</span>'
            f'  <span class="font-mono" style="font-size:12px; color:{c_col}; white-space:nowrap;">{escape(status_lbl)}</span>'
            f'</div>'
        )

    st.markdown(
        f"""
        <div class="lucid-card" style="background:rgba(26,36,64,0.45); padding:14px; margin-top:10px;">
          <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; margin-bottom:10px;">
            <span style="font-size:12px; font-weight:600; color:#94A3B8;">Consistency</span>
            {cons_badge}
          </div>
          <div style="display:flex; flex-wrap:wrap; gap:8px;">
            {"".join(run_cards)}
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


left_col, right_col = st.columns(2, gap="large")
with left_col:
    _render_compare_column(
        title="Semantic Layer",
        badge_text="Governed",
        badge_variant="validated",
        top_border_css="linear-gradient(135deg, #22D3EE 0%, #3B82F6 100%)",
        header_bg_css="rgba(34, 211, 238, 0.12)",
        sys_data=comp.get("semantic_layer") if comp else None,
        is_semantic=True,
    )

with right_col:
    _render_compare_column(
        title="Direct Text-to-SQL Baseline",
        badge_text="Unconstrained",
        badge_variant="neutral",
        top_border_css="#384A73",
        header_bg_css="rgba(26, 36, 64, 0.45)",
        sys_data=comp.get("baseline") if comp else None,
        is_semantic=False,
    )
