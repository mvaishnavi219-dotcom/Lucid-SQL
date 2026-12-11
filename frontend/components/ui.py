"""HTML/CSS UI primitives translating design_reference components into Streamlit."""

from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Any, Literal

import streamlit as st
import streamlit.components.v1 as components

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
STYLES_PATH = Path(__file__).resolve().parent.parent / "styles" / "theme.css"


def inject_theme() -> None:
    """Inject the Lucid SQL dark theme CSS on the current Streamlit page."""
    css = STYLES_PATH.read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def render_intro_splash_once() -> None:
    """Display the 3.5s intro splash once per browser session unless skipped or replayed."""
    if st.session_state.get("intro_played", False):
        return
    intro_html = (ASSETS_DIR / "intro.html").read_text(encoding="utf-8")
    components.html(intro_html, height=820, scrolling=False)
    st.session_state["intro_played"] = True


def logo_svg(size: int = 30, glow: bool = False) -> str:
    """Return inline SVG markup for the Lucid SQL hexagon semantic mark."""
    filter_css = "filter: drop-shadow(0 0 12px rgba(34, 211, 238, 0.35));" if glow else ""
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 40 40" fill="none" '
        f'style="{filter_css} flex-shrink:0;" aria-hidden="true">'
        '<defs>'
        '<linearGradient id="lgrad" x1="4" y1="4" x2="36" y2="36" gradientUnits="userSpaceOnUse">'
        '<stop offset="0%" stop-color="#22D3EE"/><stop offset="100%" stop-color="#3B82F6"/>'
        '</linearGradient>'
        '<linearGradient id="lnode" x1="12" y1="8" x2="28" y2="32" gradientUnits="userSpaceOnUse">'
        '<stop offset="0%" stop-color="#67E8F9"/><stop offset="100%" stop-color="#3B82F6"/>'
        '</linearGradient>'
        '</defs>'
        '<path d="M20 3.5L34 11.5V28.5L20 36.5L6 28.5V11.5L20 3.5Z" stroke="url(#lgrad)" stroke-width="1.75" stroke-linejoin="round" fill="rgba(34, 211, 238, 0.06)"/>'
        '<path d="M20 11L28.5 16V25L20 30L11.5 25V16L20 11Z" stroke="url(#lgrad)" stroke-width="1.25" stroke-opacity="0.55" stroke-linejoin="round"/>'
        '<path d="M20 11V20.5M20 20.5L28.5 25M20 20.5L11.5 25" stroke="url(#lgrad)" stroke-width="1.6" stroke-linecap="round"/>'
        '<circle cx="20" cy="20.5" r="3" fill="url(#lnode)"/>'
        '<circle cx="20" cy="11" r="2" fill="#22D3EE"/>'
        '<circle cx="28.5" cy="25" r="2" fill="#3B82F6"/>'
        '<circle cx="11.5" cy="25" r="2" fill="#22D3EE"/>'
        '</svg>'
    )


def render_badge(
    text: str,
    variant: Literal["validated", "ambiguous", "error", "neutral"] = "neutral",
) -> str:
    """Return HTML for a status badge pill."""
    icons = {
        "validated": "✓",
        "ambiguous": "⚠",
        "error": "✕",
        "neutral": "•",
    }
    return (
        f'<span class="lucid-badge lucid-badge-{variant}">'
        f'<span>{icons[variant]}</span><span>{escape(text)}</span>'
        f"</span>"
    )


def render_kpi_card(
    label: str,
    value: str = "—",
    caption: str = "Awaiting evaluation",
    delay_ms: int = 0,
    accent: str | None = None,
) -> None:
    """Render a KPI card matching Primitives.tsx KpiCard with uniform alignment."""
    val_color = accent or "#E6EAF2"
    html = f"""
    <div class="lucid-card lucid-card-interactive lucid-reveal" style="animation-delay:{delay_ms}ms; min-height:152px; display:flex; flex-direction:column; justify-content:space-between;">
      <div style="display:flex; align-items:flex-start; justify-content:space-between; gap:8px; min-height:36px;">
        <span style="font-size:13px; font-weight:500; color:#94A3B8; line-height:1.3;">{escape(label)}</span>
        <span style="width:28px; height:28px; min-width:28px; border-radius:9px; background:#1A2440; border:1px solid rgba(38,50,79,0.65); display:inline-flex; align-items:center; justify-content:center; color:#22D3EE; font-size:13px; flex-shrink:0;">◈</span>
      </div>
      <div>
        <div class="font-mono" style="font-size:28px; font-weight:600; letter-spacing:-0.03em; line-height:1.1; white-space:nowrap; color:{val_color};">{escape(value)}</div>
        <div style="font-size:12px; color:#64748B; margin-top:8px; line-height:1.3;">{escape(caption)}</div>
      </div>
    </div>
    """
    st.markdown(html, unsafe_allow_html=True)


