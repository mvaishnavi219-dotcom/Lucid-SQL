"""Tests for benchmark question bank (60+ questions) and evaluation comparison logic."""

from pathlib import Path

from backend.evaluation.runner import compare_result_sets, load_questions
from backend.execution.executor import execute_sql
from data.seed import seed_database


def test_questions_yaml_has_60_plus_valid_gold_queries(tmp_path: Path) -> None:
    db_path = tmp_path / "eval_test.duckdb"
    seed_database(db_path=db_path)

    questions = load_questions()
    assert len(questions) >= 60

    tiers = {q["difficulty"] for q in questions}
    assert tiers == {"easy", "medium", "hard", "ambiguous"}

    for q in questions:
        if q["difficulty"] == "ambiguous":
            assert q["gold_sql"] is None
            assert q.get("expected_ambiguity_term")
        else:
            res = execute_sql(q["gold_sql"], db_path=db_path)
            assert res.row_count >= 1, f"Gold SQL for {q['id']} returned 0 rows"


def test_compare_result_sets_order_and_float_tolerance() -> None:
    gold = [["Europe", 1234.567], ["APAC", 999.0]]
    reordered = [["APAC", 999.01], ["Europe", 1234.57]]

    assert compare_result_sets(reordered, gold, requires_order=False) is True
    assert compare_result_sets(reordered, gold, requires_order=True) is False
    assert compare_result_sets([["Europe", 1234.57], ["APAC", 999.0]], gold, requires_order=True) is True
    assert compare_result_sets([["Europe", 500.0], ["APAC", 999.0]], gold, requires_order=False) is False
