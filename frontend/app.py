"""Lucid SQL Streamlit entry point (`streamlit run frontend/app.py`)."""

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from frontend.runtime import run_streamlit_app

run_streamlit_app(pages_prefix="")
