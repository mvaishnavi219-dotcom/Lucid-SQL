"""Unit tests for semantic retriever, runtime Enum QueryPlan, and Pydantic AI mapper."""

import pytest
from pydantic import ValidationError
from pydantic_ai.models.test import TestModel

from backend.config import Settings
from backend.mapping.mapper import MissingAPIKeyError, map_question_to_plan
from backend.mapping.query_plan import build_query_plan_model
from backend.mapping.retriever import retrieve_relevant_definitions
from backend.semantic.loader import load_semantic_layer


def test_dynamic_query_plan_rejects_invented_fields() -> None:
    sl = load_semantic_layer()
    DynamicPlan = build_query_plan_model(sl)

    valid = DynamicPlan.model_validate({"metrics": ["net_revenue"], "dimensions": ["region_name"]})
    assert valid is not None

    with pytest.raises(ValidationError):
        DynamicPlan.model_validate({"metrics": ["invented_metric"]})

    with pytest.raises(ValidationError):
        DynamicPlan.model_validate({"metrics": ["net_revenue"], "dimensions": ["fake_dim"]})


def test_retriever_selects_relevant_metrics_and_dimensions() -> None:
    sl = load_semantic_layer()
    ctx = retrieve_relevant_definitions("Show monthly revenue by product category", sl)
    metric_names = {m.name for m in ctx.metrics}
    dim_names = {d.name for d in ctx.dimensions}

    # Both gross_revenue and net_revenue share the "revenue" synonym so both should be retrieved
    assert "gross_revenue" in metric_names
    assert "net_revenue" in metric_names
    assert "product_category" in dim_names


@pytest.mark.anyio
async def test_mapper_with_test_model_produces_valid_query_plan() -> None:
    sl = load_semantic_layer()
    test_model = TestModel(
        custom_output_args={
            "metrics": ["net_revenue"],
            "dimensions": ["region_name"],
            "filters": [],
            "time_range": None,
            "time_grain": None,
            "order_by": [{"field": "net_revenue", "direction": "desc"}],
            "limit": 10,
            "ambiguous_terms": [],
        }
    )

    plan = await map_question_to_plan(
        question="Top regions by net revenue",
        semantic_layer=sl,
        model_override=test_model,
    )
    assert plan.metrics == ["net_revenue"]
    assert plan.dimensions == ["region_name"]
    assert plan.limit == 10


@pytest.mark.anyio
async def test_mapper_raises_clear_error_when_api_key_missing() -> None:
    sl = load_semantic_layer()
    empty_settings = Settings(OPENAI_API_KEY="", GEMINI_API_KEY="", LLM_PROVIDER="openai")
    with pytest.raises(MissingAPIKeyError, match="OPENAI_API_KEY"):
        await map_question_to_plan(
            question="Show net revenue",
            semantic_layer=sl,
            provider="openai",
            settings=empty_settings,
        )
