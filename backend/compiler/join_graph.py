"""Deterministic BFS join-path resolver with direction-aware cardinality."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from backend.semantic.models import JoinDef, JoinType, SemanticLayer


class JoinPathError(ValueError):
    """Raised when entities cannot be connected via the governed join graph."""


@dataclass(frozen=True)
class JoinStep:
    """A single directed join traversal from `from_entity` to `to_entity`."""

    join_name: str
    from_entity: str
    to_entity: str
    from_column: str
    to_column: str
    cardinality: JoinType

    @property
    def is_expanding(self) -> bool:
        """Return True if traversing this step can multiply rows of `from_entity`."""
        return self.cardinality == "one_to_many"


def _invert_cardinality(cardinality: JoinType) -> JoinType:
    if cardinality == "one_to_many":
        return "many_to_one"
    if cardinality == "many_to_one":
        return "one_to_many"
    return "one_to_one"


class JoinGraph:
    """Undirected entity join graph supporting deterministic BFS shortest paths."""

    def __init__(self, semantic_layer: SemanticLayer) -> None:
        self.semantic_layer = semantic_layer
        self._adj: dict[str, list[JoinStep]] = {name: [] for name in semantic_layer.entities}
        for join in semantic_layer.joins:
            self._register_join(join)

    def _register_join(self, join: JoinDef) -> None:
        (left_ent, left_col), (right_ent, right_col) = join.parsed_keys()
        table_to_ent = {
            ent.table: name for name, ent in self.semantic_layer.entities.items()
        }
        left_entity = table_to_ent.get(left_ent, left_ent)
        right_entity = table_to_ent.get(right_ent, right_ent)

        if left_entity == join.from_entity and right_entity == join.to_entity:
            from_col, to_col = left_col, right_col
        else:
            from_col, to_col = right_col, left_col

        forward = JoinStep(
            join_name=join.name,
            from_entity=join.from_entity,
            to_entity=join.to_entity,
            from_column=from_col,
            to_column=to_col,
            cardinality=join.type,
        )
        backward = JoinStep(
            join_name=join.name,
            from_entity=join.to_entity,
            to_entity=join.from_entity,
            from_column=to_col,
            to_column=from_col,
            cardinality=_invert_cardinality(join.type),
        )
        self._adj[join.from_entity].append(forward)
        self._adj[join.to_entity].append(backward)

        # Keep adjacency lists deterministically sorted by destination entity
        self._adj[join.from_entity].sort(key=lambda s: (s.to_entity, s.join_name))
        self._adj[join.to_entity].sort(key=lambda s: (s.to_entity, s.join_name))

    def find_path(self, source: str, target: str) -> list[JoinStep]:
        """Return deterministic BFS shortest path of JoinSteps from `source` to `target`."""
        if source not in self._adj:
            raise JoinPathError(f"Unknown source entity '{source}'.")
        if target not in self._adj:
            raise JoinPathError(f"Unknown target entity '{target}'.")
        if source == target:
            return []

        queue: deque[tuple[str, list[JoinStep]]] = deque([(source, [])])
        visited: set[str] = {source}

        while queue:
            current, path = queue.popleft()
            for step in self._adj[current]:
                if step.to_entity in visited:
                    continue
                next_path = [*path, step]
                if step.to_entity == target:
                    return next_path
                visited.add(step.to_entity)
                queue.append((step.to_entity, next_path))

        raise JoinPathError(
            f"No join path exists between '{source}' and '{target}' in semantic layer."
        )

    def path_is_safe(self, source: str, target: str) -> bool:
        """Return True if shortest path from `source` to `target` has no 1:N expansion."""
        return not any(step.is_expanding for step in self.find_path(source, target))

    def resolve_join_tree(self, base_entity: str, target_entities: set[str]) -> list[JoinStep]:
        """Return ordered unique JoinSteps connecting `base_entity` to all `target_entities`."""
        joined: set[str] = {base_entity}
        ordered_steps: list[JoinStep] = []

        for target in sorted(target_entities):
            if target in joined:
                continue
            path = self.find_path(base_entity, target)
            for step in path:
                if step.to_entity not in joined:
                    ordered_steps.append(step)
                    joined.add(step.to_entity)

        return ordered_steps
