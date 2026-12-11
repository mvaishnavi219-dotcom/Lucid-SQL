"""Read-only DuckDB query executor returning JSON-safe tabular results."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
import time
from typing import Any

import duckdb

from backend.config import get_settings


class QueryExecutionError(RuntimeError):
    """Raised when DuckDB fails to execute a validated query."""


@dataclass(frozen=True)
class ExecutionResult:
    """Structured result of executing a SQL query against DuckDB."""

    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    execution_ms: float


def _to_json_value(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, (dt.datetime, dt.date)):
        return val.isoformat()
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, float):
        return round(val, 4)
    return val


def get_readonly_connection(db_path: Path | str | None = None) -> duckdb.DuckDBPyConnection:
    """Open a read-only connection to the DuckDB warehouse."""
    target = Path(db_path) if db_path else get_settings().resolved_duckdb_path
    if not target.exists():
        raise QueryExecutionError(
            f"DuckDB database not found at '{target}'. Run `python data/seed.py` first."
        )
    return duckdb.connect(str(target), read_only=True)


def execute_sql(
    sql: str,
    db_path: Path | str | None = None,
) -> ExecutionResult:
    """Execute a read-only SELECT query and return serialized rows."""
    t0 = time.perf_counter()
    conn = get_readonly_connection(db_path)
    try:
        cursor = conn.execute(sql)
        columns = [desc[0] for desc in (cursor.description or [])]
        raw_rows = cursor.fetchall()
        rows = [[_to_json_value(cell) for cell in row] for row in raw_rows]
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return ExecutionResult(
            columns=columns,
            rows=rows,
            row_count=len(rows),
            execution_ms=elapsed_ms,
        )
    except Exception as exc:
        raise QueryExecutionError(f"DuckDB execution error: {exc}") from exc
    finally:
        conn.close()
