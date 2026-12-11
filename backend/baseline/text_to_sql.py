"""Raw text-to-SQL baseline agent given only DuckDB DDL (no semantic layer)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings
import sqlglot
from sqlglot import exp

from backend.config import Settings, get_settings
from backend.execution.executor import execute_sql, get_readonly_connection
from backend.mapping.mapper import build_llm_model


class BaselineSQLOutput(BaseModel):
    """Structured SQL response from the raw text-to-SQL baseline."""

    sql: str = Field(description="A single valid DuckDB SELECT SQL query.")


@dataclass(frozen=True)
class BaselineRunResult:
    """Result of generating and executing one baseline SQL query."""

    sql: str
    columns: list[str]
    rows: list[list[Any]]
    valid: bool
    error: str | None = None
    execution_ms: float = 0.0


def extract_raw_ddl(db_path: Path | str | None = None) -> str:
    """Read raw table and column definitions from DuckDB information_schema."""
    conn = get_readonly_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT table_name, column_name, data_type
            FROM information_schema.columns
            WHERE table_schema = 'main'
            ORDER BY table_name, ordinal_position
            """
        ).fetchall()
    finally:
        conn.close()

    tables: dict[str, list[str]] = {}
    for tbl, col, dtype in rows:
        tables.setdefault(str(tbl), []).append(f"  {col} {dtype}")

    ddl_blocks = []
    for tbl, cols in tables.items():
        cols_str = ",\n".join(cols)
        ddl_blocks.append(f"CREATE TABLE {tbl} (\n{cols_str}\n);")
    return "\n\n".join(ddl_blocks)


def _clean_sql_text(raw_sql: str) -> str:
    text = raw_sql.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        lines = [ln for ln in lines if not ln.strip().startswith("```")]
        text = "\n".join(lines).strip()
    return text.rstrip(";")


def _is_safe_select(sql: str) -> tuple[bool, str | None]:
    try:
        stmts = [s for s in sqlglot.parse(sql, read="duckdb") if s is not None]
    except Exception as exc:
        return False, f"SQL parse error: {exc}"
    if len(stmts) != 1 or not isinstance(stmts[0], exp.Select):
        return False, "Baseline output must be a single SELECT statement."
    return True, None


async def run_baseline_query(
    question: str,
    provider: Literal["openai", "gemini"] | None = None,
    db_path: Path | str | None = None,
    model_override: Model | None = None,
    settings: Settings | None = None,
) -> BaselineRunResult:
    """Generate raw SQL directly from DuckDB DDL and execute it."""
    cfg = settings or get_settings()
    if model_override is not None:
        model = model_override
    else:
        model, _ = build_llm_model(provider=provider, settings=cfg)

    ddl = extract_raw_ddl(db_path)
    instructions = (
        "You are a SQL analyst. Given the DuckDB database DDL below and a user question, "
        "write a single valid DuckDB SELECT query to answer the question. "
        "Return ONLY the SQL query.\n\n"
        f"DATABASE DDL:\n{ddl}\n\n"
        "Dataset date range: 2024-01-01 to 2025-12-31 (current reference date: 2025-12-31)."
    )

    agent = Agent(
        model=model,
        output_type=BaselineSQLOutput,
        instructions=instructions,
        model_settings=ModelSettings(
            temperature=0.0,
            timeout=cfg.llm_timeout_seconds,
        ),
        retries=1,
    )

    sql = ""
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            res = await agent.run(question)
            sql = _clean_sql_text(res.output.sql)
            last_exc = None
            break
        except Exception as exc:
            last_exc = exc
            msg = str(exc)
            if ("429" in msg or "503" in msg or "RESOURCE_EXHAUSTED" in msg or "UNAVAILABLE" in msg) and attempt < 2:
                await asyncio.sleep(2.5 * (attempt + 1))
                continue
            break

    if last_exc is not None:
        return BaselineRunResult(
            sql="",
            columns=[],
            rows=[],
            valid=False,
            error=f"LLM generation error: {last_exc}",
        )

    safe, safe_err = _is_safe_select(sql)
    if not safe:
        return BaselineRunResult(sql=sql, columns=[], rows=[], valid=False, error=safe_err)

    try:
        exec_res = execute_sql(sql, db_path=db_path)
        return BaselineRunResult(
            sql=sql,
            columns=exec_res.columns,
            rows=exec_res.rows,
            valid=True,
            execution_ms=exec_res.execution_ms,
        )
    except Exception as exc:
        return BaselineRunResult(
            sql=sql,
            columns=[],
            rows=[],
            valid=False,
            error=str(exc),
        )
