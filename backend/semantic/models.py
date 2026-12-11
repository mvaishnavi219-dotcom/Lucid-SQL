"""Pydantic models for the governed semantic layer."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

JoinType = Literal["one_to_one", "many_to_one", "one_to_many"]
TimeGrain = Literal["day", "week", "month", "quarter", "year"]
MetricFormat = Literal["currency", "integer", "float", "percent"]
DimensionType = Literal["string", "date", "number"]

_JOIN_ON_RE = re.compile(
    r"^\s*([a-zA-Z_][a-zA-Z0-9_]*)\.([a-zA-Z_][a-zA-Z0-9_]*)\s*=\s*"
    r"([a-zA-Z_][a-zA-Z0-9_]*)\.([a-zA-Z_][a-zA-Z0-9_]*)\s*$"
)


class EntityDef(BaseModel):
    """A physical warehouse table registered in the semantic layer."""

    model_config = ConfigDict(extra="forbid")

    name: str
    table: str
    primary_key: str
    time_column: str | None = None
    description: str = ""


class JoinDef(BaseModel):
    """A directed join relationship between two semantic entities."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    name: str
    from_entity: str = Field(alias="from")
    to_entity: str = Field(alias="to")
    on: str
    type: JoinType
    description: str = ""

    def parsed_keys(self) -> tuple[tuple[str, str], tuple[str, str]]:
        """Parse `left.col = right.col` into ((entity, col), (entity, col))."""
        match = _JOIN_ON_RE.match(self.on)
        if not match:
            raise ValueError(
                f"Join '{self.name}' has invalid 'on' clause '{self.on}'. "
                "Expected '<entity>.<col> = <entity>.<col>'."
            )
        left = (match.group(1), match.group(2))
        right = (match.group(3), match.group(4))
        return left, right


class MetricDef(BaseModel):
    """A governed aggregate metric definition."""

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    entity: str
    sql: str
    synonyms: list[str] = Field(default_factory=list)
    format: MetricFormat = "float"

    @field_validator("synonyms")
    @classmethod
    def _clean_synonyms(cls, values: list[str]) -> list[str]:
        return [v.strip() for v in values if v and v.strip()]


class DimensionDef(BaseModel):
    """A governed grouping/filtering attribute."""

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str = ""
    entity: str
    column: str
    synonyms: list[str] = Field(default_factory=list)
    allowed_values: list[str] | None = None
    data_type: DimensionType = "string"

    @field_validator("synonyms")
    @classmethod
    def _clean_synonyms(cls, values: list[str]) -> list[str]:
        return [v.strip() for v in values if v and v.strip()]


class SemanticLayer(BaseModel):
    """Complete validated semantic layer specification."""

    model_config = ConfigDict(extra="forbid")

    version: str = "1.0"
    default_time_entity: str = "orders"
    time_grains: list[TimeGrain]
    entities: dict[str, EntityDef]
    joins: list[JoinDef]
    metrics: dict[str, MetricDef]
    dimensions: dict[str, DimensionDef]

    def synonym_index(self) -> dict[str, list[tuple[Literal["metric", "dimension"], str]]]:
        """Build normalized synonym -> [(kind, canonical_name)] lookup index."""
        index: dict[str, list[tuple[Literal["metric", "dimension"], str]]] = {}

        def _add(term: str, kind: Literal["metric", "dimension"], name: str) -> None:
            norm = " ".join(term.lower().strip().split())
            if not norm:
                return
            bucket = index.setdefault(norm, [])
            if (kind, name) not in bucket:
                bucket.append((kind, name))

        for m_name, m in self.metrics.items():
            _add(m_name.replace("_", " "), "metric", m_name)
            _add(m_name, "metric", m_name)
            for syn in m.synonyms:
                _add(syn, "metric", m_name)

        for d_name, d in self.dimensions.items():
            _add(d_name.replace("_", " "), "dimension", d_name)
            _add(d_name, "dimension", d_name)
            for syn in d.synonyms:
                _add(syn, "dimension", d_name)

        return index

    def to_api_dict(self) -> dict:
        """Serialize semantic layer for frontend inspection."""
        return {
            "version": self.version,
            "default_time_entity": self.default_time_entity,
            "time_grains": list(self.time_grains),
            "entities": [e.model_dump() for e in self.entities.values()],
            "joins": [j.model_dump(by_alias=True) for j in self.joins],
            "metrics": [m.model_dump() for m in self.metrics.values()],
            "dimensions": [d.model_dump() for d in self.dimensions.values()],
            "synonyms": {
                term: [{"kind": kind, "name": name} for kind, name in refs]
                for term, refs in sorted(self.synonym_index().items())
            },
        }
