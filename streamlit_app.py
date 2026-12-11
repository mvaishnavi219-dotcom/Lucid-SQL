"""Root Streamlit entrypoint for Streamlit Community Cloud (`streamlit run streamlit_app.py`)."""

from frontend.runtime import run_streamlit_app

run_streamlit_app(pages_prefix="frontend/")
