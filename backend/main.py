"""FastAPI backend application for Lucid SQL."""

from __future__ import annotations

from contextlib import asynccontextmanager
import logging
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.ambiguity.detector import (
    apply_clarification_choice,
    detect_post_mapping_ambiguity,
    detect_pre_mapping_ambiguity,
    normalize_filter_casing,
)
from backend.baseline.text_to_sql import run_baseline_query
from backend.compiler.compiler import CompilationError, compile_query_plan
from backend.compiler.validator import SQLValidationError, validate_sql
from backend.config import Settings, get_settings
from backend.execution.executor import QueryExecutionError, execute_sql, get_readonly_connection
from backend.mapping.mapper import (
    MapperExecutionError,
    MissingAPIKeyError,
    map_question_to_plan,
)
from backend.schemas import (
    AskAnswerResponse,
    AskClarificationResponse,
    AskRequest,
    ClarificationOptionSchema,
    ClarifyRequest,
    CompareRequest,
    CompareResponse,
    EvaluateRequest,
    ExampleQuestion,
    ExamplesResponse,
    HealthResponse,
    PipelineStepStatus,
    SystemCompareResult,
    SystemRunTrace,
)
from backend.semantic.loader import SemanticLayerError, load_semantic_layer
from backend.semantic.models import SemanticLayer

logger = logging.getLogger("lucid_sql")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)


class AppState:
    """In-memory runtime dependencies initialized at startup."""

    settings: Settings
    semantic_layer: SemanticLayer | None = None
    semantic_error: str | None = None


state = AppState()


@asynccontextmanager
async def lifespan(app: FastAPI):
    state.settings = get_settings()

    # Auto-seed DuckDB on first boot (essential for GitHub/cloud deploys where *.duckdb is gitignored)
    db_path = state.settings.resolved_duckdb_path
    if not db_path.exists():
        from data.seed import seed_database

        try:
            seed_database(db_path=db_path)
            logger.info("Auto-seeded DuckDB database at %s", db_path)
        except OSError:
            import tempfile
            from pathlib import Path

            tmp_db = Path(tempfile.gettempdir()) / "lucid_ecommerce.duckdb"
            if not tmp_db.exists():
                seed_database(db_path=tmp_db)
            state.settings.duckdb_path = str(tmp_db)
            logger.info("Auto-seeded DuckDB database in temp dir at %s", tmp_db)

    try:
        state.semantic_layer = load_semantic_layer(state.settings.resolved_semantic_layer_path)
        logger.info(
            "Loaded semantic layer (%d metrics, %d dimensions, %d joins)",
            len(state.semantic_layer.metrics),
            len(state.semantic_layer.dimensions),
            len(state.semantic_layer.joins),
        )
    except SemanticLayerError as exc:
        state.semantic_error = str(exc)
        logger.error("Failed to load semantic layer: %s", exc)
    yield


app = FastAPI(
    title="Lucid SQL API",
    version="1.0.0",
    description="Governed natural-language analytics powered by a YAML semantic layer and deterministic sqlglot compiler.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(MissingAPIKeyError)
async def handle_missing_key(_: Request, exc: MissingAPIKeyError) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={"error_code": "MISSING_API_KEY", "detail": str(exc)},
    )


@app.exception_handler(MapperExecutionError)
async def handle_mapper_error(_: Request, exc: MapperExecutionError) -> JSONResponse:
    return JSONResponse(
        status_code=502,
        content={"error_code": "MAPPER_ERROR", "detail": str(exc)},
    )


@app.exception_handler(CompilationError)
async def handle_compile_error(_: Request, exc: CompilationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={"error_code": "COMPILATION_ERROR", "detail": str(exc)},
    )


@app.exception_handler(SQLValidationError)
async def handle_validation_error(_: Request, exc: SQLValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={"error_code": "SQL_VALIDATION_ERROR", "detail": str(exc)},
    )


@app.exception_handler(QueryExecutionError)
async def handle_exec_error(_: Request, exc: QueryExecutionError) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content={"error_code": "EXECUTION_ERROR", "detail": str(exc)},
    )


def _require_semantic_layer() -> SemanticLayer:
    if state.semantic_layer is None:
        raise HTTPException(
            status_code=500,
            detail=state.semantic_error or "Semantic layer is not loaded.",
        )
    return state.semantic_layer


def _pipeline_steps(completed_count: int, clarification: bool = False) -> list[PipelineStepStatus]:
    defs = [
        ("understanding", "Understanding"),
        ("mapping", "Mapping"),
        ("compiling", "Compiling"),
        ("validating", "Validating"),
        ("running", "Running"),
    ]
    steps: list[PipelineStepStatus] = []
    for idx, (sid, label) in enumerate(defs):
        if idx < completed_count:
            status = "completed"
        elif clarification and idx == completed_count:
            status = "waiting"
        else:
            status = "skipped"
        steps.append(PipelineStepStatus(id=sid, label=label, status=status))
    return steps


