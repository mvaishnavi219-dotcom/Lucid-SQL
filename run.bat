@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Create it with Python 3.11+ and install requirements.txt.
    exit /b 1
)

if not exist "data\lucid_ecommerce.duckdb" (
    echo Seeding DuckDB database...
    ".venv\Scripts\python.exe" data\seed.py
)

echo Starting Lucid SQL FastAPI backend on http://127.0.0.1:8000 ...
start "Lucid SQL Backend" cmd /k ".venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload"

timeout /t 2 /nobreak >nul

echo Starting Lucid SQL Streamlit frontend on http://127.0.0.1:8501 ...
start "Lucid SQL Frontend" cmd /k ".venv\Scripts\python.exe -m streamlit run frontend\app.py --server.port 8501"

echo Both services launched in separate windows.
