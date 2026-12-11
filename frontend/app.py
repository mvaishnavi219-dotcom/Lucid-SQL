"""Lucid SQL Streamlit entry point & multi-page navigation shell."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import threading
import time

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import httpx
import streamlit as st

from frontend.components.sidebar import render_sidebar
from frontend.components.ui import inject_theme, render_intro_splash_once


def _sync_streamlit_secrets_to_env() -> None:
    """Copy Streamlit Cloud Secrets into os.environ when deployed without a .env file."""
    try:
        secrets = st.secrets
        for key in ("OPENAI_API_KEY", "GEMINI_API_KEY", "LLM_PROVIDER", "LLM_MODEL", "BACKEND_URL"):
            if key in secrets and str(secrets[key]).strip() and not os.environ.get(key):
                os.environ[key] = str(secrets[key]).strip()
    except Exception:
        pass


@st.cache_resource(show_spinner=False)
def _ensure_embedded_backend() -> bool:
    """Start the FastAPI backend inside a daemon thread if BACKEND_URL is local and not already running."""
    _sync_streamlit_secrets_to_env()
    backend_url = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
    is_local = "127.0.0.1" in backend_url or "localhost" in backend_url
    if not is_local:
        return True

    try:
        resp = httpx.get(f"{backend_url}/health", timeout=1.5)
        if resp.status_code == 200:
            return True
    except Exception:
        pass

    import uvicorn
    from backend.main import app as fastapi_app

    def _serve() -> None:
        uvicorn.run(fastapi_app, host="127.0.0.1", port=8000, log_level="warning")

    thread = threading.Thread(target=_serve, daemon=True, name="lucid-embedded-api")
    thread.start()

    for _ in range(30):
        try:
            resp = httpx.get(f"{backend_url}/health", timeout=1.0)
            if resp.status_code == 200:
                return True
        except Exception:
            time.sleep(0.25)
    return False


st.set_page_config(
    page_title="Lucid SQL — Governed Natural-Language Analytics",
    page_icon="◈",
    layout="wide",
    initial_sidebar_state="expanded",
)

_sync_streamlit_secrets_to_env()
_ensure_embedded_backend()

inject_theme()
render_intro_splash_once()

pages = [
    st.Page("pages/1_Ask.py", title="Ask", icon=":material/chat_bubble:", default=True),
    st.Page("pages/2_Semantic_Layer.py", title="Semantic Layer", icon=":material/layers:"),
    st.Page("pages/3_Compare.py", title="Compare", icon=":material/compare:"),
    st.Page("pages/4_Evaluation.py", title="Evaluation", icon=":material/analytics:"),
]

nav = st.navigation(pages, position="hidden")
render_sidebar(pages)
nav.run()