async def _run_semantic_pipeline(
    question: str,
    provider: Literal["openai", "gemini"] | None,
    remembered_choices: dict[str, str],
    sl: SemanticLayer,
    clarification_term: str | None = None,
    clarification_choice: str | None = None,
) -> AskAnswerResponse | AskClarificationResponse:
    cfg = state.settings if hasattr(state, "settings") else get_settings()
    active_provider = cfg.resolve_active_provider(provider)

    # 1. Pre-mapping deterministic ambiguity check
    if clarification_choice is None:
        pre_amb = detect_pre_mapping_ambiguity(
            question=question,
            semantic_layer=sl,
            remembered_choices=remembered_choices,
        )
        if pre_amb.is_ambiguous and pre_amb.term:
            return AskClarificationResponse(
                question=question,
                term=pre_amb.term,
                reason=pre_amb.reason or "Multiple governed definitions match this term.",
                options=[
                    ClarificationOptionSchema(
                        id=o.id,
                        label=o.label,
                        kind=o.kind,
                        description=o.description,
                        formula=o.formula,
                    )
                    for o in pre_amb.options
                ],
                pipeline_steps=_pipeline_steps(1, clarification=True),
            )

    # 2. Map question -> QueryPlan (with runtime Enum constraints)
    plan = await map_question_to_plan(
        question=question,
        semantic_layer=sl,
        provider=active_provider,
        remembered_choices=remembered_choices,
        settings=cfg,
    )

    if clarification_term and clarification_choice:
        plan = apply_clarification_choice(plan, clarification_term, clarification_choice, sl)
    else:
        post_amb = detect_post_mapping_ambiguity(
            question=question,
            plan=plan,
            semantic_layer=sl,
            remembered_choices=remembered_choices,
        )
        if post_amb.is_ambiguous and post_amb.term:
            return AskClarificationResponse(
                question=question,
                term=post_amb.term,
                reason=post_amb.reason or "Clarification required before compiling SQL.",
                options=[
                    ClarificationOptionSchema(
                        id=o.id,
                        label=o.label,
                        kind=o.kind,
                        description=o.description,
                        formula=o.formula,
                    )
                    for o in post_amb.options
                ],
                pipeline_steps=_pipeline_steps(2, clarification=True),
            )

    plan = normalize_filter_casing(plan, sl)

    # 3. Deterministic SQL compilation
    compiled = compile_query_plan(plan, sl)

    # 4. SQL validation (sqlglot AST + DuckDB EXPLAIN)
    conn = get_readonly_connection(cfg.resolved_duckdb_path)
    try:
        validated = validate_sql(
            compiled.sql,
            semantic_layer=sl,
            conn=conn,
            default_limit=cfg.default_limit,
        )
    finally:
        conn.close()

    # 5. Execute on DuckDB
    exec_res = execute_sql(validated.sql, db_path=cfg.resolved_duckdb_path)

    return AskAnswerResponse(
        question=question,
        provider=active_provider,
        plan=plan.model_dump(mode="json"),
        sql=validated.sql,
        columns=exec_res.columns,
        rows=exec_res.rows,
        row_count=exec_res.row_count,
        execution_ms=exec_res.execution_ms,
        definitions_used=compiled.definitions_used,
        join_path=compiled.join_path,
        fan_out_protected=compiled.fan_out_protected,
        pipeline_steps=_pipeline_steps(5),
    )


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    cfg = state.settings if hasattr(state, "settings") else get_settings()
    duckdb_ok = False
    try:
        conn = get_readonly_connection(cfg.resolved_duckdb_path)
        conn.execute("SELECT 1").fetchone()
        conn.close()
        duckdb_ok = True
    except Exception:
        duckdb_ok = False

    sl = state.semantic_layer
    status: Literal["ok", "degraded"] = "ok" if (duckdb_ok and sl is not None) else "degraded"
    return HealthResponse(
        status=status,
        duckdb_connected=duckdb_ok,
        semantic_layer_loaded=sl is not None,
        metrics_count=len(sl.metrics) if sl else 0,
        dimensions_count=len(sl.dimensions) if sl else 0,
        joins_count=len(sl.joins) if sl else 0,
        configured_providers=cfg.configured_providers(),
        default_provider=cfg.resolve_active_provider(None),
    )


@app.post("/ask", response_model=AskAnswerResponse | AskClarificationResponse)
async def ask(req: AskRequest) -> AskAnswerResponse | AskClarificationResponse:
    sl = _require_semantic_layer()
    return await _run_semantic_pipeline(
        question=req.question,
        provider=req.provider,
        remembered_choices=req.remembered_choices,
        sl=sl,
    )


@app.post("/clarify", response_model=AskAnswerResponse | AskClarificationResponse)
async def clarify(req: ClarifyRequest) -> AskAnswerResponse | AskClarificationResponse:
    sl = _require_semantic_layer()
    merged = {**req.remembered_choices, req.term: req.chosen_option}
    return await _run_semantic_pipeline(
        question=req.question,
        provider=req.provider,
        remembered_choices=merged,
        sl=sl,
        clarification_term=req.term,
        clarification_choice=req.chosen_option,
    )


@app.get("/semantic-layer")
async def get_semantic_layer() -> dict[str, Any]:
    sl = _require_semantic_layer()
    return sl.to_api_dict()


