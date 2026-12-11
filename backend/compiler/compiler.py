"""Deterministic sqlglot AST compiler for QueryPlan -> DuckDB SQL.

No LLM is ever called here. Identical QueryPlans always produce byte-identical SQL.
Automatically prevents fan-out double-counting by pre-aggregating each metric entity
in an isolated CTE (using deduplicated dimension bridges / semi-joins when a filter or
dimension crosses a one-to-many boundary) before joining on the shared output grain.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import datetime as dt

import sqlglot
from sqlglot import exp

from backend.compiler.join_graph import JoinGraph, JoinStep
from backend.mapping.query_plan import FilterSpec, QueryPlan, TimeRangeSpec
from backend.semantic.models import DimensionDef, MetricDef, SemanticLayer


class CompilationError(ValueError):
    """Raised when a QueryPlan cannot be deterministically compiled."""


@dataclass(frozen=True)
class CompiledQuery:
    """Result of deterministic QueryPlan compilation."""

    sql: str
    join_path: list[str]
    definitions_used: dict[str, dict]
    fan_out_protected: bool = False
    warnings: list[str] = field(default_factory=list)


def _literal_expr(value: str | int | float) -> exp.Expression:
    if isinstance(value, bool):
        return exp.Boolean(this=value)
    if isinstance(value, (int, float)):
        return exp.Literal.number(value)
    return exp.Literal.string(str(value))


def _col(table_or_alias: str, column: str) -> exp.Column:
    return exp.column(column, table=table_or_alias)


def _date_trunc_expr(grain: str, table_name: str, column_name: str) -> exp.Expression:
    return exp.Anonymous(
        this="DATE_TRUNC",
        expressions=[exp.Literal.string(grain), _col(table_name, column_name)],
    )


def _build_filter_predicate(
    flt: FilterSpec,
    dim: DimensionDef,
    table_alias: str,
) -> exp.Expression:
    col_expr = _col(table_alias, dim.column)
    op = flt.operator
    val = flt.value

    if op in ("in", "not_in"):
        items = val if isinstance(val, list) else [val]
        in_expr = exp.In(this=col_expr, expressions=[_literal_expr(v) for v in items])
        return exp.Not(this=in_expr) if op == "not_in" else in_expr

    if op == "between":
        if not isinstance(val, list) or len(val) != 2:
            raise CompilationError(
                f"Filter 'between' on '{flt.dimension}' requires a 2-element list."
            )
        return exp.Between(
            this=col_expr,
            low=_literal_expr(val[0]),
            high=_literal_expr(val[1]),
        )

    if isinstance(val, list):
        raise CompilationError(
            f"Scalar operator '{op}' on '{flt.dimension}' cannot take a list value."
        )

    lit = _literal_expr(val)
    if op == "=":
        return exp.EQ(this=col_expr, expression=lit)
    if op == "!=":
        return exp.NEQ(this=col_expr, expression=lit)
    if op == ">":
        return exp.GT(this=col_expr, expression=lit)
    if op == ">=":
        return exp.GTE(this=col_expr, expression=lit)
    if op == "<":
        return exp.LT(this=col_expr, expression=lit)
    if op == "<=":
        return exp.LTE(this=col_expr, expression=lit)
    if op == "like":
        return exp.ILike(this=col_expr, expression=lit)

    raise CompilationError(f"Unsupported filter operator '{op}'.")


def _resolve_relative_dates(
    relative: str,
    reference_date: dt.date,
) -> tuple[dt.date, dt.date]:
    if relative == "last_7_days":
        return reference_date - dt.timedelta(days=6), reference_date
    if relative == "last_30_days":
        return reference_date - dt.timedelta(days=29), reference_date
    if relative == "last_90_days":
        return reference_date - dt.timedelta(days=89), reference_date
    if relative == "last_12_months":
        return reference_date - dt.timedelta(days=364), reference_date
    if relative == "year_to_date":
        return dt.date(reference_date.year, 1, 1), reference_date
    if relative == "month_to_date":
        return dt.date(reference_date.year, reference_date.month, 1), reference_date
    if relative == "quarter_to_date":
        q_month = ((reference_date.month - 1) // 3) * 3 + 1
        return dt.date(reference_date.year, q_month, 1), reference_date
    raise CompilationError(f"Unsupported relative time range '{relative}'.")


def _build_time_range_predicates(
    time_range: TimeRangeSpec,
    entity_table: str,
    time_column: str,
    reference_date: dt.date,
) -> list[exp.Expression]:
    col_expr = _col(entity_table, time_column)
    predicates: list[exp.Expression] = []

    start_str = time_range.start
    end_str = time_range.end
    if time_range.relative and not (start_str or end_str):
        s_date, e_date = _resolve_relative_dates(time_range.relative, reference_date)
        start_str = s_date.isoformat()
        end_str = e_date.isoformat()

    if start_str:
        predicates.append(
            exp.GTE(this=col_expr, expression=exp.Cast(this=exp.Literal.string(start_str), to=exp.DataType.build("DATE")))
        )
    if end_str:
        predicates.append(
            exp.LTE(this=col_expr, expression=exp.Cast(this=exp.Literal.string(end_str), to=exp.DataType.build("DATE")))
        )
    return predicates


def _resolve_time_dimension(
    plan: QueryPlan,
    semantic_layer: SemanticLayer,
) -> tuple[str, str]:
    """Return (entity_name, column_name) for time_grain / time_range."""
    if plan.time_range and plan.time_range.time_dimension:
        dim_name = plan.time_range.time_dimension
        if dim_name not in semantic_layer.dimensions:
            raise CompilationError(f"Unknown time_dimension '{dim_name}'.")
        dim = semantic_layer.dimensions[dim_name]
        return dim.entity, dim.column

    # Prefer a date dimension explicitly included in plan.dimensions
    for dim_name in plan.dimensions:
        dim = semantic_layer.dimensions[dim_name]
        if dim.data_type == "date":
            return dim.entity, dim.column

    # Fallback to semantic layer default_time_entity (e.g. orders.order_date)
    default_ent = semantic_layer.entities[semantic_layer.default_time_entity]
    assert default_ent.time_column is not None
    return default_ent.name, default_ent.time_column


def _rewrite_metric_ast(metric: MetricDef, semantic_layer: SemanticLayer) -> exp.Expression:
    """Parse governed metric SQL and verify table qualifiers match physical entity tables."""
    expr = sqlglot.parse_one(metric.sql, read="duckdb")
    entity_table = semantic_layer.entities[metric.entity].table
    for col in expr.find_all(exp.Column):
        if col.table and col.table == metric.entity and entity_table != metric.entity:
            col.set("table", exp.to_identifier(entity_table))
    return expr


def _build_join_node(step: JoinStep, semantic_layer: SemanticLayer) -> exp.Join:
    from_table = semantic_layer.entities[step.from_entity].table
    to_table = semantic_layer.entities[step.to_entity].table
    return exp.Join(
        this=exp.to_table(to_table),
        on=exp.EQ(
            this=_col(from_table, step.from_column),
            expression=_col(to_table, step.to_column),
        ),
        kind="INNER",
    )


def _compile_single_entity_cte(
    cte_alias: str,
    base_entity: str,
    metrics: list[MetricDef],
    group_dims: list[DimensionDef],
    include_time_grain: str | None,
    time_entity: str,
    time_col: str,
    filters: list[FilterSpec],
    time_range: TimeRangeSpec | None,
    reference_date: dt.date,
    semantic_layer: SemanticLayer,
    graph: JoinGraph,
) -> tuple[exp.Select, list[str], bool]:
    """Build a SELECT (used directly or as a CTE) anchored at `base_entity`.

    Any dimensions or filters whose path from `base_entity` crosses a `one_to_many` edge
    are handled via deduplicated bridge subqueries / EXISTS semi-joins so `base_entity`
    rows are never multiplied.
    """
    base_table = semantic_layer.entities[base_entity].table
    direct_entities: set[str] = {base_entity}
    bridge_steps: list[JoinStep] = []
    used_fan_out_protection = False

    # Classify required attribute entities into safe direct joins vs expanding bridge targets
    required_attr_entities: set[str] = {d.entity for d in group_dims}
    for flt in filters:
        required_attr_entities.add(semantic_layer.dimensions[flt.dimension].entity)
    if include_time_grain or time_range:
        required_attr_entities.add(time_entity)

    expanding_entities: set[str] = set()
    for ent in sorted(required_attr_entities):
        if ent == base_entity:
            continue
        if graph.path_is_safe(base_entity, ent):
            direct_entities.add(ent)
        else:
            expanding_entities.add(ent)
            used_fan_out_protection = True

    # Build direct joins for safe entities
    safe_join_steps = graph.resolve_join_tree(base_entity, direct_entities)
    join_descriptions = [
        f"{s.from_entity} -> {s.to_entity} ({s.cardinality})" for s in safe_join_steps
    ]

    select_exprs: list[exp.Expression] = []
    group_by_exprs: list[exp.Expression] = []
    dim_table_override: dict[str, str] = {}

    # Handle expanding dimension entities via deduplicated LEFT JOIN bridge
    bridge_joins: list[exp.Join] = []
    expanding_group_dims = [d for d in group_dims if d.entity in expanding_entities]
    if expanding_group_dims:
        base_pk = semantic_layer.entities[base_entity].primary_key
        bridge_alias = f"_bridge_{cte_alias}"
        first_exp_path = graph.find_path(base_entity, expanding_group_dims[0].entity)
        hop0 = first_exp_path[0]
        # Build SELECT DISTINCT hop0.to_column AS pk_col, <dims> FROM hop0.to_entity JOIN ...
        bridge_start = hop0.to_entity
        bridge_start_table = semantic_layer.entities[bridge_start].table
        bridge_targets = {d.entity for d in expanding_group_dims}
        for flt in filters:
            f_ent = semantic_layer.dimensions[flt.dimension].entity
            if f_ent in expanding_entities:
                bridge_targets.add(f_ent)
        bridge_sub_steps = graph.resolve_join_tree(bridge_start, bridge_targets)
        for s in [hop0, *bridge_sub_steps]:
            join_descriptions.append(f"{s.from_entity} -> {s.to_entity} ({s.cardinality}, deduplicated)")

        bridge_selects: list[exp.Expression] = [
            _col(bridge_start_table, hop0.to_column).as_("_join_key")
        ]
        for d in expanding_group_dims:
            d_tbl = semantic_layer.entities[d.entity].table
            bridge_selects.append(_col(d_tbl, d.column).as_(d.name))
            dim_table_override[d.name] = bridge_alias

        bridge_query = exp.Select(expressions=bridge_selects).distinct().from_(bridge_start_table)
        for step in bridge_sub_steps:
            bridge_query = bridge_query.join(_build_join_node(step, semantic_layer))

        # Apply expanding filters inside the bridge so non-matching lines are excluded cleanly
        bridge_where: list[exp.Expression] = []
        for flt in filters:
            d = semantic_layer.dimensions[flt.dimension]
            if d.entity in expanding_entities:
                d_tbl = semantic_layer.entities[d.entity].table
                bridge_where.append(_build_filter_predicate(flt, d, d_tbl))
        if bridge_where:
            combined_bw = bridge_where[0]
            for pred in bridge_where[1:]:
                combined_bw = exp.And(this=combined_bw, expression=pred)
            bridge_query = bridge_query.where(combined_bw)

        bridge_joins.append(
            exp.Join(
                this=exp.Subquery(this=bridge_query, alias=exp.TableAlias(this=exp.to_identifier(bridge_alias))),
                on=exp.EQ(
                    this=_col(base_table, hop0.from_column),
                    expression=_col(bridge_alias, "_join_key"),
                ),
                kind="INNER",
            )
        )

    # Time grain projection
    if include_time_grain:
        time_table = semantic_layer.entities[time_entity].table
        trunc_expr = _date_trunc_expr(include_time_grain, time_table, time_col)
        select_exprs.append(trunc_expr.as_("time_period"))
        group_by_exprs.append(trunc_expr)

    # Dimension projections
    for d in group_dims:
        if d.name in dim_table_override:
            expr_ref = _col(dim_table_override[d.name], d.name)
        else:
            d_table = semantic_layer.entities[d.entity].table
            expr_ref = _col(d_table, d.column)
        select_exprs.append(expr_ref.as_(d.name))
        group_by_exprs.append(expr_ref)

    # Metric projections
    for m in metrics:
        m_ast = _rewrite_metric_ast(m, semantic_layer)
        select_exprs.append(m_ast.as_(m.name))

    query = exp.Select(expressions=select_exprs).from_(base_table)
    for step in safe_join_steps:
        query = query.join(_build_join_node(step, semantic_layer))
    for bj in bridge_joins:
        query = query.join(bj)

    # WHERE predicates
    where_preds: list[exp.Expression] = []
    for flt in filters:
        d = semantic_layer.dimensions[flt.dimension]
        if d.entity not in expanding_entities:
            d_table = semantic_layer.entities[d.entity].table
            where_preds.append(_build_filter_predicate(flt, d, d_table))
        elif not expanding_group_dims:
            # Semi-join IN subquery prevents fan-out when filtering by an expanding entity
            path = graph.find_path(base_entity, d.entity)
            hop0 = path[0]
            sub_start = hop0.to_entity
            sub_start_table = semantic_layer.entities[sub_start].table
            sub_steps = graph.resolve_join_tree(sub_start, {d.entity})
            for s in [hop0, *sub_steps]:
                join_descriptions.append(f"{s.from_entity} -> {s.to_entity} (semi-join filter)")
            sub_q = exp.Select(expressions=[_col(sub_start_table, hop0.to_column)]).distinct().from_(sub_start_table)
            for s in sub_steps:
                sub_q = sub_q.join(_build_join_node(s, semantic_layer))
            d_table = semantic_layer.entities[d.entity].table
            sub_q = sub_q.where(_build_filter_predicate(flt, d, d_table))
            where_preds.append(
                exp.In(this=_col(base_table, hop0.from_column), query=sub_q.subquery())
            )

    if time_range:
        time_table = semantic_layer.entities[time_entity].table
        where_preds.extend(
            _build_time_range_predicates(time_range, time_table, time_col, reference_date)
        )

    if where_preds:
        combined = where_preds[0]
        for pred in where_preds[1:]:
            combined = exp.And(this=combined, expression=pred)
        query = query.where(combined)

    if group_by_exprs:
        query = query.group_by(*group_by_exprs)

    return query, join_descriptions, used_fan_out_protection


def compile_query_plan(
    plan: QueryPlan,
    semantic_layer: SemanticLayer,
    reference_date: dt.date | None = None,
) -> CompiledQuery:
    """Deterministically compile a validated QueryPlan into DuckDB SQL via sqlglot ASTs."""
    ref_date = reference_date or dt.date(2025, 12, 31)
    graph = JoinGraph(semantic_layer)

    # Validate references cleanly
    for m_name in plan.metrics:
        if m_name not in semantic_layer.metrics:
            raise CompilationError(f"Unknown metric '{m_name}'.")
    for d_name in plan.dimensions:
        if d_name not in semantic_layer.dimensions:
            raise CompilationError(f"Unknown dimension '{d_name}'.")
    for flt in plan.filters:
        if flt.dimension not in semantic_layer.dimensions:
            raise CompilationError(f"Unknown filter dimension '{flt.dimension}'.")
    if plan.time_grain and plan.time_grain not in semantic_layer.time_grains:
        raise CompilationError(f"Unsupported time_grain '{plan.time_grain}'.")
    if not plan.metrics and not plan.dimensions:
        raise CompilationError("QueryPlan must request at least one metric or dimension.")

    metrics = [semantic_layer.metrics[m] for m in plan.metrics]
    dims = [semantic_layer.dimensions[d] for d in plan.dimensions]
    time_entity, time_col = _resolve_time_dimension(plan, semantic_layer)

    # Exclude raw date dimension from GROUP BY if time_grain already truncates that same column
    effective_dims = list(dims)
    if plan.time_grain:
        effective_dims = [
            d for d in dims if not (d.entity == time_entity and d.column == time_col)
        ]

    # Group metrics by entity in deterministic order
    metrics_by_entity: dict[str, list[MetricDef]] = {}
    for m in metrics:
        metrics_by_entity.setdefault(m.entity, []).append(m)

    all_join_paths: list[str] = []
    fan_out_protected = False

    if len(metrics_by_entity) <= 1:
        # Single metric entity (or dimension-only query)
        if metrics_by_entity:
            base_entity = next(iter(metrics_by_entity.keys()))
            entity_metrics = metrics_by_entity[base_entity]
        else:
            base_entity = effective_dims[0].entity
            entity_metrics = []

        root_query, join_desc, protected = _compile_single_entity_cte(
            cte_alias="base",
            base_entity=base_entity,
            metrics=entity_metrics,
            group_dims=effective_dims,
            include_time_grain=plan.time_grain,
            time_entity=time_entity,
            time_col=time_col,
            filters=plan.filters,
            time_range=plan.time_range,
            reference_date=ref_date,
            semantic_layer=semantic_layer,
            graph=graph,
        )
        all_join_paths.extend(join_desc)
        fan_out_protected = protected

        if not metrics_by_entity and effective_dims:
            root_query = root_query.distinct()
    else:
        # Multi-entity metrics: compile one pre-aggregated CTE per entity -> zero fan-out!
        fan_out_protected = True
        ctes: list[exp.CTE] = []
        cte_names: list[str] = []

        grain_cols: list[str] = []
        if plan.time_grain:
            grain_cols.append("time_period")
        grain_cols.extend(d.name for d in effective_dims)

        for entity_name in sorted(metrics_by_entity.keys()):
            cte_name = f"cte_{entity_name}"
            cte_names.append(cte_name)
            cte_query, join_desc, _ = _compile_single_entity_cte(
                cte_alias=cte_name,
                base_entity=entity_name,
                metrics=metrics_by_entity[entity_name],
                group_dims=effective_dims,
                include_time_grain=plan.time_grain,
                time_entity=time_entity,
                time_col=time_col,
                filters=plan.filters,
                time_range=plan.time_range,
                reference_date=ref_date,
                semantic_layer=semantic_layer,
                graph=graph,
            )
            all_join_paths.extend(join_desc)
            ctes.append(exp.CTE(this=cte_query, alias=exp.TableAlias(this=exp.to_identifier(cte_name))))

        # Final outer SELECT joining CTEs cleanly on the shared output grain
        outer_selects: list[exp.Expression] = []
        for g_col in grain_cols:
            if len(cte_names) == 1:
                outer_selects.append(_col(cte_names[0], g_col).as_(g_col))
            else:
                coalesce_expr = exp.Coalesce(
                    this=_col(cte_names[0], g_col),
                    expressions=[_col(c, g_col) for c in cte_names[1:]],
                )
                outer_selects.append(coalesce_expr.as_(g_col))

        # Preserve original metric ordering from QueryPlan
        metric_to_cte = {m.name: f"cte_{m.entity}" for m in metrics}
        for m in metrics:
            cte_ref = _col(metric_to_cte[m.name], m.name)
            outer_selects.append(
                exp.Coalesce(this=cte_ref, expressions=[exp.Literal.number(0)]).as_(m.name)
            )

        root_query = exp.Select(expressions=outer_selects).from_(cte_names[0])
        for idx, next_cte in enumerate(cte_names[1:], start=1):
            if not grain_cols:
                root_query = root_query.join(exp.Join(this=exp.to_table(next_cte), kind="CROSS"))
            else:
                prev_ctes = cte_names[:idx]
                on_conds = []
                for g_col in grain_cols:
                    lhs = (
                        _col(prev_ctes[0], g_col)
                        if len(prev_ctes) == 1
                        else exp.Coalesce(
                            this=_col(prev_ctes[0], g_col),
                            expressions=[_col(c, g_col) for c in prev_ctes[1:]],
                        )
                    )
                    on_conds.append(exp.EQ(this=lhs, expression=_col(next_cte, g_col)))
                combined_on = on_conds[0]
                for cond in on_conds[1:]:
                    combined_on = exp.And(this=combined_on, expression=cond)
                root_query = root_query.join(
                    exp.Join(this=exp.to_table(next_cte), on=combined_on, kind="FULL")
                )

        for c in ctes:
            root_query = root_query.with_(c.alias_or_name, as_=c.this)

    # ORDER BY
    valid_order_fields = set(plan.metrics) | {d.name for d in effective_dims}
    if plan.time_grain:
        valid_order_fields.add("time_period")

    if plan.order_by:
        order_exprs = []
        for ob in plan.order_by:
            if ob.field not in valid_order_fields:
                raise CompilationError(
                    f"ORDER BY field '{ob.field}' is not in the selected columns."
                )
            order_exprs.append(
                exp.Ordered(this=exp.column(ob.field), desc=(ob.direction == "desc"))
            )
        root_query = root_query.order_by(*order_exprs)
    elif plan.time_grain:
        root_query = root_query.order_by(exp.Ordered(this=exp.column("time_period"), desc=False))
    elif plan.metrics and effective_dims:
        root_query = root_query.order_by(exp.Ordered(this=exp.column(plan.metrics[0]), desc=True))

    # LIMIT (default 1000)
    limit_val = plan.limit if plan.limit is not None else 1000
    root_query = root_query.limit(limit_val)

    sql_text = root_query.sql(dialect="duckdb", pretty=True)

    # Deduplicate join descriptions preserving order
    unique_joins = list(dict.fromkeys(all_join_paths))

    definitions_used = {
        "metrics": {
            m.name: {
                "description": m.description,
                "entity": m.entity,
                "sql": m.sql,
                "format": m.format,
            }
            for m in metrics
        },
        "dimensions": {
            d.name: {
                "description": d.description,
                "entity": d.entity,
                "column": d.column,
            }
            for d in dims
        },
        "joins": unique_joins,
        "filters": [f.model_dump() for f in plan.filters],
        "time_grain": plan.time_grain,
        "time_range": plan.time_range.model_dump() if plan.time_range else None,
        "fan_out_protected": fan_out_protected,
    }

    return CompiledQuery(
        sql=sql_text,
        join_path=unique_joins,
        definitions_used=definitions_used,
        fan_out_protected=fan_out_protected,
    )