def render_empty_state(title: str, description: str, icon: str = "◇") -> None:
    """Render a dashed empty-state card matching EmptyStateBlock."""
    html = f"""
    <div class="lucid-empty-state lucid-reveal">
      <div style="width:40px; height:40px; margin:0 auto 12px; border-radius:12px; background:#121A2E; border:1px solid rgba(38,50,79,0.75); display:flex; align-items:center; justify-content:center; color:#64748B; font-size:18px;">
        {escape(icon)}
      </div>
      <div style="font-size:14px; font-weight:500; color:#94A3B8;">{escape(title)}</div>
      <div style="font-size:12px; color:#64748B; max-width:420px; margin:6px auto 0; line-height:1.5;">{escape(description)}</div>
    </div>
    """
    st.markdown(html, unsafe_allow_html=True)


def render_table(
    columns: list[str],
    rows: list[list[Any]],
    max_rows: int = 200,
) -> None:
    """Render a crisp dark-themed HTML data table matching AnswerCard.tsx without canvas clipping."""
    if not columns or not rows:
        return

    display_rows = rows[:max_rows]
    is_num_col: list[bool] = []
    for c_idx in range(len(columns)):
        sample = next((r[c_idx] for r in display_rows if r[c_idx] is not None), None)
        is_num_col.append(isinstance(sample, (int, float)) and not isinstance(sample, bool))

    ths = "".join(
        f'<th class="{"num" if is_num_col[i] else ""}">{escape(str(col))}</th>'
        for i, col in enumerate(columns)
    )

    body_trs: list[str] = []
    for row in display_rows:
        tds: list[str] = []
        for i, cell in enumerate(row):
            if cell is None:
                text = "—"
            elif isinstance(cell, float):
                text = f"{cell:,.2f}"
            elif isinstance(cell, int) and not isinstance(cell, bool):
                text = f"{cell:,}"
            else:
                text = str(cell)
            cls = ' class="num"' if is_num_col[i] else ""
            tds.append(f"<td{cls}>{escape(text)}</td>")
        body_trs.append(f"<tr>{''.join(tds)}</tr>")

    footer_note = ""
    if len(rows) > max_rows:
        footer_note = f'<div style="padding:8px 14px; font-size:11px; color:#64748B; border-top:1px solid rgba(38,50,79,0.5);">Showing first {max_rows} of {len(rows)} rows</div>'

    html = (
        '<div class="lucid-table-wrap">'
        '<table class="lucid-table">'
        f"<thead><tr>{ths}</tr></thead>"
        f"<tbody>{''.join(body_trs)}</tbody>"
        "</table>"
        f"{footer_note}"
        "</div>"
    )
    st.markdown(html, unsafe_allow_html=True)


