"""SQL validator using sqlglot AST inspection and DuckDB EXPLAIN."""

from __future__ import annotations

from dataclasses import dataclass

import duckdb
import sqlglot
from sqlglot import exp

from backend.semantic.models import SemanticLayer


class SQLValidationError(ValueError):
    """Raised when generated SQL violates safety, schema, or DuckDB EXPLAIN rules."""


@dataclass(frozen=True)
class ValidationResult:
    """Outcome of validating a SQL string."""

    valid: bool
    sql: str
    tables_referenced: list[str]
    error: str | None = None


_DISALLOWED_NODES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Alter,
    exp.Create,
    exp.Command,
    exp.Pragma,
    exp.Copy,
    exp.Attach,
    exp.Detach,
)


def _fetch_schema_columns(conn: duckdb.DuckDBPyConnection) -> dict[str, set[str]]:
    rows = conn.execute(
        """
        SELECT table_name, column_name
        FROM information_schema.columns
        WHERE table_schema = 'main'
        """
    ).fetchall()
    schema: dict[str, set[str]] = {}
    for table_name, col_name in rows:
        schema.setdefault(str(table_name).lower(), set()).add(str(col_name).lower())
    return schema


def validate_sql(
    sql: str,
    semantic_layer: SemanticLayer,
    conn: duckdb.DuckDBPyConnection,
    default_limit: int = 1000,
    enforce_governed_tables: bool = True,
) -> ValidationResult:
    """Validate SQL via sqlglot AST checks, schema verification, LIMIT enforcement, and EXPLAIN."""
    if not sql or not sql.strip():
        raise SQLValidationError("Empty SQL statement.")

    try:
        statements = sqlglot.parse(sql, read="duckdb")
    except Exception as exc:
        raise SQLValidationError(f"SQL syntax error: {exc}") from exc

    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        raise SQLValidationError("Exactly one SQL statement is allowed.")

    ast = statements[0]
    if not isinstance(ast, exp.Select):
        raise SQLValidationError("Only SELECT queries are permitted.")

    for node in ast.walk():
        if isinstance(node, _DISALLOWED_NODES):
            raise SQLValidationError(f"Disallowed SQL operation: {type(node).__name__}.")

    # Collect CTE names and subquery aliases so they aren't treated as physical tables
    cte_names: set[str] = set()
    for cte in ast.find_all(exp.CTE):
        if cte.alias_or_name:
            cte_names.add(cte.alias_or_name.lower())

    subquery_aliases: set[str] = set()
    for sub in ast.find_all(exp.Subquery):
        if sub.alias_or_name:
            subquery_aliases.add(sub.alias_or_name.lower())

    allowed_tables = {e.table.lower() for e in semantic_layer.entities.values()}
    db_schema = _fetch_schema_columns(conn)

    # Map table alias -> physical table name where resolvable
    alias_to_table: dict[str, str] = {}
    referenced_tables: list[str] = []

    for tbl in ast.find_all(exp.Table):
        tbl_name = tbl.name.lower()
        if not tbl_name:
            continue
        if tbl_name in cte_names:
            alias_to_table[(tbl.alias_or_name or tbl_name).lower()] = tbl_name
            continue
        if tbl_name not in db_schema:
            raise SQLValidationError(f"Table '{tbl.name}' does not exist in database.")
        if enforce_governed_tables and tbl_name not in allowed_tables:
            raise SQLValidationError(f"Table '{tbl.name}' is not governed by the semantic layer.")
        if tbl_name not in referenced_tables:
            referenced_tables.append(tbl_name)
        alias_to_table[(tbl.alias_or_name or tbl_name).lower()] = tbl_name

    # Verify table-qualified physical columns exist in DuckDB
    for col in ast.find_all(exp.Column):
        if col.table:
            t_key = col.table.lower()
            if t_key in cte_names or t_key in subquery_aliases:
                continue
            phys_table = alias_to_table.get(t_key, t_key)
            if phys_table in cte_names or phys_table in subquery_aliases:
                continue
            if phys_table in db_schema and col.name.lower() not in db_schema[phys_table]:
                raise SQLValidationError(
                    f"Column '{col.name}' does not exist on table '{phys_table}'."
                )

    # Enforce default LIMIT if missing
    if ast.args.get("limit") is None:
        ast = ast.limit(default_limit)

    final_sql = ast.sql(dialect="duckdb", pretty=True)

    # Verify query plan with DuckDB EXPLAIN before execution
    try:
        conn.execute(f"EXPLAIN {final_sql}")
    except Exception as exc:
        raise SQLValidationError(f"DuckDB EXPLAIN failed: {exc}") from exc

    return ValidationResult(
        valid=True,
        sql=final_sql,
        tables_referenced=referenced_tables,
    )
