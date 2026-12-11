"""Tests for DuckDB seed script and database integrity."""

from pathlib import Path

import duckdb

from data.seed import seed_database


def test_seed_creates_expected_tables_and_traps(tmp_path: Path) -> None:
    db_path = tmp_path / "test_lucid.duckdb"
    counts = seed_database(db_path=db_path)

    assert counts["regions"] == 5
    assert counts["products"] == 60
    assert counts["customers"] == 500
    assert counts["orders"] == 3000
    assert counts["order_items"] > 6000
    assert counts["refunds"] > 300

    conn = duckdb.connect(str(db_path), read_only=True)
    try:
        # Verify gross_revenue vs net_revenue differ cleanly
        gross = conn.execute("SELECT SUM(quantity * unit_price) FROM order_items").fetchone()[0]
        net = conn.execute("SELECT SUM(order_total - discount_amount) FROM orders").fetchone()[0]
        assert gross > net > 0

        # Verify naive join double-counting trap exists in the data
        naive_net = conn.execute(
            """
            SELECT SUM(o.order_total - o.discount_amount)
            FROM orders o
            JOIN order_items oi ON o.order_id = oi.order_id
            """
        ).fetchone()[0]
        assert naive_net > net * 1.5

        # Verify one-to-many refunds also exist
        multi_refund_orders = conn.execute(
            "SELECT COUNT(*) FROM (SELECT order_id FROM refunds GROUP BY order_id HAVING COUNT(*) > 1)"
        ).fetchone()[0]
        assert multi_refund_orders > 0
    finally:
        conn.close()


def test_seed_is_reproducible(tmp_path: Path) -> None:
    db1 = tmp_path / "db1.duckdb"
    db2 = tmp_path / "db2.duckdb"
    c1 = seed_database(db_path=db1)
    c2 = seed_database(db_path=db2)
    assert c1 == c2

    conn1 = duckdb.connect(str(db1), read_only=True)
    conn2 = duckdb.connect(str(db2), read_only=True)
    try:
        r1 = conn1.execute("SELECT SUM(order_total), SUM(discount_amount) FROM orders").fetchone()
        r2 = conn2.execute("SELECT SUM(order_total), SUM(discount_amount) FROM orders").fetchone()
        assert r1 == r2
    finally:
        conn1.close()
        conn2.close()
