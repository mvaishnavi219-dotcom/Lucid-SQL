"""Ask page — natural-language analytics with live pipeline, clarification, and auto-charts."""

from __future__ import annotations

from html import escape
from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

from frontend.api_client import BackendClientError, LucidAPIClient, render_friendly_error
from frontend.components.sidebar import init_session_defaults
from frontend.components.ui import (
    logo_svg,
    render_badge,
    render_empty_state,
    render_pipeline_indicator,
    render_table,
)

init_session_defaults()
client = LucidAPIClient()
provider = st.session_state.get("provider", "gemini")

# Top subtle workspace bar
bar_left, bar_right = st.columns([3.4, 1.3])
with bar_left:
    st.markdown(
        f"""
        <div style="display:flex; align-items:center; gap:8px; font-size:12px; color:#64748B; margin-bottom:10px;">
          <span style="width:7px; height:7px; border-radius:999px; background:#34D399;"></span>
          <span>Governed semantic compiler</span>
          <span>·</span>
          <span class="font-mono" style="color:#94A3B8;">{escape(provider.upper())}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
with bar_right:
    if st.session_state.get("ask_history"):
        if st.button("Clear conversation", use_container_width=True):
            st.session_state["ask_history"] = []
            st.rerun()


def _submit_question(question_text: str) -> None:
    clean_q = question_text.strip()
    if not clean_q:
        return

    pipeline_slot = st.empty()
    initial_steps = [
        {"id": "understanding", "label": "Understanding", "status": "completed"},
        {"id": "mapping", "label": "Mapping", "status": "waiting"},
        {"id": "compiling", "label": "Compiling", "status": "skipped"},
        {"id": "validating", "label": "Validating", "status": "skipped"},
        {"id": "running", "label": "Running", "status": "skipped"},
    ]
    with pipeline_slot:
        render_pipeline_indicator(initial_steps)

    try:
        resp = client.ask(
            question=clean_q,
            provider=provider,
            remembered_choices=st.session_state.get("remembered_choices", {}),
        )
        pipeline_slot.empty()
        st.session_state["ask_history"].append({"question": clean_q, "response": resp})
        st.rerun()
    except BackendClientError as err:
        pipeline_slot.empty()
        render_friendly_error(err)


def _render_auto_chart(columns: list[str], rows: list[list[Any]], defs: dict[str, Any]) -> None:
    if not rows or not columns:
        render_empty_state(
            "No rows returned",
            "The query executed cleanly but returned zero rows for this filter combination.",
            icon="∅",
        )
        return

    df = pd.DataFrame(rows, columns=columns)
    metric_cols = [c for c in columns if c in defs.get("metrics", {})]
    dim_cols = [c for c in columns if c not in metric_cols]

    if not metric_cols:
        # Fallback numeric column detection
        metric_cols = [c for c in columns if pd.api.types.is_numeric_dtype(df[c])]
        dim_cols = [c for c in columns if c not in metric_cols]

    if not dim_cols or not metric_cols:
        # Scalar summary card when query returns a single aggregate row without grouping
        cols = st.columns(min(len(columns), 4))
        for idx, col_name in enumerate(columns[:4]):
            val = rows[0][idx]
            fmt = defs.get("metrics", {}).get(col_name, {}).get("format", "float")
            if isinstance(val, (int, float)):
                if fmt == "currency":
                    disp = f"${val:,.2f}"
                elif fmt == "integer":
                    disp = f"{int(round(val)):,}"
                else:
                    disp = f"{val:,.2f}"
            else:
                disp = str(val)
            with cols[idx]:
                st.markdown(
                    f"""
                    <div class="lucid-card" style="text-align:center;">
                      <div style="font-size:12px; color:#94A3B8; text-transform:uppercase; letter-spacing:0.06em;">{escape(col_name)}</div>
                      <div class="font-mono" style="font-size:28px; font-weight:600; color:#22D3EE; margin-top:8px;">{escape(disp)}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        return

    x_col = dim_cols[0]
    y_col = metric_cols[0]
    time_like = x_col in {"time_period", "order_date", "refund_date", "customer_created_at"}
    color_col = dim_cols[1] if len(dim_cols) > 1 else None

    palette = ["#22D3EE", "#3B82F6", "#34D399", "#A78BFA", "#38BDF8"]
    if time_like:
        fig = px.line(
            df,
            x=x_col,
            y=y_col,
            color=color_col,
            markers=True,
            color_discrete_sequence=palette,
        )
        fig.update_traces(line=dict(width=2.5), marker=dict(size=7))
    else:
        fig = px.bar(
            df,
            x=x_col,
            y=y_col,
            color=color_col,
            barmode="group",
            color_discrete_sequence=palette,
        )

    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(26,36,64,0.35)",
        font=dict(family="Inter, sans-serif", color="#E6EAF2", size=12),
        xaxis=dict(gridcolor="rgba(38,50,79,0.45)", linecolor="rgba(38,50,79,0.75)"),
        yaxis=dict(gridcolor="rgba(38,50,79,0.45)", linecolor="rgba(38,50,79,0.75)"),
        margin=dict(l=24, r=24, t=24, b=24),
        height=340,
        legend=dict(bgcolor="rgba(0,0,0,0)"),
    )
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})


