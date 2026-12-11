"""Shared Streamlit runtime bootstrap supporting both root `streamlit_app.py` and `frontend/app.py`."""

from __future__ import annotations

import os
from pathlib import Path
import socket
import sys
import threading
import time

import httpx
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from frontend.components.sidebar import render_sidebar
from frontend.components.ui import inject_theme, render_intro_splash_once


def sync_streamlit_secrets_to_env() -> None:
    """Copy Streamlit Cloud Secrets into os.environ when deployed without a .env file."""
    try:
        secrets = st.secrets
        for key in ("OPENAI_API_KEY", "GEMINI_API_KEY", "LLM_PROVIDER", "LLM_MODEL", "BACKEND_URL"):
            if key in secrets and str(secrets[key]).strip() and not os.environ.get(key):
                os.environ[key] = str(secrets[key]).strip()
    except Exception:
        pass


def _pick_free_port(preferred: int = 8000) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            s.bind(("127.0.0.1", 0))
            return int(s.getsockname()[1])


@st.cache_resource(show_spinner=False)
def ensure_embedded_backend() -> str:
    """Ensure the FastAPI backend is reachable, starting an embedded server if needed."""
    sync_streamlit_secrets_to_env()
    backend_url = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
    is_local = "127.0.0.1" in backend_url or "localhost" in backend_url
    if not is_local:
        return backend_url

    try:
        resp = httpx.get(f"{backend_url}/health", timeout=1.5)
        if resp.status_code == 200:
            return backend_url
    except Exception:
        pass

    port = _pick_free_port(8000)
    resolved_url = f"http://127.0.0.1:{port}"
    os.environ["BACKEND_URL"] = resolved_url

    import uvicorn
    from backend.main import app as fastapi_app

    def _serve() -> None:
        uvicorn.run(fastapi_app, host="127.0.0.1", port=port, log_level="warning")

    thread = threading.Thread(target=_serve, daemon=True, name="lucid-embedded-api")
    thread.start()

    for _ in range(40):
        try:
            resp = httpx.get(f"{resolved_url}/health", timeout=1.0)
            if resp.status_code == 200:
                return resolved_url
        except Exception:
            time.sleep(0.25)
    return resolved_url


def run_streamlit_app(pages_prefix: str = "") -> None:
    """Initialize config, embedded backend, theme, intro splash, sidebar, and page router."""
    st.set_page_config(
        page_title="Lucid SQL — Governed Natural-Language Analytics",
        page_icon="◈",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    sync_streamlit_secrets_to_env()
    ensure_embedded_backend()

    inject_theme()
    render_intro_splash_once()

    pages = [
        st.Page(f"{pages_prefix}pages/1_Ask.py", title="Ask", icon=":material/chat_bubble:", default=True),
        st.Page(f"{pages_prefix}pages/2_Semantic_Layer.py", title="Semantic Layer", icon=":material/layers:"),
        st.Page(f"{pages_prefix}pages/3_Compare.py", title="Compare", icon=":material/compare:"),
        st.Page(f"{pages_prefix}pages/4_Evaluation.py", title="Evaluation", icon=":material/analytics:"),
    ]

    nav = st.navigation(pages, position="hidden")
    render_sidebar(pages)
    nav.run()
