"""FastAPI endpoint integration tests (using TestClient and mocked LLM calls)."""

from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel

from backend import main as backend_main
from backend.mapping.query_plan import QueryPlan


def test_health_semantic_layer_and_examples() -> None:
    with TestClient(backend_main.app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        body = health.json()
        assert body["status"] == "ok"
        assert body["duckdb_connected"] is True
        assert body["semantic_layer_loaded"] is True
        assert body["metrics_count"] >= 8
        assert body["dimensions_count"] >= 10

        sl_resp = client.get("/semantic-layer")
        assert sl_resp.status_code == 200
        sl_data = sl_resp.json()
        assert len(sl_data["metrics"]) >= 8
        assert len(sl_data["joins"]) == 5

        ex_resp = client.get("/examples")
        assert ex_resp.status_code == 200
        assert len(ex_resp.json()["examples"]) >= 4


def test_ask_returns_clarification_for_ambiguous_revenue() -> None:
    with TestClient(backend_main.app) as client:
        resp = client.post(
            "/ask",
            json={"question": "Show total revenue by region", "provider": "gemini"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["type"] == "clarification"
        assert data["term"] == "revenue"
        assert {o["id"] for o in data["options"]} == {"gross_revenue", "net_revenue"}


def test_ask_and_clarify_execute_against_duckdb(monkeypatch) -> None:
    async def fake_mapper(
        question: str,
        semantic_layer,
        provider=None,
        remembered_choices=None,
        model_override=None,
        settings=None,
    ) -> QueryPlan:
        return QueryPlan(
            metrics=["net_revenue"],
            dimensions=["region_name"],
        )

    monkeypatch.setattr(backend_main, "map_question_to_plan", fake_mapper)

    with TestClient(backend_main.app) as client:
        resp = client.post(
            "/ask",
            json={"question": "Show net revenue by region", "provider": "gemini"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["type"] == "answer"
        assert data["row_count"] == 5
        assert "region_name" in data["columns"]
        assert "net_revenue" in data["columns"]

        clarify_resp = client.post(
            "/clarify",
            json={
                "question": "Show total revenue by region",
                "term": "revenue",
                "chosen_option": "gross_revenue",
                "remember": True,
                "provider": "gemini",
            },
        )
        assert clarify_resp.status_code == 200
        c_data = clarify_resp.json()
        assert c_data["type"] == "answer"
        assert "gross_revenue" in c_data["columns"]
