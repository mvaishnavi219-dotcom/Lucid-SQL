"""HTTP client communicating with the Lucid SQL FastAPI backend."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
import httpx

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


class BackendClientError(RuntimeError):
    """Typed client error mapped to friendly UI messages."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message


def get_backend_url() -> str:
    return os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")


class LucidAPIClient:
    """Synchronous httpx wrapper around Lucid SQL FastAPI endpoints."""

    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = (base_url or get_backend_url()).rstrip("/")

    def _request(
        self,
        method: str,
        path: str,
        json_body: dict[str, Any] | None = None,
        timeout: float = 60.0,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.request(method, url, json=json_body)
        except httpx.ConnectError as exc:
            raise BackendClientError(
                "backend_unreachable",
                f"Cannot reach the Lucid SQL backend at {self.base_url}. "
                "Start it with `uvicorn backend.main:app --reload`.",
            ) from exc
        except httpx.TimeoutException as exc:
            raise BackendClientError(
                "llm_timeout",
                "The request timed out waiting for the backend/LLM. Try again or reduce scope.",
            ) from exc
        except httpx.HTTPError as exc:
            raise BackendClientError("unknown", f"Network error: {exc}") from exc

        if resp.status_code < 400:
            return resp.json()

        try:
            err_body = resp.json()
        except Exception:
            err_body = {"detail": resp.text}

        code = str(err_body.get("error_code", ""))
        detail = str(err_body.get("detail", f"HTTP {resp.status_code}"))

        if code == "MISSING_API_KEY":
            raise BackendClientError("missing_api_key", detail)
        if code == "MAPPER_ERROR":
            if "timed out" in detail.lower():
                raise BackendClientError("llm_timeout", detail)
            raise BackendClientError("invalid_plan", detail)
        if code in ("COMPILATION_ERROR", "SQL_VALIDATION_ERROR", "EXECUTION_ERROR"):
            raise BackendClientError("sql_error", detail)
        raise BackendClientError("unknown", detail)

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health", timeout=5.0)

    def semantic_layer(self) -> dict[str, Any]:
        return self._request("GET", "/semantic-layer", timeout=10.0)

    def examples(self) -> list[dict[str, Any]]:
        data = self._request("GET", "/examples", timeout=10.0)
        return list(data.get("examples", []))

    def ask(
        self,
        question: str,
        provider: str,
        remembered_choices: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/ask",
            json_body={
                "question": question,
                "provider": provider.lower(),
                "remembered_choices": remembered_choices or {},
            },
            timeout=90.0,
        )

    def clarify(
        self,
        question: str,
        term: str,
        chosen_option: str,
        remember: bool,
        provider: str,
        remembered_choices: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/clarify",
            json_body={
                "question": question,
                "term": term,
                "chosen_option": chosen_option,
                "remember": remember,
                "provider": provider.lower(),
                "remembered_choices": remembered_choices or {},
            },
            timeout=90.0,
        )

    def compare(
        self,
        question: str,
        repeat: int,
        provider: str,
        remembered_choices: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/compare",
            json_body={
                "question": question,
                "repeat": repeat,
                "provider": provider.lower(),
                "remembered_choices": remembered_choices or {},
            },
            timeout=180.0,
        )

    def evaluate(
        self,
        provider: str,
        max_questions: int | None = None,
        run_baseline: bool = True,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/evaluate",
            json_body={
                "provider": provider.lower(),
                "max_questions": max_questions,
                "run_baseline": run_baseline,
            },
            timeout=600.0,
        )

    def latest_evaluation(self) -> dict[str, Any]:
        return self._request("GET", "/evaluate/latest", timeout=10.0)


def render_friendly_error(err: BackendClientError) -> None:
    """Display a clean, user-friendly Lucid SQL error card in Streamlit."""
    titles = {
        "backend_unreachable": "Backend Unreachable",
        "missing_api_key": "API Key Not Configured",
        "llm_timeout": "LLM Request Timed Out",
        "invalid_plan": "Could Not Map Question to QueryPlan",
        "sql_error": "SQL Compilation / Validation Error",
        "unknown": "Request Failed",
    }
    title = titles.get(err.kind, "Error")
    st.error(f"**{title}:** {err.message}")
