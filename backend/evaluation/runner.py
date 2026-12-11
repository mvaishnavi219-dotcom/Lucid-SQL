"""Evaluation runner comparing Lucid SQL against the raw text-to-SQL baseline."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
from pathlib import Path
from typing import Any, Literal

import yaml

from backend.ambiguity.detector import (
    detect_post_mapping_ambiguity,
    detect_pre_mapping_ambiguity,
    normalize_filter_casing,
)
from backend.baseline.text_to_sql import run_baseline_query
from backend.compiler.compiler import compile_query_plan
from backend.compiler.validator import validate_sql
from backend.config import PROJECT_ROOT, Settings, get_settings
from backend.execution.executor import execute_sql, get_readonly_connection
from backend.mapping.mapper import map_question_to_plan
from backend.semantic.models import SemanticLayer

QUESTIONS_PATH = PROJECT_ROOT / "backend" / "evaluation" / "questions.yaml"
LAST_RUN_PATH = PROJECT_ROOT / "backend" / "evaluation" / "last_run.json"


def load_questions(path: Path | str | None = None) -> list[dict[str, Any]]:
    """Load benchmark questions and gold SQL from YAML."""
    target = Path(path) if path else QUESTIONS_PATH
    data = yaml.safe_load(target.read_text(encoding="utf-8"))
    return list(data.get("questions", []))


def _norm_cell(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return round(float(val), 2)
    s = str(val).strip()
    # Normalize ISO date/timestamp prefixes when DATE_TRUNC vs DATE differ slightly
    if len(s) == 19 and s.endswith("T00:00:00"):
        return s[:10]
    if len(s) == 19 and s.endswith(" 00:00:00"):
        return s[:10]
    try:
        return round(float(s), 2)
    except ValueError:
        return s.lower()


def compare_result_sets(
    actual_rows: list[list[Any]],
    gold_rows: list[list[Any]],
    requires_order: bool = False,
) -> bool:
    """Compare query results with float tolerance and optional order sensitivity."""
    if len(actual_rows) != len(gold_rows):
        return False
    if not gold_rows:
        return True

    norm_actual = [tuple(_norm_cell(c) for c in row) for row in actual_rows]
    norm_gold = [tuple(_norm_cell(c) for c in row) for row in gold_rows]

    def _rows_close(r1: tuple[Any, ...], r2: tuple[Any, ...]) -> bool:
        if len(r1) != len(r2):
            return False
        for a, b in zip(r1, r2):
            if isinstance(a, float) and isinstance(b, float):
                tol = max(0.05, abs(b) * 1e-4)
                if abs(a - b) > tol:
                    return False
            elif a != b:
                return False
        return True

    if requires_order:
        return all(_rows_close(a, b) for a, b in zip(norm_actual, norm_gold))

    # Order-insensitive multiset matching
    unmatched = list(norm_actual)
    for g_row in norm_gold:
        match_idx = next((i for i, a_row in enumerate(unmatched) if _rows_close(a_row, g_row)), None)
        if match_idx is None:
            return False
        unmatched.pop(match_idx)
    return True


def _row_signature(rows: list[list[Any]]) -> str:
    norm = sorted(tuple(str(_norm_cell(c)) for c in r) for r in rows)
    return json.dumps(norm)


async def _evaluate_semantic_single(
    question: str,
    semantic_layer: SemanticLayer,
    provider: Literal["openai", "gemini"],
    cfg: Settings,
) -> dict[str, Any]:
    pre_amb = detect_pre_mapping_ambiguity(question, semantic_layer)
    if pre_amb.is_ambiguous:
        return {
            "status": "clarification",
            "term": pre_amb.term,
            "sql": "",
            "rows": [],
            "valid": True,
            "error": None,
        }

    try:
        plan = await map_question_to_plan(
            question=question,
            semantic_layer=semantic_layer,
            provider=provider,
            settings=cfg,
        )
    except Exception as exc:
        return {
            "status": "error",
            "term": None,
            "sql": "",
            "rows": [],
            "valid": False,
            "error": str(exc),
        }

    post_amb = detect_post_mapping_ambiguity(question, plan, semantic_layer)
    if post_amb.is_ambiguous:
        return {
            "status": "clarification",
            "term": post_amb.term,
            "sql": "",
            "rows": [],
            "valid": True,
            "error": None,
        }

    try:
        plan = normalize_filter_casing(plan, semantic_layer)
        compiled = compile_query_plan(plan, semantic_layer)
        conn = get_readonly_connection(cfg.resolved_duckdb_path)
        try:
            validated = validate_sql(
                compiled.sql,
                semantic_layer=semantic_layer,
                conn=conn,
                default_limit=cfg.default_limit,
            )
        finally:
            conn.close()
        exec_res = execute_sql(validated.sql, db_path=cfg.resolved_duckdb_path)
        return {
            "status": "answer",
            "term": None,
            "sql": validated.sql,
            "rows": exec_res.rows,
            "valid": True,
            "error": None,
        }
    except Exception as exc:
        return {
            "status": "error",
            "term": None,
            "sql": "",
            "rows": [],
            "valid": False,
            "error": str(exc),
        }


def _stratified_sample(questions: list[dict[str, Any]], max_questions: int) -> list[dict[str, Any]]:
    """Select a balanced sample across easy, medium, hard, and ambiguous tiers."""
    if max_questions >= len(questions):
        return questions
    by_tier: dict[str, list[dict[str, Any]]] = {}
    for q in questions:
        by_tier.setdefault(q["difficulty"], []).append(q)
    tiers = [t for t in ("easy", "medium", "hard", "ambiguous") if by_tier.get(t)]
    selected: list[dict[str, Any]] = []
    idx = 0
    while len(selected) < max_questions and any(by_tier.values()):
        tier = tiers[idx % len(tiers)]
        if by_tier[tier]:
            selected.append(by_tier[tier].pop(0))
        idx += 1
    return selected


async def run_evaluation(
    semantic_layer: SemanticLayer,
    provider: Literal["openai", "gemini"] | None = None,
    settings: Settings | None = None,
    questions_path: Path | str | None = None,
    output_path: Path | str | None = None,
    max_questions: int | None = None,
    run_baseline: bool = True,
    repeat_count: int = 5,
) -> dict[str, Any]:
    """Run full benchmark suite and persist summary + per-question trace to JSON."""
    cfg = settings or get_settings()
    active_provider = cfg.resolve_active_provider(provider)
    questions = load_questions(questions_path)
    if max_questions is not None:
        questions = _stratified_sample(questions, max_questions)

    per_question: list[dict[str, Any]] = []
    paraphrase_sigs: dict[str, dict[str, list[str]]] = {"semantic": {}, "baseline": {}}

    sem_consistency_scores: list[bool] = []
    base_consistency_scores: list[bool] = []

    for item in questions:
        qid = item["id"]
        difficulty = item["difficulty"]
        question = item["question"]
        requires_order = bool(item.get("requires_order", False))
        gold_sql = item.get("gold_sql")

        gold_rows: list[list[Any]] = []
        if gold_sql:
            gold_res = execute_sql(gold_sql, db_path=cfg.resolved_duckdb_path)
            gold_rows = gold_res.rows

        # Semantic Layer evaluation
        sem_out = await _evaluate_semantic_single(question, semantic_layer, active_provider, cfg)
        if active_provider == "gemini" and difficulty != "ambiguous":
            await asyncio.sleep(2.0)
        if difficulty == "ambiguous":
            sem_correct = sem_out["status"] == "clarification"
        else:
            sem_correct = (
                sem_out["status"] == "answer"
                and sem_out["valid"]
                and compare_result_sets(sem_out["rows"], gold_rows, requires_order=requires_order)
            )

        # Baseline evaluation
        if run_baseline:
            base_res = await run_baseline_query(
                question=question,
                provider=active_provider,
                db_path=cfg.resolved_duckdb_path,
                settings=cfg,
            )
            if active_provider == "gemini":
                await asyncio.sleep(2.0)
            base_valid = base_res.valid
            base_sql = base_res.sql
            base_rows = base_res.rows
            base_error = base_res.error
            if difficulty == "ambiguous":
                # Baseline does not detect ambiguity; guessing a SQL query does not clarify
                base_correct = False
            else:
                base_correct = base_valid and compare_result_sets(
                    base_rows, gold_rows, requires_order=requires_order
                )
        else:
            base_valid = False
            base_sql = ""
            base_rows = []
            base_error = "Skipped"
            base_correct = False

        # Paraphrase consistency tracking
        pgroup = item.get("paraphrase_group")
        if pgroup and difficulty != "ambiguous":
            if sem_out["valid"] and sem_out["status"] == "answer":
                paraphrase_sigs["semantic"].setdefault(pgroup, []).append(_row_signature(sem_out["rows"]))
            else:
                paraphrase_sigs["semantic"].setdefault(pgroup, []).append("ERR")
            if run_baseline:
                sig = _row_signature(base_rows) if base_valid else f"ERR:{base_error}"
                paraphrase_sigs["baseline"].setdefault(pgroup, []).append(sig)

        # 5x repeat consistency on designated subset
        sem_repeat_ok: bool | None = None
        base_repeat_ok: bool | None = None
        if item.get("repeat_consistency") and difficulty != "ambiguous":
            sem_sigs = [_row_signature(sem_out["rows"]) if sem_out["valid"] else "ERR"]
            for _ in range(repeat_count - 1):
                rep = await _evaluate_semantic_single(question, semantic_layer, active_provider, cfg)
                sem_sigs.append(_row_signature(rep["rows"]) if rep["valid"] else "ERR")
            sem_repeat_ok = len(set(sem_sigs)) == 1 and "ERR" not in sem_sigs
            sem_consistency_scores.append(sem_repeat_ok)

            if run_baseline:
                base_sigs = [_row_signature(base_rows) if base_valid else f"ERR:{base_error}"]
                for _ in range(repeat_count - 1):
                    brep = await run_baseline_query(
                        question=question,
                        provider=active_provider,
                        db_path=cfg.resolved_duckdb_path,
                        settings=cfg,
                    )
                    base_sigs.append(_row_signature(brep.rows) if brep.valid else f"ERR:{brep.error}")
                base_repeat_ok = len(set(base_sigs)) == 1 and base_valid
                base_consistency_scores.append(base_repeat_ok)

        per_question.append(
            {
                "id": qid,
                "difficulty": difficulty,
                "question": question,
                "semantic": {
                    "correct": sem_correct,
                    "status": sem_out["status"],
                    "valid": sem_out["valid"],
                    "sql": sem_out["sql"],
                    "row_count": len(sem_out["rows"]),
                    "error": sem_out["error"],
                    "repeat_consistent": sem_repeat_ok,
                },
                "baseline": {
                    "correct": base_correct,
                    "valid": base_valid,
                    "sql": base_sql,
                    "row_count": len(base_rows),
                    "error": base_error,
                    "repeat_consistent": base_repeat_ok,
                },
            }
        )

    # Compute aggregate metrics
    non_amb = [q for q in per_question if q["difficulty"] != "ambiguous"]
    amb = [q for q in per_question if q["difficulty"] == "ambiguous"]

    def _pct(num: int, den: int) -> float:
        return round((num / den) * 100.0, 1) if den > 0 else 0.0

    # Include paraphrase agreement in consistency score
    for sig_list in paraphrase_sigs["semantic"].values():
        if len(sig_list) > 1:
            sem_consistency_scores.append(len(set(sig_list)) == 1 and "ERR" not in sig_list)
    for sig_list in paraphrase_sigs["baseline"].values():
        if len(sig_list) > 1:
            base_consistency_scores.append(len(set(sig_list)) == 1 and not any(s.startswith("ERR:") for s in sig_list))

    by_difficulty: dict[str, dict[str, Any]] = {}
    for tier in ("easy", "medium", "hard", "ambiguous"):
        tier_qs = [q for q in per_question if q["difficulty"] == tier]
        by_difficulty[tier] = {
            "count": len(tier_qs),
            "semantic_accuracy": _pct(sum(1 for q in tier_qs if q["semantic"]["correct"]), len(tier_qs)),
            "baseline_accuracy": _pct(sum(1 for q in tier_qs if q["baseline"]["correct"]), len(tier_qs)),
        }

    report = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "provider": active_provider,
        "total_questions": len(per_question),
        "semantic_layer": {
            "execution_accuracy": _pct(sum(1 for q in non_amb if q["semantic"]["correct"]), len(non_amb)),
            "consistency": _pct(sum(1 for x in sem_consistency_scores if x), len(sem_consistency_scores)),
            "invalid_sql_rate": _pct(sum(1 for q in non_amb if not q["semantic"]["valid"]), len(non_amb)),
            "ambiguity_handling_rate": _pct(sum(1 for q in amb if q["semantic"]["correct"]), len(amb)),
        },
        "baseline": {
            "execution_accuracy": _pct(sum(1 for q in non_amb if q["baseline"]["correct"]), len(non_amb)),
            "consistency": _pct(sum(1 for x in base_consistency_scores if x), len(base_consistency_scores)),
            "invalid_sql_rate": _pct(sum(1 for q in non_amb if not q["baseline"]["valid"]), len(non_amb)),
            "ambiguity_handling_rate": _pct(sum(1 for q in amb if q["baseline"]["correct"]), len(amb)),
        },
        "by_difficulty": by_difficulty,
        "results": per_question,
    }

    target_out = Path(output_path) if output_path else LAST_RUN_PATH
    target_out.parent.mkdir(parents=True, exist_ok=True)
    target_out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def load_last_evaluation(path: Path | str | None = None) -> dict[str, Any] | None:
    """Load the most recently persisted evaluation JSON report, or None if unavailable."""
    target = Path(path) if path else LAST_RUN_PATH
    if not target.exists():
        return None
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return None