def _render_answer_card(turn_idx: int, resp: dict[str, Any]) -> None:
    fan_badge = (
        render_badge("Fan-out protected", "neutral")
        if resp.get("fan_out_protected")
        else ""
    )
    validated_badge = render_badge("Validated", "validated")
    exec_ms = resp.get("execution_ms", 0)
    row_cnt = resp.get("row_count", 0)

    header_html = (
        '<div class="lucid-card lucid-reveal" style="padding:18px 20px 14px; margin-bottom:8px;">'
        '<div style="display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:10px;">'
        '<div style="display:flex; align-items:center; gap:10px;">'
        '<span style="font-size:15px; font-weight:600; color:#E6EAF2;">Result</span>'
        f"{validated_badge}{fan_badge}"
        "</div>"
        '<div class="font-mono" style="font-size:12px; color:#64748B;">'
        f"Semantic Layer · Deterministic · {row_cnt} rows · {exec_ms} ms"
        "</div>"
        "</div>"
        "</div>"
    )
    st.markdown(header_html, unsafe_allow_html=True)

    tab_table, tab_chart, tab_sql, tab_def = st.tabs(
        ["Result Table", "Chart", "SQL", "Definition"]
    )
    columns = resp.get("columns", [])
    rows = resp.get("rows", [])
    defs = resp.get("definitions_used", {})

    with tab_table:
        if rows:
            render_table(columns, rows)
        else:
            render_empty_state(
                "No rows returned",
                "The validated SQL executed cleanly with 0 matching rows.",
                icon="∅",
            )

    with tab_chart:
        _render_auto_chart(columns, rows, defs)

    with tab_sql:
        st.markdown(
            f"""
            <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:8px;">
              <span class="font-mono" style="font-size:12px; color:#94A3B8;">Compiled DuckDB SQL</span>
              {render_badge("Validated", "validated")}
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.code(resp.get("sql", ""), language="sql")

    with tab_def:
        st.markdown(
            """
            <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:12px;">
              <span style="font-size:14px; font-weight:600; color:#E6EAF2;">How this was calculated</span>
              <span style="font-size:12px; color:#64748B;">Governed lineage</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        metrics_def = defs.get("metrics", {})
        dims_def = defs.get("dimensions", {})
        joins_def = defs.get("joins", [])
        filters_def = defs.get("filters", [])
        t_grain = defs.get("time_grain")
        t_range = defs.get("time_range")

        c1, c2 = st.columns(2)
        with c1:
            m_lines = "".join(
                f'<div style="margin-top:6px;"><span class="font-mono" style="color:#E6EAF2; font-size:12px;">{escape(k)}</span>'
                f'<div class="font-mono" style="color:#22D3EE; font-size:11px; margin-top:2px;">{escape(v.get("sql", ""))}</div></div>'
                for k, v in metrics_def.items()
            ) or '<div style="color:#64748B; font-size:12px;">None</div>'
            st.markdown(
                f'<div class="lucid-card" style="background:rgba(26,36,64,0.45); margin-bottom:12px;">'
                f'<div style="font-size:13px; font-weight:600; color:#E6EAF2;">◈ Metrics</div>{m_lines}</div>',
                unsafe_allow_html=True,
            )

            j_lines = "".join(
                f'<div class="font-mono" style="color:#94A3B8; font-size:12px; margin-top:4px;">{escape(j)}</div>'
                for j in joins_def
            ) or '<div style="color:#64748B; font-size:12px; margin-top:4px;">Single entity (no joins required)</div>'
            st.markdown(
                f'<div class="lucid-card" style="background:rgba(26,36,64,0.45);">'
                f'<div style="font-size:13px; font-weight:600; color:#E6EAF2;">⑂ Join Path</div>{j_lines}</div>',
                unsafe_allow_html=True,
            )

        with c2:
            d_lines = "".join(
                f'<div style="margin-top:6px;"><span class="font-mono" style="color:#E6EAF2; font-size:12px;">{escape(k)}</span>'
                f'<span style="color:#64748B; font-size:11px;"> ({escape(v.get("entity", ""))}.{escape(v.get("column", ""))})</span></div>'
                for k, v in dims_def.items()
            )
            if t_grain:
                d_lines += f'<div style="margin-top:6px;" class="font-mono"><span style="color:#22D3EE; font-size:12px;">time_grain: {escape(str(t_grain))}</span></div>'
            if not d_lines:
                d_lines = '<div style="color:#64748B; font-size:12px; margin-top:4px;">Aggregate total (no grouping)</div>'
            st.markdown(
                f'<div class="lucid-card" style="background:rgba(26,36,64,0.45); margin-bottom:12px;">'
                f'<div style="font-size:13px; font-weight:600; color:#E6EAF2;">▤ Dimensions</div>{d_lines}</div>',
                unsafe_allow_html=True,
            )

            f_lines = "".join(
                f'<div class="font-mono" style="color:#94A3B8; font-size:12px; margin-top:4px;">'
                f'{escape(str(f.get("dimension")))} {escape(str(f.get("operator")))} {escape(str(f.get("value")))}</div>'
                for f in filters_def
            )
            if t_range:
                f_lines += f'<div class="font-mono" style="color:#94A3B8; font-size:12px; margin-top:4px;">time_range: {escape(str(t_range))}</div>'
            if not f_lines:
                f_lines = '<div style="color:#64748B; font-size:12px; margin-top:4px;">No filters applied</div>'
            st.markdown(
                f'<div class="lucid-card" style="background:rgba(26,36,64,0.45);">'
                f'<div style="font-size:13px; font-weight:600; color:#E6EAF2;">⧩ Filters</div>{f_lines}</div>',
                unsafe_allow_html=True,
            )


def _render_clarification_card(turn_idx: int, question: str, resp: dict[str, Any]) -> None:
    term = resp.get("term", "")
    reason = resp.get("reason", "")
    options = resp.get("options", [])

    st.markdown(
        f"""
        <div class="lucid-clarification-shell lucid-reveal" style="margin-bottom:12px;">
          <div style="display:flex; flex-wrap:wrap; align-items:flex-start; justify-content:space-between; gap:12px;">
            <div style="display:flex; align-items:flex-start; gap:12px;">
              <div style="width:36px; height:36px; border-radius:11px; background:rgba(245,158,11,0.11); border:1px solid rgba(245,158,11,0.34); color:#F59E0B; display:flex; align-items:center; justify-content:center; font-size:18px; font-weight:600; flex-shrink:0;">?</div>
              <div>
                <div style="font-size:18px; font-weight:600; color:#E6EAF2;">This could mean a few things</div>
                <div style="font-size:14px; color:#94A3B8; margin-top:2px;">
                  Choose the governed definition you intend for <span class="font-mono" style="color:#F59E0B;">{escape(term)}</span> so compilation stays exact.
                </div>
                <div style="font-size:12px; color:#64748B; margin-top:4px;">{escape(reason)}</div>
              </div>
            </div>
            {render_badge("Clarification needed", "ambiguous")}
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not options:
        return

    opt_cols = st.columns(min(len(options), 3))
    for i, opt in enumerate(options):
        with opt_cols[i % min(len(options), 3)]:
            formula_html = (
                f'<div class="font-mono" style="font-size:11px; color:#67E8F9; background:#0B1020; border:1px solid rgba(38,50,79,0.65); border-radius:8px; padding:6px 8px; margin-top:8px; overflow-x:auto; white-space:nowrap;">{escape(opt["formula"])}</div>'
                if opt.get("formula")
                else ""
            )
            card_html = (
                '<div class="lucid-card" style="padding:14px; min-height:145px; margin-bottom:8px; background:#1A2440;">'
                '<div style="display:flex; align-items:center; justify-content:space-between; gap:8px;">'
                f'<span style="font-size:14px; font-weight:600; color:#E6EAF2;">{escape(opt["label"])}</span>'
                f'<span class="font-mono" style="font-size:11px; color:#F59E0B; background:rgba(245,158,11,0.11); border:1px solid rgba(245,158,11,0.34); padding:2px 7px; border-radius:6px;">{escape(opt["kind"])}</span>'
                "</div>"
                f'<div style="font-size:12px; color:#94A3B8; margin-top:8px; line-height:1.45;">{escape(opt["description"])}</div>'
                f"{formula_html}"
                "</div>"
            )
            st.markdown(card_html, unsafe_allow_html=True)

    label_map = {f"{opt['label']} ({opt['kind']})": opt["id"] for opt in options}
    sel_col, rem_col, btn_col = st.columns([2.2, 1.3, 1.6])
    with sel_col:
        chosen_label = st.selectbox(
            "Select governed definition",
            options=list(label_map.keys()),
            key=f"clar_sel_{turn_idx}",
            label_visibility="collapsed",
        )
    with rem_col:
        remember = st.checkbox("Remember my choice", key=f"clar_rem_{turn_idx}")
    with btn_col:
        if st.button("Continue with selection", type="primary", key=f"clar_btn_{turn_idx}", use_container_width=True):
            chosen_id = label_map[chosen_label]
            if remember:
                st.session_state["remembered_choices"][term] = chosen_id
            try:
                resolved = client.clarify(
                    question=question,
                    term=term,
                    chosen_option=chosen_id,
                    remember=remember,
                    provider=provider,
                    remembered_choices=st.session_state.get("remembered_choices", {}),
                )
                st.session_state["ask_history"][turn_idx] = {
                    "question": question,
                    "response": resolved,
                }
                st.rerun()
            except BackendClientError as err:
                render_friendly_error(err)


# Welcome Hero when conversation is empty
history = st.session_state.get("ask_history", [])
if not history:
    st.markdown(
        f"""
        <div style="text-align:center; padding:36px 12px 24px; max-width:740px; margin:0 auto;">
          <div style="width:64px; height:64px; margin:0 auto 22px; border-radius:20px; background:#121A2E; border:1px solid rgba(38,50,79,0.95); box-shadow:0 0 42px -12px rgba(34,211,238,0.28); display:flex; align-items:center; justify-content:center;">
            {logo_svg(38, glow=True)}
          </div>
          <h1 style="font-size:38px; font-weight:600; letter-spacing:-0.03em; line-height:1.12; margin:0; color:#E6EAF2;">
            What would you like to know?
          </h1>
          <p style="margin:14px auto 0; font-size:15px; color:#94A3B8; line-height:1.55; max-width:580px;">
            Answers are built strictly from governed definitions in your semantic layer. Ambiguous
            terms trigger a clarification before deterministic SQL is compiled and validated.
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    try:
        examples = client.examples()
    except BackendClientError as err:
        examples = []
        render_friendly_error(err)

    if examples:
        st.markdown(
            '<div style="text-align:center; font-size:12px; color:#64748B; margin:8px 0 12px;">Try a governed example</div>',
            unsafe_allow_html=True,
        )
        chip_cols = st.columns(2)
        for idx, ex in enumerate(examples):
            with chip_cols[idx % 2]:
                if st.button(
                    f"✦ {ex['question']}",
                    key=f"ex_chip_{idx}",
                    use_container_width=True,
                    help=ex.get("description", ""),
                ):
                    _submit_question(ex["question"])
else:
    # Render conversation turns
    for idx, turn in enumerate(history):
        q_text = turn["question"]
        resp = turn["response"]

        st.markdown(
            f"""
            <div style="display:flex; justify-content:flex-end; margin:16px 0 10px;">
              <div style="background:#1A2440; border:1px solid rgba(34,211,238,0.28); color:#E6EAF2; padding:10px 16px; border-radius:14px 14px 4px 14px; max-width:78%; font-size:14px;">
                {escape(q_text)}
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Show pipeline progress on the latest turn
        if idx == len(history) - 1 and resp.get("pipeline_steps"):
            render_pipeline_indicator(resp["pipeline_steps"])

        if resp.get("type") == "clarification":
            _render_clarification_card(idx, q_text, resp)
        else:
            _render_answer_card(idx, resp)

# Pinned bottom chat input
user_prompt = st.chat_input("Ask a question in plain English...")
if user_prompt:
    _submit_question(user_prompt)
