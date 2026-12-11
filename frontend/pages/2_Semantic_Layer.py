"""Semantic Layer Explorer — inspect governed metrics, dimensions, joins, synonyms & join graph."""

from __future__ import annotations

from html import escape
import math

import plotly.graph_objects as go
import streamlit as st

from frontend.api_client import BackendClientError, LucidAPIClient, render_friendly_error
from frontend.components.ui import render_definition_card, render_empty_state

client = LucidAPIClient()

st.markdown(
    """
    <div style="margin-bottom:24px;">
      <h1 style="font-size:32px; font-weight:600; letter-spacing:-0.025em; margin:0; color:#E6EAF2;">Semantic Layer</h1>
      <p style="font-size:15px; color:#94A3B8; margin-top:6px;">
        Inspect governed metrics, dimensions, verified joins, and vocabulary synonyms.
      </p>
    </div>
    """,
    unsafe_allow_html=True,
)

try:
    sl_data = client.semantic_layer()
except BackendClientError as err:
    render_friendly_error(err)
    render_empty_state(
        "Entity relationships will appear here",
        "Start the FastAPI backend to inspect governed metrics, dimensions, joins, and the entity graph.",
        icon="⑂",
    )
    st.stop()

metrics = sl_data.get("metrics", [])
dimensions = sl_data.get("dimensions", [])
joins = sl_data.get("joins", [])
entities = sl_data.get("entities", [])
synonyms = sl_data.get("synonyms", {})

search_term = st.text_input(
    "Search definitions",
    placeholder="Search definitions...",
    label_visibility="collapsed",
).strip().lower()


def _matches(text_parts: list[str]) -> bool:
    if not search_term:
        return True
    blob = " ".join(str(p).lower() for p in text_parts)
    return search_term in blob


filtered_metrics = [
    m for m in metrics if _matches([m["name"], m["description"], m["sql"], m["entity"], *m.get("synonyms", [])])
]
filtered_dims = [
    d for d in dimensions if _matches([d["name"], d.get("description", ""), d["column"], d["entity"], *d.get("synonyms", [])])
]
filtered_joins = [
    j for j in joins if _matches([j["name"], j["from"], j["to"], j["on"], j["type"]])
]
filtered_syns = [
    (term, refs)
    for term, refs in synonyms.items()
    if _matches([term, *(r["name"] for r in refs)])
]

tab_m, tab_d, tab_j, tab_s = st.tabs(
    [
        f"Metrics ({len(filtered_metrics)})",
        f"Dimensions ({len(filtered_dims)})",
        f"Joins ({len(filtered_joins)})",
        f"Synonyms ({len(filtered_syns)})",
    ]
)

with tab_m:
    if not filtered_metrics:
        render_empty_state("No matching metrics", "Try clearing your search filter.", icon="◈")
    else:
        cols = st.columns(3)
        for idx, m in enumerate(filtered_metrics):
            with cols[idx % 3]:
                render_definition_card(
                    kind=f"Metric · {m['entity']}",
                    name=m["name"],
                    description=m["description"],
                    formula=m["sql"],
                    tags=m.get("synonyms", []),
                    meta=m.get("format", ""),
                    delay_ms=(idx % 6) * 50,
                )

with tab_d:
    if not filtered_dims:
        render_empty_state("No matching dimensions", "Try clearing your search filter.", icon="▤")
    else:
        cols = st.columns(3)
        for idx, d in enumerate(filtered_dims):
            tags = list(d.get("synonyms", []))
            if d.get("allowed_values"):
                tags = [f"={v}" for v in d["allowed_values"][:3]] + tags
            with cols[idx % 3]:
                render_definition_card(
                    kind=f"Dimension · {d['entity']}",
                    name=d["name"],
                    description=d.get("description", ""),
                    formula=f"{d['entity']}.{d['column']}",
                    tags=tags,
                    meta=d.get("data_type", ""),
                    delay_ms=(idx % 6) * 50,
                )

with tab_j:
    if not filtered_joins:
        render_empty_state("No matching joins", "Try clearing your search filter.", icon="⑂")
    else:
        cols = st.columns(2)
        for idx, j in enumerate(filtered_joins):
            with cols[idx % 2]:
                render_definition_card(
                    kind=f"Join · {j['type']}",
                    name=f"{j['from']} → {j['to']}",
                    description=j.get("description", "Verified entity relationship."),
                    formula=j["on"],
                    tags=[j["name"], j["type"]],
                    meta="Verified",
                    delay_ms=(idx % 4) * 50,
                )