def render_pipeline_indicator(steps: list[dict[str, Any]]) -> None:
    """Render the 5-step horizontal pipeline rail on a single clean row."""
    parts: list[str] = []
    for idx, step in enumerate(steps):
        status = step.get("status", "skipped")
        label = step.get("label", "")
        is_done = status == "completed"
        is_wait = status == "waiting"
        is_err = status == "error"

        if is_done:
            box_bg = "rgba(34, 211, 238, 0.12)"
            box_border = "rgba(34, 211, 238, 0.34)"
            box_color = "#22D3EE"
            glyph = "✓"
            sub = "Verified"
        elif is_wait:
            box_bg = "rgba(245, 158, 11, 0.12)"
            box_border = "rgba(245, 158, 11, 0.38)"
            box_color = "#F59E0B"
            glyph = "?"
            sub = "Clarifying"
        elif is_err:
            box_bg = "rgba(248, 113, 113, 0.12)"
            box_border = "rgba(248, 113, 113, 0.35)"
            box_color = "#F87171"
            glyph = "!"
            sub = "Stopped"
        else:
            box_bg = "#1A2440"
            box_border = "rgba(38, 50, 79, 0.65)"
            box_color = "#64748B"
            glyph = str(idx + 1)
            sub = "Pending"

        pulse = "lucid-pulse" if is_wait else ""
        text_color = "#E6EAF2" if (is_done or is_wait) else "#64748B"
        parts.append(
            f'<div style="display:flex; align-items:center; gap:8px; flex-shrink:0;">'
            f'  <span class="{pulse}" style="width:28px; height:28px; border-radius:9px; background:{box_bg}; border:1px solid {box_border}; color:{box_color}; display:inline-flex; align-items:center; justify-content:center; font-size:12px; font-weight:600; flex-shrink:0;">{glyph}</span>'
            f'  <div>'
            f'    <div style="font-size:12px; font-weight:500; color:{text_color}; white-space:nowrap;">{escape(label)}</div>'
            f'    <div class="font-mono" style="font-size:10px; color:#64748B; white-space:nowrap;">{sub}</div>'
            f'  </div>'
            f'</div>'
        )
        if idx < len(steps) - 1:
            line_fill = "linear-gradient(135deg, #22D3EE 0%, #3B82F6 100%)" if is_done else "rgba(38, 50, 79, 0.65)"
            parts.append(
                f'<div style="flex:1; height:2px; background:{line_fill}; border-radius:999px; margin:0 6px; min-width:10px;"></div>'
            )

    completed_n = sum(1 for s in steps if s.get("status") == "completed")
    dot_color = "#34D399" if completed_n == len(steps) else "#F59E0B" if any(s.get("status") == "waiting" for s in steps) else "#22D3EE"
    html = f"""
    <div class="lucid-card lucid-reveal" style="padding:16px 18px; margin-bottom:14px;">
      <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:12px;">
        <div style="display:flex; align-items:center; gap:8px;">
          <span style="width:8px; height:8px; border-radius:999px; background:{dot_color};"></span>
          <span style="font-size:13px; font-weight:500; color:#E6EAF2;">Deterministic compilation pipeline</span>
        </div>
        <span class="font-mono" style="font-size:12px; color:#64748B;">{completed_n} / {len(steps)} complete</span>
      </div>
      <div style="display:flex; align-items:center; justify-content:space-between; gap:4px; overflow-x:auto;">
        {"".join(parts)}
      </div>
    </div>
    """
    st.markdown(html, unsafe_allow_html=True)


def render_definition_card(
    kind: str,
    name: str,
    description: str,
    formula: str,
    tags: list[str] | None = None,
    meta: str = "",
    delay_ms: int = 0,
) -> None:
    """Render a Semantic Layer definition card without overflow or badge clipping."""
    tags_html = "".join(f'<span class="lucid-tag">{escape(t)}</span>' for t in (tags or []))
    if not tags_html:
        tags_html = '<span style="font-size:11px; color:#64748B;">No synonyms</span>'
    meta_html = (
        f'<span class="font-mono" style="font-size:11px; color:#22D3EE; background:rgba(34,211,238,0.08); border:1px solid rgba(34,211,238,0.25); border-radius:6px; padding:2px 7px; flex-shrink:0; white-space:nowrap;">{escape(meta)}</span>'
        if meta
        else ""
    )

    html = (
        f'<div class="lucid-card lucid-card-interactive lucid-reveal" style="animation-delay:{delay_ms}ms; display:flex; flex-direction:column; justify-content:space-between; min-height:230px; margin-bottom:14px;">'
        '<div style="min-width:0;">'
        '<div style="display:flex; align-items:flex-start; justify-content:space-between; gap:8px; margin-bottom:10px; min-width:0;">'
        '<div style="min-width:0; flex:1;">'
        f'<div style="font-size:11px; font-weight:500; text-transform:uppercase; letter-spacing:0.06em; color:#64748B;">{escape(kind)}</div>'
        f'<div class="font-mono" style="font-size:13px; font-weight:600; color:#E6EAF2; margin-top:2px; overflow-wrap:break-word;">{escape(name)}</div>'
        "</div>"
        f"{meta_html}"
        "</div>"
        f'<div style="font-size:13px; color:#94A3B8; line-height:1.45; margin-bottom:12px;">{escape(description or "Governed semantic attribute.")}</div>'
        '<div class="font-mono" style="background:#0B1020; border:1px solid rgba(38,50,79,0.65); border-radius:10px; padding:9px 11px; font-size:11.5px; color:#67E8F9; white-space:pre-wrap; word-break:break-word; max-width:100%;">'
        f"{escape(formula)}"
        "</div>"
        "</div>"
        '<div style="padding-top:12px; margin-top:14px; border-top:1px solid rgba(38,50,79,0.65); display:flex; align-items:center; flex-wrap:wrap; gap:6px;">'
        f"{tags_html}"
        "</div>"
        "</div>"
    )
    st.markdown(html, unsafe_allow_html=True)