@app.get("/examples", response_model=ExamplesResponse)
async def get_examples() -> ExamplesResponse:
    sl = _require_semantic_layer()
    # Dynamically ground examples in semantic layer entities/metrics/dimensions
    examples = [
        ExampleQuestion(
            question="Show monthly net revenue by region in 2025",
            category="medium",
            description=f"Uses {sl.metrics['net_revenue'].name} across {sl.dimensions['region_name'].name} by month.",
        ),
        ExampleQuestion(
            question="What are the top 5 products by gross revenue?",
            category="easy",
            description=f"Ranks {sl.dimensions['product_name'].name} using {sl.metrics['gross_revenue'].name}.",
        ),
        ExampleQuestion(
            question="Compare net revenue, shipping fees, and refund amount by region",
            category="fan_out",
            description="Multi-fact query across orders and refunds protected against 1:N double-counting.",
        ),
        ExampleQuestion(
            question="Show total revenue by product category",
            category="ambiguous",
            description="Triggers clarification because 'revenue' maps to both gross_revenue and net_revenue.",
        ),
        ExampleQuestion(
            question="How many orders did we have recently?",
            category="ambiguous",
            description="Triggers timeframe clarification for the vague phrase 'recently'.",
        ),
    ]
    return ExamplesResponse(examples=examples)


def _canonical_rows_signature(columns: list[str], rows: list[list[Any]]) -> str:
    norm_rows = sorted(tuple(str(c) for c in row) for row in rows)
    return f"{[c.lower() for c in columns]}::{norm_rows}"


@app.post("/compare", response_model=CompareResponse)
async def compare(req: CompareRequest) -> CompareResponse:
    sl = _require_semantic_layer()
    cfg = state.settings if hasattr(state, "settings") else get_settings()
    active_provider = cfg.resolve_active_provider(req.provider)

    sem_runs: list[SystemRunTrace] = []
    sem_clarification = False
    sem_term: str | None = None

    for idx in range(1, req.repeat + 1):
        res = await _run_semantic_pipeline(
            question=req.question,
            provider=active_provider,
            remembered_choices=req.remembered_choices,
            sl=sl,
        )
        if isinstance(res, AskClarificationResponse):
            sem_clarification = True
            sem_term = res.term
            sem_runs.append(
                SystemRunTrace(
                    run_index=idx,
                    sql="",
                    columns=[],
                    rows=[],
                    valid=False,
                    error=f"Clarification requested for '{res.term}': {res.reason}",
                )
            )
        else:
            sem_runs.append(
                SystemRunTrace(
                    run_index=idx,
                    sql=res.sql,
                    columns=res.columns,
                    rows=res.rows,
                    valid=True,
                    execution_ms=res.execution_ms,
                )
            )

    base_runs: list[SystemRunTrace] = []
    for idx in range(1, req.repeat + 1):
        b_res = await run_baseline_query(
            question=req.question,
            provider=active_provider,
            db_path=cfg.resolved_duckdb_path,
            settings=cfg,
        )
        base_runs.append(
            SystemRunTrace(
                run_index=idx,
                sql=b_res.sql,
                columns=b_res.columns,
                rows=b_res.rows,
                valid=b_res.valid,
                error=b_res.error,
                execution_ms=b_res.execution_ms,
            )
        )

    def _summarize(
        system: Literal["semantic_layer", "baseline"],
        runs: list[SystemRunTrace],
        clar_needed: bool = False,
        clar_term: str | None = None,
    ) -> SystemCompareResult:
        sql_sigs = {" ".join(r.sql.split()) for r in runs}
        res_sigs = {
            _canonical_rows_signature(r.columns, r.rows) if r.valid else f"ERR:{r.error}"
            for r in runs
        }
        consistent = len(res_sigs) == 1 and (all(r.valid for r in runs) or clar_needed)
        return SystemCompareResult(
            system=system,
            consistent=consistent,
            unique_sql_count=len(sql_sigs),
            unique_result_count=len(res_sigs),
            runs=runs,
            clarification_needed=clar_needed,
            clarification_term=clar_term,
        )

    return CompareResponse(
        question=req.question,
        repeat=req.repeat,
        provider=active_provider,
        semantic_layer=_summarize("semantic_layer", sem_runs, sem_clarification, sem_term),
        baseline=_summarize("baseline", base_runs),
    )


@app.post("/evaluate")
async def evaluate(req: EvaluateRequest) -> dict[str, Any]:
    from backend.evaluation.runner import run_evaluation

    sl = _require_semantic_layer()
    cfg = state.settings if hasattr(state, "settings") else get_settings()
    active_provider = cfg.resolve_active_provider(req.provider)
    return await run_evaluation(
        semantic_layer=sl,
        provider=active_provider,
        settings=cfg,
        max_questions=req.max_questions,
        run_baseline=req.run_baseline,
    )


@app.get("/evaluate/latest")
async def get_latest_evaluation() -> dict[str, Any]:
    from backend.evaluation.runner import load_last_evaluation

    data = load_last_evaluation()
    if data is None:
        return {"has_results": False, "report": None}
    return {"has_results": True, "report": data}
