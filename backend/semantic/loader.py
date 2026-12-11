"""YAML semantic layer loader with strict cross-reference validation."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import sqlglot
from sqlglot import exp
import yaml

from backend.config import get_settings
from backend.semantic.models import (
    DimensionDef,
    EntityDef,
    JoinDef,
    MetricDef,
    SemanticLayer,
)

_IDENT_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")
_AGG_NODES = (exp.Sum, exp.Count, exp.Avg, exp.Min, exp.Max, exp.AggFunc)


class SemanticLayerError(ValueError):
    """Raised when the semantic layer YAML fails schema or reference validation."""


def _parse_entities(raw_entities: Any) -> dict[str, EntityDef]:
    if not isinstance(raw_entities, dict) or not raw_entities:
        raise SemanticLayerError("Semantic layer must define a non-empty 'entities' mapping.")
    entities: dict[str, EntityDef] = {}
    for name, body in raw_entities.items():
        if not isinstance(body, dict):
            raise SemanticLayerError(f"Entity '{name}' must be a mapping.")
        payload = {"name": name, **body}
        entity = EntityDef.model_validate(payload)
        if not _IDENT_RE.match(entity.table):
            raise SemanticLayerError(f"Entity '{name}' has invalid table name '{entity.table}'.")
        if not _IDENT_RE.match(entity.primary_key):
            raise SemanticLayerError(
                f"Entity '{name}' has invalid primary_key '{entity.primary_key}'."
            )
        if entity.time_column and not _IDENT_RE.match(entity.time_column):
            raise SemanticLayerError(
                f"Entity '{name}' has invalid time_column '{entity.time_column}'."
            )
        entities[name] = entity
    return entities


def _parse_joins(raw_joins: Any, entities: dict[str, EntityDef]) -> list[JoinDef]:
    if not isinstance(raw_joins, list):
        raise SemanticLayerError("Semantic layer 'joins' must be a list.")
    joins: list[JoinDef] = []
    seen_names: set[str] = set()
    for idx, raw_item in enumerate(raw_joins):
        if not isinstance(raw_item, dict):
            raise SemanticLayerError(f"Join at index {idx} must be a mapping.")
        # PyYAML (YAML 1.1) parses unquoted `on:` keys as boolean True.
        item = {("on" if k is True else k): v for k, v in raw_item.items()}
        join_name = item.get("name") or f"{item.get('from', 'unknown')}_to_{item.get('to', 'unknown')}"
        if join_name in seen_names:
            raise SemanticLayerError(f"Duplicate join name '{join_name}'.")
        seen_names.add(join_name)
        join = JoinDef.model_validate({"name": join_name, **item})

        if join.from_entity not in entities:
            raise SemanticLayerError(
                f"Join '{join.name}' references unknown 'from' entity '{join.from_entity}'."
            )
        if join.to_entity not in entities:
            raise SemanticLayerError(
                f"Join '{join.name}' references unknown 'to' entity '{join.to_entity}'."
            )
        if join.from_entity == join.to_entity:
            raise SemanticLayerError(
                f"Join '{join.name}' cannot join entity '{join.from_entity}' to itself."
            )

        left, right = join.parsed_keys()
        join_entities = {join.from_entity, join.to_entity}
        table_to_entity = {entities[e].table: e for e in join_entities}
        left_entity = table_to_entity.get(left[0], left[0])
        right_entity = table_to_entity.get(right[0], right[0])
        if {left_entity, right_entity} != join_entities:
            raise SemanticLayerError(
                f"Join '{join.name}' 'on' clause '{join.on}' must reference "
                f"entities '{join.from_entity}' and '{join.to_entity}'."
            )
        joins.append(join)
    return joins


def _parse_metrics(raw_metrics: Any, entities: dict[str, EntityDef]) -> dict[str, MetricDef]:
    if not isinstance(raw_metrics, dict) or not raw_metrics:
        raise SemanticLayerError("Semantic layer must define a non-empty 'metrics' mapping.")
    metrics: dict[str, MetricDef] = {}
    for name, body in raw_metrics.items():
        if not isinstance(body, dict):
            raise SemanticLayerError(f"Metric '{name}' must be a mapping.")
        if not _IDENT_RE.match(name):
            raise SemanticLayerError(f"Metric '{name}' is not a valid SQL identifier.")
        metric = MetricDef.model_validate({"name": name, **body})
        if metric.entity not in entities:
            raise SemanticLayerError(
                f"Metric '{name}' references unknown entity '{metric.entity}'."
            )
        try:
            expr = sqlglot.parse_one(metric.sql, read="duckdb")
        except Exception as exc:  # pragma: no cover - defensive parse guard
            raise SemanticLayerError(
                f"Metric '{name}' has unparseable SQL '{metric.sql}': {exc}"
            ) from exc
        if not any(isinstance(node, _AGG_NODES) for node in expr.walk()):
            raise SemanticLayerError(
                f"Metric '{name}' SQL '{metric.sql}' must contain an aggregate expression."
            )
        metrics[name] = metric
    return metrics


def _parse_dimensions(raw_dimensions: Any, entities: dict[str, EntityDef]) -> dict[str, DimensionDef]:
    if not isinstance(raw_dimensions, dict) or not raw_dimensions:
        raise SemanticLayerError("Semantic layer must define a non-empty 'dimensions' mapping.")
    dimensions: dict[str, DimensionDef] = {}
    for name, body in raw_dimensions.items():
        if not isinstance(body, dict):
            raise SemanticLayerError(f"Dimension '{name}' must be a mapping.")
        if not _IDENT_RE.match(name):
            raise SemanticLayerError(f"Dimension '{name}' is not a valid SQL identifier.")
        dim = DimensionDef.model_validate({"name": name, **body})
        if dim.entity not in entities:
            raise SemanticLayerError(
                f"Dimension '{name}' references unknown entity '{dim.entity}'."
            )
        if not _IDENT_RE.match(dim.column):
            raise SemanticLayerError(
                f"Dimension '{name}' has invalid column '{dim.column}'."
            )
        dimensions[name] = dim
    return dimensions


def load_semantic_layer(path: Path | str | None = None) -> SemanticLayer:
    """Load, parse, and strictly validate the semantic layer YAML file."""
    target = Path(path) if path else get_settings().resolved_semantic_layer_path
    if not target.exists():
        raise SemanticLayerError(f"Semantic layer file not found: {target}")

    try:
        raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise SemanticLayerError(f"Invalid YAML in {target}: {exc}") from exc

    if not isinstance(raw, dict):
        raise SemanticLayerError(f"Semantic layer root must be a YAML mapping in {target}.")

    entities = _parse_entities(raw.get("entities"))
    joins = _parse_joins(raw.get("joins", []), entities)
    metrics = _parse_metrics(raw.get("metrics"), entities)
    dimensions = _parse_dimensions(raw.get("dimensions"), entities)

    overlap = set(metrics.keys()) & set(dimensions.keys())
    if overlap:
        raise SemanticLayerError(
            f"Names cannot be shared between metrics and dimensions: {sorted(overlap)}"
        )

    time_grains = raw.get("time_grains")
    if not isinstance(time_grains, list) or not time_grains:
        raise SemanticLayerError("Semantic layer must define non-empty 'time_grains'.")

    default_time_entity = raw.get("default_time_entity", "orders")
    if default_time_entity not in entities or not entities[default_time_entity].time_column:
        raise SemanticLayerError(
            f"default_time_entity '{default_time_entity}' must exist and declare a time_column."
        )

    try:
        return SemanticLayer(
            version=str(raw.get("version", "1.0")),
            default_time_entity=default_time_entity,
            time_grains=time_grains,
            entities=entities,
            joins=joins,
            metrics=metrics,
            dimensions=dimensions,
        )
    except Exception as exc:
        raise SemanticLayerError(f"Semantic layer schema validation failed: {exc}") from exc
