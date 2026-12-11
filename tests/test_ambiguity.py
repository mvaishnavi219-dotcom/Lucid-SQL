"""Tests for rule-based and LLM-assisted ambiguity detection."""

from backend.ambiguity.detector import (
    apply_clarification_choice,
    detect_post_mapping_ambiguity,
    detect_pre_mapping_ambiguity,
)
from backend.mapping.query_plan import AmbiguousTermNote, FilterSpec, QueryPlan
from backend.semantic.loader import load_semantic_layer


def test_detects_revenue_synonym_collision() -> None:
    sl = load_semantic_layer()
    res = detect_pre_mapping_ambiguity("Show total revenue by region", sl)
    assert res.is_ambiguous is True
    assert res.term == "revenue"
    option_ids = {opt.id for opt in res.options}
    assert option_ids == {"gross_revenue", "net_revenue"}


def test_explicit_or_remembered_revenue_does_not_trigger_clarification() -> None:
    sl = load_semantic_layer()

    explicit = detect_pre_mapping_ambiguity("Show net revenue by region", sl)
    assert explicit.is_ambiguous is False

    remembered = detect_pre_mapping_ambiguity(
        "Show total revenue by region",
        sl,
        remembered_choices={"revenue": "net_revenue"},
    )
    assert remembered.is_ambiguous is False


def test_detects_vague_time_phrases() -> None:
    sl = load_semantic_layer()
    res = detect_pre_mapping_ambiguity("How many orders did we get recently?", sl)
    assert res.is_ambiguous is True
    assert res.term == "recently"
    assert any(opt.id == "last_30_days" for opt in res.options)

    explicit = detect_pre_mapping_ambiguity("How many orders did we get in Q4 2025?", sl)
    assert explicit.is_ambiguous is False


def test_detects_unknown_filter_value_and_suggests_allowed_values() -> None:
    sl = load_semantic_layer()
    plan = QueryPlan(
        metrics=["order_count"],
        filters=[FilterSpec(dimension="product_category", operator="=", value="Gadgets")],
    )
    res = detect_post_mapping_ambiguity("Orders for Gadgets", plan, sl)
    assert res.is_ambiguous is True
    assert res.term == "Gadgets"
    assert any(opt.label == "Electronics" for opt in res.options)


def test_merges_llm_reported_ambiguity_and_applies_choice() -> None:
    sl = load_semantic_layer()
    plan = QueryPlan(
        metrics=["gross_revenue"],
        dimensions=["region_name"],
        ambiguous_terms=[
            AmbiguousTermNote(
                term="top sales",
                reason="Could refer to gross or net revenue.",
                candidate_fields=["gross_revenue", "net_revenue"],
            )
        ],
    )
    res = detect_post_mapping_ambiguity("Top sales by region", plan, sl)
    assert res.is_ambiguous is True
    assert {o.id for o in res.options} == {"gross_revenue", "net_revenue"}

    updated = apply_clarification_choice(plan, "sales", "net_revenue", sl)
    assert updated.metrics == ["net_revenue"]
    assert updated.ambiguous_terms == []
