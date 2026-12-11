"""Shared Lucid SQL sidebar with logo at top, custom nav links, provider selector, and health dot."""

from __future__ import annotations

from typing import Any

import streamlit as st

from frontend.api_client import BackendClientError, LucidAPIClient
from frontend.components.ui import logo_svg


def init_session_defaults() -> None:
    """Initialize shared Streamlit session state keys once."""
    if "provider" not in st.session_state:
        default_prov = "gemini"
        try:
            health = LucidAPIClient().health()
            default_prov = health.get("default_provider", "gemini")
        except BackendClientError:
            pass
        st.session_state["provider"] = default_prov
    if "remembered_choices" not in st.session_state:
        st.session_state["remembered_choices"] = {}
    if "ask_history" not in st.session_state:
        st.session_state["ask_history"] = []


def render_sidebar(pages: list[Any] | None = None) -> str:
    """Render the shared sidebar chrome and return the selected provider ('openai'|'gemini')."""
    init_session_defaults()

    with st.sidebar:
        st.markdown(
            f"""
            <div style="display:flex; align-items:center; gap:10px; padding:4px 4px 14px; border-bottom:1px solid rgba(38,50,79,0.65); margin-bottom:14px;">
              {logo_svg(30, glow=True)}
              <span style="font-size:17px; font-weight:600; letter-spacing:-0.025em; color:#E6EAF2;">
                Lucid <span class="lucid-gradient-text">SQL</span>
              </span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if pages:
            st.markdown(
                '<div style="font-size:11px; font-weight:500; text-transform:uppercase; letter-spacing:0.08em; color:#64748B; margin:0 4px 6px;">Workspace</div>',
                unsafe_allow_html=True,
            )
            for page_obj in pages:
                st.page_link(page_obj, use_container_width=True)

        st.markdown(
            '<div style="font-size:11px; font-weight:500; text-transform:uppercase; letter-spacing:0.08em; color:#64748B; margin:18px 4px 6px;">LLM Provider</div>',
            unsafe_allow_html=True,
        )
        options = ["OpenAI", "Gemini"]
        current_idx = 0 if st.session_state["provider"] == "openai" else 1
        chosen = st.radio(
            "LLM Provider",
            options=options,
            index=current_idx,
            horizontal=True,
            label_visibility="collapsed",
            key="sidebar_provider_radio",
        )
        st.session_state["provider"] = chosen.lower()

        health_ok = False
        health_meta = "Backend unreachable"
        try:
            h = LucidAPIClient().health()
            health_ok = h.get("status") == "ok"
            if health_ok:
                health_meta = f"API online · {h.get('metrics_count', 0)} metrics"
            else:
                health_meta = "API degraded"
        except BackendClientError:
            health_ok = False

        dot_color = "#34D399" if health_ok else "#F87171"
        dot_shadow = "0 0 8px rgba(52,211,153,0.6)" if health_ok else "0 0 8px rgba(248,113,113,0.6)"
        st.markdown(
            f"""
            <div style="margin-top:12px; padding:10px 12px; border-radius:12px; background:rgba(26,36,64,0.45); border:1px solid rgba(38,50,79,0.65); display:flex; align-items:center; gap:8px;">
              <span style="width:8px; height:8px; border-radius:999px; background:{dot_color}; box-shadow:{dot_shadow}; flex-shrink:0;"></span>
              <span style="font-size:12px; color:#94A3B8;">{health_meta}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        rem = st.session_state.get("remembered_choices", {})
        if rem:
            st.markdown(
                f'<div style="font-size:11px; color:#64748B; margin-top:10px;">Saved preferences: <span class="font-mono" style="color:#22D3EE;">{len(rem)}</span></div>',
                unsafe_allow_html=True,
            )
            if st.button("Reset saved choices", use_container_width=True):
                st.session_state["remembered_choices"] = {}
                st.rerun()

        st.markdown("<div style='height:10px;'></div>", unsafe_allow_html=True)
        if st.button("Replay intro animation", use_container_width=True):
            st.session_state["intro_played"] = False
            st.rerun()

    return st.session_state["provider"]
