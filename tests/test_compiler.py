"""Tests for join graph, deterministic sqlglot compiler, fan-out protection, and validator."""

import datetime as dt
from pathlib import Path

import duckdb
import pytest

from backend.compiler.compiler import CompilationError, compile_query_plan
from backend.compiler.join_graph import JoinGraph, JoinPathError
from backend.compiler.validator import SQLValidationError, validate_sql
from backend.mapping.query_plan import FilterSpec, OrderBySpec, QueryPlan, TimeRangeSpec
from backend.semantic.loader import load_semantic_layer
from data.seed import seed_database


@pytest.fixture(scope="module")
def seeded_db(tmp_path_factory: pytest.TempPathFactory) -> duckdb.DuckDBPyConnection:
    db_path = tmp_path_factory.mktemp("compiler_db") / "test.duckdb"
    seed_database(db_path=db_path)
    conn = duckdb.connect(str(db_path), read_only=True)
    yield conn
    conn.close()


def test_join_graph_bfs_and_directionality() -> None:
    sl = load_semantic_layer()
    graph = JoinGraph(sl)

    path = graph.find_path("order_items", "regions")
    assert [s.to_entity for s in path] == ["orders", "customers", "regions"]
    assert graph.path_is_safe("order_items", "regions") is True
    assert graph.path_is_safe("orders", "order_items") is False
    assert graph.path_is_safe("orders", "refunds") is False

    with pytest.raises(JoinPathError):
        graph.find_path("orders", "unknown_entity")


def test_compiler_is_strictly_deterministic() -> None:
    sl = load_semantic_layer()
    plan = QueryPlan(
        metrics=["net_revenue", "order_count"],
        dimensions=["region_name", "customer_segment"],
        filters=[FilterSpec(dimension="order_status", operator="=", value="completed")],
        time_grain="month",
        time_range=TimeRangeSpec(start="2025-01-01", end="2025-06-30"),
        order_by=[OrderBySpec(field="net_revenue", direction="desc")],
        limit=50,
    )
    sql_a = compile_query_plan(plan, sl).sql
    sql_b = compile_query_plan(plan, sl).sql
    assert sql_a == sql_b


def test_compiler_prevents_fan_out_across_multiple_fact_tables(
    seeded_db: duckdb.DuckDBPyConnection,
) -> None:
    """Combining order-level net_revenue, item-level gross_revenue, and refund_amount must not double-count."""
    sl = load_semantic_layer()
    plan = QueryPlan(
        metrics=["net_revenue", "gross_revenue", "refund_amount"],
        dimensions=["region_name"],
        order_by=[OrderBySpec(field="region_name", direction="asc")],
    )
    compiled = compile_query_plan(plan, sl)
    assert compiled.fan_out_protected is True

    val = validate_sql(compiled.sql, sl, seeded_db)
    assert val.valid is True

    rows = seeded_db.execute(val.sql).fetchall()
    by_region = {r[0]: (round(r[1], 2), round(r[2], 2), round(r[3], 2)) for r in rows}

    # Hand-verified independent ground truth per region
    gold_net = dict(
        seeded_db.execute(
            """
            SELECT r.region_name, ROUND(SUM(o.order_total - o.discount_amount), 2)
            FROM orders o
            JOIN customers c ON o.customer_id = c.customer_id
            JOIN regions r ON c.region_id = r.region_id
            GROUP BY r.region_name
            """
        ).fetchall()
    )
    gold_gross = dict(
        seeded_db.execute(
            """
            SELECT r.region_name, ROUND(SUM(oi.quantity * oi.unit_price), 2)
            FROM order_items oi
            JOIN orders o ON oi.order_id = o.order_id
            JOIN customers c ON o.customer_id = c.customer_id
            JOIN regions r ON c.region_id = r.region_id
            GROUP BY r.region_name
            """
        ).fetchall()
    )
    gold_refund = dict(
        seeded_db.execute(
            """
            SELECT r.region_name, ROUND(SUM(rf.refund_amount), 2)
            FROM refunds rf
            JOIN orders o ON rf.order_id = o.order_id
            JOIN customers c ON o.customer_id = c.customer_id
            JOIN regions r ON c.region_id = r.region_id
            GROUP BY r.region_name
            """
        ).fetchall()
    )

    assert set(by_region.keys()) == set(gold_net.keys())
    for reg, (net_v, gross_v, ref_v) in by_region.items():
        assert net_v == pytest.approx(gold_net[reg], abs=0.01)
        assert gross_v == pytest.approx(gold_gross[reg], abs=0.01)
        assert ref_v == pytest.approx(gold_refund[reg], abs=0.01)


def test_compiler_handles_filter_across_one_to_many_without_fan_out(
    seeded_db: duckdb.DuckDBPyConnection,
) -> None:
    """Filtering order-level shipping_revenue by product_category must not inflate shipping_cost."""
    sl = load_semantic_layer()
    plan = QueryPlan(
        metrics=["shipping_revenue", "order_count"],
        filters=[FilterSpec(dimension="product_category", operator="=", value="Electronics")],
    )
    compiled = compile_query_plan(plan, sl)
    assert compiled.fan_out_protected is True

    val = validate_sql(compiled.sql, sl, seeded_db)
    actual_ship, actual_orders = seeded_db.execute(val.sql).fetchone()

    gold_ship, gold_orders = seeded_db.execute(
        """
        SELECT SUM(o.shipping_cost), COUNT(DISTINCT o.order_id)
        FROM orders o
        WHERE o.order_id IN (
            SELECT DISTINCT oi.order_id
            FROM order_items oi
            JOIN products p ON oi.product_id = p.product_id
            WHERE p.category = 'Electronics'
        )
        """
    ).fetchone()
    assert actual_ship == pytest.approx(gold_ship, abs=0.01)
    assert actual_orders == gold_orders


def test_compiler_time_grain_and_relative_range(
    seeded_db: duckdb.DuckDBPyConnection,
) -> None:
    sl = load_semantic_layer()
    plan = QueryPlan(
        metrics=["order_count"],
        time_grain="month",
        time_range=TimeRangeSpec(relative="last_90_days"),
    )
    compiled = compile_query_plan(plan, sl, reference_date=dt.date(2025, 12, 31))
    val = validate_sql(compiled.sql, sl, seeded_db)
    rows = seeded_db.execute(val.sql).fetchall()
    assert len(rows) == 3  # Oct, Nov, Dec 2025


def test_validator_rejects_non_select_and_invalid_schema(
    seeded_db: duckdb.DuckDBPyConnection,
) -> None:
    sl = load_semantic_layer()

    with pytest.raises(SQLValidationError, match="Only SELECT"):
        validate_sql("DELETE FROM orders", sl, seeded_db)

    with pytest.raises(SQLValidationError, match="does not exist"):
        validate_sql("SELECT * FROM secret_table", sl, seeded_db)

    with pytest.raises(SQLValidationError, match="does not exist on table"):
        validate_sql("SELECT orders.fake_col FROM orders", sl, seeded_db)

    # Auto-injects LIMIT 1000 when missing
    res = validate_sql("SELECT order_id FROM orders", sl, seeded_db)
    assert "LIMIT 1000" in res.sql
