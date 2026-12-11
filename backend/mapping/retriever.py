"""Semantic definition retriever for focused prompt construction."""

from __future__ import annotations

import re
from dataclasses import dataclass

from backend.semantic.models import DimensionDef, MetricDef, SemanticLayer

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


@dataclass(frozen=True)
class RetrievedContext:
    """Subset of semantic-layer definitions relevant to a user question."""

    metrics: list[MetricDef]
    dimensions: list[DimensionDef]
    time_grains: list[str]
    prompt_text: str


def _score_text_match(q_norm: str, q_tokens: set[str], candidates: list[str], extra_text: str = "") -> float:
    score = 0.0
    for phrase in candidates:
        p_norm = " ".join(phrase.lower().split())
        if not p_norm:
            continue
        if p_norm in q_norm:
            score += 6.0 + len(p_norm.split())
        p_tokens = _tokens(p_norm)
        overlap = len(q_tokens & p_tokens)
        if overlap:
            score += overlap * 2.0
    desc_tokens = _tokens(extra_text)
    score += len(q_tokens & desc_tokens) * 0.6
    return score


def retrieve_relevant_definitions(
    question: str,
    semantic_layer: SemanticLayer,
    remembered_choices: dict[str, str] | None = None,
    max_metrics: int = 5,
    max_dimensions: int = 6,
) -> RetrievedContext:
    """Select only the metrics and dimensions most relevant to the question."""
    q_norm = " ".join(question.lower().split())
    q_tokens = _tokens(question)
    remembered_targets = set((remembered_choices or {}).values())

    scored_metrics: list[tuple[float, str, MetricDef]] = []
    for name, m in semantic_layer.metrics.items():
        candidates = [name, name.replace("_", " "), *m.synonyms]
        score = _score_text_match(q_norm, q_tokens, candidates, m.description)
        if name in remembered_targets:
            score += 10.0
        scored_metrics.append((score, name, m))

    scored_metrics.sort(key=lambda item: (-item[0], item[1]))
    selected_metrics = [m for score, _, m in scored_metrics[:max_metrics] if score > 0]
    # Include any tied metric at the boundary (e.g. gross_revenue & net_revenue)
    if selected_metrics and len(scored_metrics) > max_metrics:
        cutoff = scored_metrics[max_metrics - 1][0]
        for score, _, m in scored_metrics[max_metrics:]:
            if score > 0 and score == cutoff and m not in selected_metrics:
                selected_metrics.append(m)
    if not selected_metrics:
        selected_metrics = [m for _, _, m in scored_metrics[:min(4, len(scored_metrics))]]

    scored_dims: list[tuple[float, str, DimensionDef]] = []
    for name, d in semantic_layer.dimensions.items():
        candidates = [name, name.replace("_", " "), d.column, *d.synonyms]
        if d.allowed_values:
            candidates.extend(d.allowed_values)
        score = _score_text_match(q_norm, q_tokens, candidates, d.description)
        if name in remembered_targets:
            score += 10.0
        # Boost date dimension when time phrasing appears
        if d.data_type == "date" and any(
            w in q_tokens
            for w in {"month", "monthly", "week", "weekly", "day", "daily", "quarter", "quarterly", "year", "yearly", "trend", "over", "time", "2024", "2025", "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"}
        ):
            score += 3.0
        scored_dims.append((score, name, d))

    scored_dims.sort(key=lambda item: (-item[0], item[1]))
    selected_dims = [d for score, _, d in scored_dims[:max_dimensions] if score > 0]
    if not selected_dims:
        selected_dims = [d for _, _, d in scored_dims[:min(4, len(scored_dims))]]

    lines: list[str] = ["AVAILABLE GOVERNED METRICS:"]
    for m in selected_metrics:
        syns = ", ".join(m.synonyms) if m.synonyms else "none"
        lines.append(
            f"- {m.name} (entity={m.entity}, format={m.format}): {m.description} | synonyms: [{syns}]"
        )

    lines.append("\nAVAILABLE GOVERNED DIMENSIONS:")
    for d in selected_dims:
        syns = ", ".join(d.synonyms) if d.synonyms else "none"
        allowed = f" | allowed_values: {d.allowed_values}" if d.allowed_values else ""
        lines.append(
            f"- {d.name} (entity={d.entity}, type={d.data_type}): {d.description} | synonyms: [{syns}]{allowed}"
        )

    lines.append(f"\nALLOWED TIME GRAINS: {list(semantic_layer.time_grains)}")
    lines.append(
        "DATASET TIME COVERAGE: orders span 2024-01-01 to 2025-12-31 (reference current date: 2025-12-31)."
    )

    return RetrievedContext(
        metrics=selected_metrics,
        dimensions=selected_dims,
        time_grains=list(semantic_layer.time_grains),
        prompt_text="\n".join(lines),
    )
