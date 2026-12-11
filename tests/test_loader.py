"""Tests for semantic layer YAML loading and strict reference validation."""

from pathlib import Path

import pytest
import yaml

from backend.semantic.loader import SemanticLayerError, load_semantic_layer


def test_load_default_semantic_layer() -> None:
    sl = load_semantic_layer()
    assert len(sl.entities) == 6
    assert len(sl.joins) == 5
    assert len(sl.metrics) >= 8
    assert len(sl.dimensions) >= 10
    assert "month" in sl.time_grains

    synonyms = sl.synonym_index()
    assert "revenue" in synonyms
    rev_targets = {name for _, name in synonyms["revenue"]}
    assert rev_targets == {"gross_revenue", "net_revenue"}


def test_loader_fails_on_broken_metric_entity(tmp_path: Path) -> None:
    src = yaml.safe_load(
        Path("backend/semantic/semantic_layer.yaml").read_text(encoding="utf-8")
    )
    src["metrics"]["broken_metric"] = {
        "description": "Invalid",
        "entity": "nonexistent_table",
        "sql": "SUM(nonexistent_table.amount)",
    }
    bad_file = tmp_path / "bad_metric.yaml"
    bad_file.write_text(yaml.safe_dump(src), encoding="utf-8")

    with pytest.raises(SemanticLayerError, match="unknown entity 'nonexistent_table'"):
        load_semantic_layer(bad_file)


def test_loader_fails_on_broken_join_reference(tmp_path: Path) -> None:
    src = yaml.safe_load(
        Path("backend/semantic/semantic_layer.yaml").read_text(encoding="utf-8")
    )
    src["joins"].append(
        {
            "name": "bad_join",
            "from": "orders",
            "to": "ghost_entity",
            "on": "orders.id = ghost_entity.id",
            "type": "many_to_one",
        }
    )
    bad_file = tmp_path / "bad_join.yaml"
    bad_file.write_text(yaml.safe_dump(src), encoding="utf-8")

    with pytest.raises(SemanticLayerError, match="unknown 'to' entity 'ghost_entity'"):
        load_semantic_layer(bad_file)


def test_loader_fails_on_non_aggregate_metric(tmp_path: Path) -> None:
    src = yaml.safe_load(
        Path("backend/semantic/semantic_layer.yaml").read_text(encoding="utf-8")
    )
    src["metrics"]["non_agg"] = {
        "description": "Missing aggregate",
        "entity": "orders",
        "sql": "orders.order_total",
    }
    bad_file = tmp_path / "non_agg.yaml"
    bad_file.write_text(yaml.safe_dump(src), encoding="utf-8")

    with pytest.raises(SemanticLayerError, match="must contain an aggregate"):
        load_semantic_layer(bad_file)
