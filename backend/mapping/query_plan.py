"""Structured QueryPlan Pydantic schemas and runtime Enum builder."""

from __future__ import annotations

from enum import Enum
from typing import Literal, Union

from pydantic import BaseModel, ConfigDict, Field, create_model

from backend.semantic.models import SemanticLayer, TimeGrain

FilterOperator = Literal["=", "!=", ">", ">=", "<", "<=", "in", "not_in", "between", "like"]
RelativeTimeRange = Literal[
    "last_7_days",
    "last_30_days",
    "last_90_days",
    "last_12_months",
    "year_to_date",
    "month_to_date",
    "quarter_to_date",
]
SortDirection = Literal["asc", "desc"]
ScalarValue = Union[str, int, float]


class FilterSpec(BaseModel):
    """A structured filter predicate over a governed dimension."""

    model_config = ConfigDict(extra="forbid")

    dimension: str
    operator: FilterOperator = "="
    value: Union[ScalarValue, list[ScalarValue]]


class TimeRangeSpec(BaseModel):
    """Structured date filter either explicit or relative to the dataset max date."""

    model_config = ConfigDict(extra="forbid")

    start: str | None = Field(default=None, description="Inclusive YYYY-MM-DD start date")
    end: str | None = Field(default=None, description="Inclusive YYYY-MM-DD end date")
    relative: RelativeTimeRange | None = None
    time_dimension: str | None = Field(
        default=None,
        description="Optional governed date dimension name (defaults to order_date).",
    )


class OrderBySpec(BaseModel):
    """Structured sort specification referencing a selected metric, dimension, or time_grain."""

    model_config = ConfigDict(extra="forbid")

    field: str
    direction: SortDirection = "desc"


class AmbiguousTermNote(BaseModel):
    """Ambiguous phrase reported by the mapper when multiple meanings exist."""

    model_config = ConfigDict(extra="forbid")

    term: str
    reason: str
    candidate_fields: list[str] = Field(default_factory=list)


class QueryPlan(BaseModel):
    """Canonical structured analytical query plan referencing semantic-layer names only."""

    model_config = ConfigDict(extra="forbid")

    metrics: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    filters: list[FilterSpec] = Field(default_factory=list)
    time_range: TimeRangeSpec | None = None
    time_grain: TimeGrain | None = None
    order_by: list[OrderBySpec] = Field(default_factory=list)
    limit: int | None = Field(default=None, ge=1, le=10000)
    ambiguous_terms: list[AmbiguousTermNote] = Field(default_factory=list)


def build_query_plan_model(semantic_layer: SemanticLayer) -> type[BaseModel]:
    """Build a QueryPlan Pydantic model whose metric/dimension fields are runtime Enums.

    Because MetricName and DimensionName are Enums constructed directly from the loaded
    semantic layer YAML, the LLM structurally cannot invent unknown metric or dimension names.
    """
    metric_enum = Enum(  # type: ignore[misc]
        "MetricName",
        {name: name for name in semantic_layer.metrics.keys()},
        type=str,
    )
    dimension_enum = Enum(  # type: ignore[misc]
        "DimensionName",
        {name: name for name in semantic_layer.dimensions.keys()},
        type=str,
    )
    date_dims = {
        name: name
        for name, dim in semantic_layer.dimensions.items()
        if dim.data_type == "date"
    }
    date_dim_enum = Enum("DateDimensionName", date_dims, type=str)  # type: ignore[misc]
    time_grain_enum = Enum(  # type: ignore[misc]
        "TimeGrainEnum",
        {g: g for g in semantic_layer.time_grains},
        type=str,
    )

    dynamic_filter = create_model(
        "DynamicFilterSpec",
        __config__=ConfigDict(extra="forbid"),
        dimension=(dimension_enum, ...),
        operator=(FilterOperator, "="),
        value=(Union[ScalarValue, list[ScalarValue]], ...),
    )

    dynamic_time_range = create_model(
        "DynamicTimeRangeSpec",
        __config__=ConfigDict(extra="forbid"),
        start=(str | None, None),
        end=(str | None, None),
        relative=(RelativeTimeRange | None, None),
        time_dimension=(date_dim_enum | None, None),
    )

    order_choices = {name: name for name in semantic_layer.metrics.keys()}
    for name in semantic_layer.dimensions.keys():
        order_choices[name] = name
    order_choices["time_period"] = "time_period"
    order_field_enum = Enum("OrderFieldName", order_choices, type=str)  # type: ignore[misc]

    dynamic_order_by = create_model(
        "DynamicOrderBySpec",
        __config__=ConfigDict(extra="forbid"),
        field=(order_field_enum, ...),
        direction=(SortDirection, "desc"),
    )

    return create_model(
        "DynamicQueryPlan",
        __config__=ConfigDict(extra="forbid"),
        metrics=(list[metric_enum], Field(default_factory=list)),
        dimensions=(list[dimension_enum], Field(default_factory=list)),
        filters=(list[dynamic_filter], Field(default_factory=list)),
        time_range=(dynamic_time_range | None, None),
        time_grain=(time_grain_enum | None, None),
        order_by=(list[dynamic_order_by], Field(default_factory=list)),
        limit=(int | None, Field(default=None, ge=1, le=10000)),
        ambiguous_terms=(list[AmbiguousTermNote], Field(default_factory=list)),
    )


def normalize_dynamic_plan(raw_plan: BaseModel) -> QueryPlan:
    """Convert a DynamicQueryPlan instance with Enum values into a plain QueryPlan."""
    data = raw_plan.model_dump(mode="json")
    return QueryPlan.model_validate(data)
