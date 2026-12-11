"""Ambiguity detector for synonym collisions, vague time phrases, unknown filter values, and LLM notes."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

from backend.mapping.query_plan import FilterSpec, QueryPlan, TimeRangeSpec
from backend.semantic.models import SemanticLayer

VAGUE_TIME_PHRASES: tuple[str, ...] = (
    "recently",
    "lately",
    "this period",
    "current period",
    "past few days",
    "past few weeks",
    "past few months",
    "these days",
    "of late",
    "so far",
)

TIME_RANGE_OPTIONS: list[dict[str, str]] = [
    {
        "id": "last_7_days",
        "label": "Last 7 days",
        "kind": "Time Range",
        "description": "Filter to the most recent 7 days of activity (relative to 2025-12-31).",
        "formula": "order_date BETWEEN 2025-12-25 AND 2025-12-31",
    },
    {
        "id": "last_30_days",
        "label": "Last 30 days",
        "kind": "Time Range",
        "description": "Filter to the most recent 30 days of activity (relative to 2025-12-31).",
        "formula": "order_date BETWEEN 2025-12-02 AND 2025-12-31",
    },
    {
        "id": "last_90_days",
        "label": "Last 90 days",
        "kind": "Time Range",
        "description": "Filter to the trailing 90-day quarter window (relative to 2025-12-31).",
        "formula": "order_date BETWEEN 2025-10-03 AND 2025-12-31",
    },
    {
        "id": "year_to_date",
        "label": "Year to date (2025)",
        "kind": "Time Range",
        "description": "Filter from January 1, 2025 through December 31, 2025.",
        "formula": "order_date BETWEEN 2025-01-01 AND 2025-12-31",
    },
]

_EXPLICIT_TIME_RE = re.compile(
    r"\b(202[0-9]|q[1-4]|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|"
    r"last \d+ (day|days|week|weeks|month|months)|year to date|ytd|mtd|qtd)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ClarificationOption:
    """One selectable governed interpretation returned to the user."""

    id: str
    label: str
    kind: str
    description: str
    formula: str | None = None


@dataclass(frozen=True)
class AmbiguityResult:
    """Result of pre- or post-mapping ambiguity checks."""

    is_ambiguous: bool
    term: str | None = None
    reason: str | None = None
    options: list[ClarificationOption] = field(default_factory=list)


def _human_label(name: str) -> str:
    return " ".join(part.capitalize() for part in name.split("_"))


def _build_field_option(kind: str, field_name: str, sl: SemanticLayer) -> ClarificationOption:
    if kind == "metric" and field_name in sl.metrics:
        m = sl.metrics[field_name]
        return ClarificationOption(
            id=m.name,
            label=_human_label(m.name),
            kind="Metric",
            description=m.description,
            formula=m.sql,
        )
    if kind == "dimension" and field_name in sl.dimensions:
        d = sl.dimensions[field_name]
        return ClarificationOption(
            id=d.name,
            label=_human_label(d.name),
            kind="Dimension",
            description=d.description or f"Column {d.entity}.{d.column}",
            formula=f"{d.entity}.{d.column}",
        )
    return ClarificationOption(
        id=field_name,
        label=_human_label(field_name),
        kind=kind.capitalize(),
        description=f"Governed field '{field_name}'.",
    )


def _question_already_disambiguates(
    q_norm: str,
    targets: list[tuple[str, str]],
    sl: SemanticLayer,
) -> bool:
    """Return True if the question already contains an unambiguous name or unique synonym for one target."""
    syn_index = sl.synonym_index()
    for kind, name in targets:
        spaced = name.replace("_", " ").lower()
        if re.search(rf"\b{re.escape(spaced)}\b", q_norm) or re.search(
            rf"\b{re.escape(name.lower())}\b", q_norm
        ):
            return True
        if kind == "metric" and name in sl.metrics:
            for syn in sl.metrics[name].synonyms:
                s_norm = " ".join(syn.lower().split())
                if len(syn_index.get(s_norm, [])) == 1 and re.search(
                    rf"\b{re.escape(s_norm)}\b", q_norm
                ):
                    return True
        if kind == "dimension" and name in sl.dimensions:
            for syn in sl.dimensions[name].synonyms:
                s_norm = " ".join(syn.lower().split())
                if len(syn_index.get(s_norm, [])) == 1 and re.search(
                    rf"\b{re.escape(s_norm)}\b", q_norm
                ):
                    return True
    return False


def detect_pre_mapping_ambiguity(
    question: str,
    semantic_layer: SemanticLayer,
    remembered_choices: dict[str, str] | None = None,
) -> AmbiguityResult:
    """Run deterministic rule-based checks on the raw user question before/alongside mapping."""
    remembered = {k.lower(): v for k, v in (remembered_choices or {}).items()}
    q_norm = " ".join(question.lower().split())

    # 1. Check synonym collisions (e.g. "revenue" or "sales" -> gross_revenue vs net_revenue)
    syn_index = semantic_layer.synonym_index()
    # Sort longest phrases first so specific phrases take precedence
    colliding_terms = sorted(
        ((term, refs) for term, refs in syn_index.items() if len(refs) > 1),
        key=lambda item: -len(item[0]),
    )
    for term, refs in colliding_terms:
        if term in remembered:
            continue
        if not re.search(rf"\b{re.escape(term)}\b", q_norm):
            continue
        if _question_already_disambiguates(q_norm, refs, semantic_layer):
            continue
        options = [_build_field_option(kind, name, semantic_layer) for kind, name in refs]
        return AmbiguityResult(
            is_ambiguous=True,
            term=term,
            reason=f"The term '{term}' maps to multiple governed definitions in the semantic layer.",
            options=options,
        )

    # 2. Check vague time phrases when no explicit timeframe is provided
    for phrase in VAGUE_TIME_PHRASES:
        if phrase in remembered or "time_range" in remembered:
            continue
        if re.search(rf"\b{re.escape(phrase)}\b", q_norm) and not _EXPLICIT_TIME_RE.search(q_norm):
            options = [
                ClarificationOption(
                    id=opt["id"],
                    label=opt["label"],
                    kind=opt["kind"],
                    description=opt["description"],
                    formula=opt["formula"],
                )
                for opt in TIME_RANGE_OPTIONS
            ]
            return AmbiguityResult(
                is_ambiguous=True,
                term=phrase,
                reason=f"'{phrase}' does not specify an exact date window.",
                options=options,
            )

    return AmbiguityResult(is_ambiguous=False)


def detect_post_mapping_ambiguity(
    question: str,
    plan: QueryPlan,
    semantic_layer: SemanticLayer,
    remembered_choices: dict[str, str] | None = None,
) -> AmbiguityResult:
    """Validate mapped QueryPlan for unknown filter values and LLM-reported ambiguities."""
    remembered = {k.lower(): v for k, v in (remembered_choices or {}).items()}

    # 1. Unknown filter values against YAML allowed_values
    for flt in plan.filters:
        dim = semantic_layer.dimensions.get(flt.dimension)
        if not dim or not dim.allowed_values:
            continue

        allowed_lower = {v.lower(): v for v in dim.allowed_values}
        raw_vals = flt.value if isinstance(flt.value, list) else [flt.value]
        for val in raw_vals:
            val_str = str(val).strip()
            if val_str.lower() in allowed_lower:
                continue
            remembered_key = f"{dim.name}:{val_str}".lower()
            if remembered_key in remembered or val_str.lower() in remembered:
                continue

            ranked = difflib.get_close_matches(val_str, dim.allowed_values, n=4, cutoff=0.0)
            candidates = ranked if ranked else dim.allowed_values[:4]
            options = [
                ClarificationOption(
                    id=f"{dim.name}={cand}",
                    label=cand,
                    kind="Filter Value",
                    description=f"Filter {dim.name} to '{cand}' ({dim.description}).",
                    formula=f"{dim.entity}.{dim.column} = '{cand}'",
                )
                for cand in candidates
            ]
            return AmbiguityResult(
                is_ambiguous=True,
                term=val_str,
                reason=f"'{val_str}' is not a recognized value for {dim.name}.",
                options=options,
            )

    # 2. LLM-reported ambiguous_terms (unless already resolved in remembered_choices)
    for note in plan.ambiguous_terms:
        term_norm = note.term.lower().strip()
        if term_norm in remembered or "time_range" in remembered and term_norm in VAGUE_TIME_PHRASES:
            continue
        # Skip if the question already unambiguously names one of the candidates
        q_norm = " ".join(question.lower().split())
        if any(
            re.search(rf"\b{re.escape(c.replace('_', ' '))}\b", q_norm)
            for c in note.candidate_fields
        ):
            continue

        options: list[ClarificationOption] = []
        for cand in note.candidate_fields:
            if cand in semantic_layer.metrics:
                options.append(_build_field_option("metric", cand, semantic_layer))
            elif cand in semantic_layer.dimensions:
                options.append(_build_field_option("dimension", cand, semantic_layer))

        if not options and term_norm in VAGUE_TIME_PHRASES:
            options = [
                ClarificationOption(**opt)  # type: ignore[arg-type]
                for opt in TIME_RANGE_OPTIONS
            ]

        if len(options) >= 2:
            return AmbiguityResult(
                is_ambiguous=True,
                term=note.term,
                reason=note.reason,
                options=options,
            )

    return AmbiguityResult(is_ambiguous=False)


def normalize_filter_casing(plan: QueryPlan, semantic_layer: SemanticLayer) -> QueryPlan:
    """Normalize filter string values to exact canonical casing from `allowed_values`."""
    updated_filters: list[FilterSpec] = []
    for flt in plan.filters:
        dim = semantic_layer.dimensions.get(flt.dimension)
        if not dim or not dim.allowed_values:
            updated_filters.append(flt)
            continue
        allowed_lower = {v.lower(): v for v in dim.allowed_values}
        if isinstance(flt.value, list):
            new_vals = [allowed_lower.get(str(v).strip().lower(), v) for v in flt.value]
            updated_filters.append(FilterSpec(dimension=flt.dimension, operator=flt.operator, value=new_vals))
        else:
            canon = allowed_lower.get(str(flt.value).strip().lower(), flt.value)
            updated_filters.append(FilterSpec(dimension=flt.dimension, operator=flt.operator, value=canon))

    return plan.model_copy(update={"filters": updated_filters})


def apply_clarification_choice(
    plan: QueryPlan,
    term: str,
    chosen_option: str,
    semantic_layer: SemanticLayer,
) -> QueryPlan:
    """Deterministically apply a user's clarification selection to a QueryPlan."""
    # Case 1: Time range option (last_7_days, last_30_days, etc.)
    time_ids = {opt["id"] for opt in TIME_RANGE_OPTIONS}
    if chosen_option in time_ids:
        return plan.model_copy(
            update={
                "time_range": TimeRangeSpec(relative=chosen_option),  # type: ignore[arg-type]
                "ambiguous_terms": [],
            }
        )

    # Case 2: Filter value option ("dimension=Value")
    if "=" in chosen_option:
        dim_name, val = chosen_option.split("=", 1)
        new_filters = []
        replaced = False
        for flt in plan.filters:
            if flt.dimension == dim_name:
                new_filters.append(FilterSpec(dimension=dim_name, operator=flt.operator, value=val))
                replaced = True
            else:
                new_filters.append(flt)
        if not replaced and dim_name in semantic_layer.dimensions:
            new_filters.append(FilterSpec(dimension=dim_name, operator="=", value=val))
        return plan.model_copy(update={"filters": new_filters, "ambiguous_terms": []})

    # Case 3: Metric disambiguation (e.g. chosen_option is gross_revenue or net_revenue)
    if chosen_option in semantic_layer.metrics:
        syn_index = semantic_layer.synonym_index()
        colliding_metrics = {
            name for kind, name in syn_index.get(term.lower().strip(), []) if kind == "metric"
        }
        new_metrics = [m for m in plan.metrics if m not in colliding_metrics]
        if chosen_option not in new_metrics:
            new_metrics.insert(0, chosen_option)
        new_order = []
        for ob in plan.order_by:
            if ob.field in colliding_metrics:
                new_order.append(ob.model_copy(update={"field": chosen_option}))
            else:
                new_order.append(ob)
        return plan.model_copy(
            update={"metrics": new_metrics, "order_by": new_order, "ambiguous_terms": []}
        )

    # Case 4: Dimension disambiguation
    if chosen_option in semantic_layer.dimensions:
        new_dims = list(plan.dimensions)
        if chosen_option not in new_dims:
            new_dims.append(chosen_option)
        return plan.model_copy(update={"dimensions": new_dims, "ambiguous_terms": []})

    return plan.model_copy(update={"ambiguous_terms": []})
