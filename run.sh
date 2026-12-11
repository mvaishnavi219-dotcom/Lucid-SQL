#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -f ".venv/bin/python" ]; then
  echo "Virtual environment not found. Create .venv with Python 3.11+ and install requirements.txt."
  exit 1
fi

if [ ! -f "data/lucid_ecommerce.duckdb" ]; then
  echo "Seeding DuckDB database..."
  .venv/bin/python data/seed.py
fi

echo "Starting Lucid SQL FastAPI backend on http://127.0.0.1:8000 ..."
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload &
BACKEND_PID=$!

trap 'kill "$BACKEND_PID" 2>/dev/null || true' EXIT

sleep 2
echo "Starting Lucid SQL Streamlit frontend on http://127.0.0.1:8501 ..."
.venv/bin/python -m streamlit run frontend/app.py --server.port 8501
