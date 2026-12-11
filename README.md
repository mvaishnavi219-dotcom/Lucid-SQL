# Lucid SQL

**Governed natural-language analytics powered by a YAML semantic layer, Pydantic AI structured planning, and a deterministic `sqlglot` compiler.**

Instead of letting an LLM write raw SQL directly against warehouse tables—where it can hallucinate columns, pick wrong joins, double-count across one-to-many relationships, or guess ambiguous terms—**Lucid SQL** constrains the LLM to produce a structured `QueryPlan` using runtime-generated `Enum`s from a governed YAML semantic layer. A deterministic Python compiler then builds, validates, and executes the SQL on DuckDB.

---

## Architecture

```mermaid
flowchart LR
    U[User Question] --> ST[Streamlit Frontend]
    ST -->|HTTP JSON| API[FastAPI Backend]
    API --> PRE[Pre-Mapping Ambiguity Detector]
    PRE -->|Ambiguous Term / Vague Time| CLAR[Clarification Card]
    CLAR -->|User Selection + Remember| API
    PRE -->|Clear| RET[Semantic Retriever]
    RET --> MAP[Pydantic AI Mapper - QueryPlan Enums]
    MAP --> POST[Post-Mapping Validator & Ambiguity Check]
    POST --> COMP[Deterministic sqlglot Compiler + BFS JoinGraph]
    COMP -->|Pre-Aggregated CTEs for 1:N Safety| VAL[SQL Validator + DuckDB EXPLAIN]
    VAL --> DB[(DuckDB Warehouse)]
    API --> BASE[Raw DDL Text-to-SQL Baseline]
    API --> EVAL[64-Question Evaluation Suite]
```

---

## Project Structure

```text
lucid-sql/
  backend/
    main.py                 # FastAPI server & endpoints
    config.py               # Settings loaded from .env
    schemas.py              # API request/response models
    semantic/
      models.py             # Pydantic semantic layer models
      loader.py             # Strict YAML loader & reference validator
      semantic_layer.yaml   # Entities, joins, 10 metrics, 12 dimensions, synonyms
    mapping/
      query_plan.py         # QueryPlan + runtime Enum builder
      retriever.py          # Relevant definition selector
      mapper.py             # Pydantic AI agent (OpenAI / Gemini)
    ambiguity/
      detector.py           # Rule-based + LLM ambiguity detection & resolution
    compiler/
      join_graph.py         # BFS shortest-path join resolver
      compiler.py           # Deterministic sqlglot AST compiler + fan-out CTEs
      validator.py          # SELECT-only, schema check, LIMIT, DuckDB EXPLAIN
    execution/
      executor.py           # Read-only DuckDB runner
    baseline/
      text_to_sql.py        # Raw DDL text-to-SQL baseline
    evaluation/
      questions.yaml        # 64 questions + gold SQL (easy/medium/hard/ambiguous)
      runner.py             # Execution accuracy, consistency, invalid SQL, ambiguity
  data/
    seed.py                 # Reproducible DuckDB seeder (seed=42) with baseline traps
  frontend/
    app.py                  # Streamlit multi-page shell
    api_client.py           # httpx client with typed friendly errors
    pages/
      1_Ask.py              # Ask hero, live 5-step pipeline, clarification, charts
      2_Semantic_Layer.py   # Searchable catalog + Plotly entity join graph
      3_Compare.py          # Side-by-side Semantic Layer vs Baseline (Repeat 3x)
      4_Evaluation.py       # Benchmark KPIs, charts, filterable test cases
    components/             # Sidebar & HTML/CSS design primitives
    styles/theme.css        # Dark slate/cyan theme tokens
    assets/intro.html       # Self-contained 3.5s intro splash overlay
  tests/                    # pytest unit & integration tests (no live LLM calls)
  docs/design_tokens.md     # Extracted visual design specification
```

---

## Setup

### 1. Environment & Dependencies (Python 3.11+)

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure `.env`

Copy `.env.example` to `.env` and add at least one LLM API key (`OPENAI_API_KEY` or `GEMINI_API_KEY`):

```env
OPENAI_API_KEY=
GEMINI_API_KEY=your-gemini-key
LLM_PROVIDER=gemini
LLM_MODEL=gemini-2.5-flash
BACKEND_URL=http://127.0.0.1:8000
DUCKDB_PATH=data/lucid_ecommerce.duckdb
```

### 3. Seed the DuckDB Warehouse

```bash
python data/seed.py
```

This creates `data/lucid_ecommerce.duckdb` with 6 tables (`regions`, `customers`, `products`, `orders`, `order_items`, `refunds`) and deterministic traps (one-to-many fan-out joins, gross vs. net revenue, and similar column names).

---

## Running the Application

### Option A: One-command launch scripts
- **Windows:** `run.bat`
- **macOS / Linux:** `chmod +x run.sh && ./run.sh`

### Option B: Separate terminals

Terminal 1 (FastAPI Backend):
```bash
uvicorn backend.main:app --reload
```

Terminal 2 (Streamlit Frontend):
```bash
streamlit run frontend/app.py
```

Open `http://127.0.0.1:8501` in your browser.

---

## Deploying to Streamlit Community Cloud (1-Click from GitHub)

`streamlit_app.py` (at the repository root) automatically seeds DuckDB on first boot and starts the FastAPI backend in the background if no external `BACKEND_URL` is configured—so you can deploy the entire app directly on **Streamlit Community Cloud**:

1. Push this repository to GitHub (`.env`, `.streamlit/secrets.toml`, and `*.duckdb` are safely gitignored).
2. Go to [share.streamlit.io](https://share.streamlit.io) → **Create app** → select your GitHub repo (`Lucid_SQL`) and `main` branch.
3. Keep **Main file path** as `streamlit_app.py` (auto-detected).
4. Open **Advanced settings → Secrets** and add your API key (see `.streamlit/secrets.toml.example`):
   ```toml
   GEMINI_API_KEY = "your-gemini-api-key"
   LLM_PROVIDER = "gemini"
   LLM_MODEL = "gemini-2.5-flash"
   ```
5. Click **Deploy**.

---

## Running Tests (No LLM Required)

```bash
pytest tests/ -v
```

Unit tests cover:
- Reproducible DuckDB seeding & deliberate fan-out traps (`tests/test_seed.py`)
- Semantic layer YAML validation & broken-reference detection (`tests/test_loader.py`)
- BFS join graph, deterministic compilation, fan-out CTE protection, and SQL validator (`tests/test_compiler.py`)
- Runtime Enum `QueryPlan` constraints, retriever, and `TestModel` mapper (`tests/test_mapper.py`)
- Ambiguity detection for synonym collisions, vague time phrases, and unknown filter values (`tests/test_ambiguity.py`)
- FastAPI endpoint contracts (`tests/test_api.py`)
- Validation of all 64 benchmark questions & gold SQL on DuckDB (`tests/test_evaluation.py`)

---

## Running Evaluation

You can run the benchmark from the **Evaluation** page in the UI (`Run Evaluation`) or via the API:

```bash
curl -X POST http://127.0.0.1:8000/evaluate -H "Content-Type: application/json" -d '{"provider": "gemini"}'
```

Results are saved to `backend/evaluation/last_run.json` and automatically loaded by the Evaluation page.