with tab_s:
    if not filtered_syns:
        render_empty_state("No matching synonyms", "Try clearing your search filter.", icon="🏷")
    else:
        cols = st.columns(3)
        for idx, (term, refs) in enumerate(filtered_syns):
            is_amb = len(refs) > 1
            ref_labels = [f"{r['kind']}: {r['name']}" for r in refs]
            with cols[idx % 3]:
                render_definition_card(
                    kind="Ambiguous Synonym" if is_amb else "Governed Synonym",
                    name=f'"{term}"',
                    description=(
                        "Maps to multiple governed concepts — triggers clarification."
                        if is_amb
                        else "Unambiguous business vocabulary alias."
                    ),
                    formula=" | ".join(r["name"] for r in refs),
                    tags=ref_labels,
                    meta="Collision" if is_amb else "Direct",
                    delay_ms=(idx % 6) * 40,
                )

# Entity Join Graph visualization
st.markdown(
    """
    <div style="margin-top:28px; margin-bottom:12px;">
      <h2 style="font-size:20px; font-weight:600; margin:0; color:#E6EAF2;">Entity Join Graph</h2>
      <p style="font-size:13px; color:#94A3B8; margin-top:4px;">
        Visual topology of verified tables and join keys in your semantic layer (amber dashed = one-to-many fan-out boundary).
      </p>
    </div>
    """,
    unsafe_allow_html=True,
)

if entities:
    # Deterministic clean layout for the e-commerce schema
    preset_coords = {
        "regions": (0.0, 1.2),
        "customers": (1.4, 1.2),
        "orders": (2.9, 1.2),
        "order_items": (4.4, 1.85),
        "products": (5.9, 1.85),
        "refunds": (4.4, 0.5),
    }
    pos: dict[str, tuple[float, float]] = {}
    for idx, ent in enumerate(entities):
        name = ent["name"]
        if name in preset_coords:
            pos[name] = preset_coords[name]
        else:
            angle = (2 * math.pi * idx) / max(len(entities), 1)
            pos[name] = (3.0 + 2.0 * math.cos(angle), 1.2 + 0.9 * math.sin(angle))

    fig = go.Figure()

    for j in joins:
        x0, y0 = pos[j["from"]]
        x1, y1 = pos[j["to"]]
        is_1n = j["type"] == "one_to_many"
        edge_color = "#F59E0B" if is_1n else "#22D3EE"
        dash_style = "dot" if is_1n else "solid"

        fig.add_trace(
            go.Scatter(
                x=[x0, x1, None],
                y=[y0, y1, None],
                mode="lines",
                line=dict(width=2.2, color=edge_color, dash=dash_style),
                hoverinfo="text",
                text=f"{j['name']} ({j['type']}): {j['on']}",
                showlegend=False,
            )
        )
        # Midpoint label placed cleanly above edge to avoid node overlap
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        y_offset = -0.18 if (j["from"] == "orders" and j["to"] == "refunds") else 0.17
        fig.add_annotation(
            x=mx,
            y=my + y_offset,
            text=j["type"].replace("_", ":").replace("one", "1").replace("many", "N"),
            showarrow=False,
            font=dict(family="JetBrains Mono, monospace", size=10, color=edge_color),
            bgcolor="#0B1020",
            bordercolor=edge_color,
            borderwidth=1,
            borderpad=3,
        )

    node_x = [pos[e["name"]][0] for e in entities]
    node_y = [pos[e["name"]][1] for e in entities]
    node_labels = [e["name"] for e in entities]
    node_hover = [
        f"<b>{e['name']}</b><br>PK: {e['primary_key']}<br>Time: {e.get('time_column') or '—'}<br>{e.get('description', '')}"
        for e in entities
    ]

    fig.add_trace(
        go.Scatter(
            x=node_x,
            y=node_y,
            mode="markers+text",
            marker=dict(
                size=34,
                color="#121A2E",
                line=dict(width=2, color="#22D3EE"),
            ),
            text=node_labels,
            textposition="bottom center",
            textfont=dict(family="JetBrains Mono, monospace", size=12, color="#E6EAF2"),
            hovertext=node_hover,
            hoverinfo="text",
            showlegend=False,
        )
    )

    fig.update_layout(
        paper_bgcolor="#121A2E",
        plot_bgcolor="#0B1020",
        margin=dict(l=24, r=24, t=24, b=36),
        height=360,
        xaxis=dict(showgrid=True, gridcolor="rgba(38,50,79,0.22)", zeroline=False, showticklabels=False, range=[-0.6, 6.5]),
        yaxis=dict(showgrid=True, gridcolor="rgba(38,50,79,0.22)", zeroline=False, showticklabels=False, range=[0.0, 2.4]),
    )
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
else:
    render_empty_state(
        "Entity relationships will appear here",
        "Connect a warehouse schema and register join paths to inspect the semantic graph.",
        icon="⑂",
    )
