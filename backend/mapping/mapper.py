"""Pydantic AI agent that maps natural-language questions to a QueryPlan."""

from __future__ import annotations

import asyncio
from typing import Literal

from pydantic_ai import Agent
from pydantic_ai.models import Model
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.google import GoogleProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.settings import ModelSettings

from backend.config import Settings, get_settings
from backend.mapping.query_plan import (
    QueryPlan,
    build_query_plan_model,
    normalize_dynamic_plan,
)
from backend.mapping.retriever import retrieve_relevant_definitions
from backend.semantic.models import SemanticLayer


class MissingAPIKeyError(RuntimeError):
    """Raised when the requested LLM provider does not have a configured API key."""


class MapperExecutionError(RuntimeError):
    """Raised when the LLM fails to produce a valid QueryPlan after retries."""


SYSTEM_INSTRUCTIONS = """You are Lucid SQL's semantic query planner.
Your ONLY job is to map a user's analytical question into a structured QueryPlan referencing governed metric and dimension names.
You NEVER write SQL.

Rules:
1. Select only exact metric names and dimension names allowed by the schema.
2. When the user asks for trends over time (e.g. "monthly", "by week", "by quarter", "over time"), set `time_grain` accordingly (day, week, month, quarter, year). You do not need to also include `order_date` in `dimensions` when `time_grain` is set.
3. Put categorical/numeric conditions into `filters` using exact `allowed_values` casing when listed.
4. Put explicit dates (e.g. "in 2025", "in Q1 2025", "between Jan and Mar 2025") into `time_range.start` / `time_range.end` (YYYY-MM-DD) or `time_range.relative` when clearly specified (e.g. "last 30 days" -> "last_30_days", "year to date" -> "year_to_date").
5. If a phrase is vague (e.g. "recently", "lately", "this period") or genuinely matches multiple governed concepts AND no user preference is supplied, record it in `ambiguous_terms` with candidate field names.
6. Respect any supplied user disambiguation preferences (`remembered_choices`).
7. Set `order_by` and `limit` when the question asks for top-N, bottom-N, highest, lowest, or sorting.
"""


def build_llm_model(
    provider: Literal["openai", "gemini"] | None = None,
    settings: Settings | None = None,
) -> tuple[Model, str]:
    """Construct the Pydantic AI model object for OpenAI or Gemini."""
    cfg = settings or get_settings()
    active_provider = cfg.resolve_active_provider(provider)

    if active_provider == "openai":
        key = cfg.openai_api_key.strip()
        if not key:
            raise MissingAPIKeyError(
                "OPENAI_API_KEY is not configured in .env. Please add your OpenAI key or switch to Gemini."
            )
        model_name = cfg.default_model_for("openai")
        return OpenAIChatModel(model_name, provider=OpenAIProvider(api_key=key)), f"openai:{model_name}"

    key = cfg.gemini_api_key.strip()
    if not key:
        raise MissingAPIKeyError(
            "GEMINI_API_KEY is not configured in .env. Please add your Gemini key or switch to OpenAI."
        )
    model_name = cfg.default_model_for("gemini")
    return GoogleModel(model_name, provider=GoogleProvider(api_key=key)), f"gemini:{model_name}"


async def map_question_to_plan(
    question: str,
    semantic_layer: SemanticLayer,
    provider: Literal["openai", "gemini"] | None = None,
    remembered_choices: dict[str, str] | None = None,
    model_override: Model | None = None,
    settings: Settings | None = None,
) -> QueryPlan:
    """Map a plain-English question into a validated QueryPlan via Pydantic AI."""
    cfg = settings or get_settings()
    if model_override is not None:
        model: Model = model_override
    else:
        model, _ = build_llm_model(provider=provider, settings=cfg)

    dynamic_plan_cls = build_query_plan_model(semantic_layer)
    retrieved = retrieve_relevant_definitions(
        question=question,
        semantic_layer=semantic_layer,
        remembered_choices=remembered_choices,
    )

    prefs_lines = ""
    if remembered_choices:
        formatted = "\n".join(f"- '{k}' -> {v}" for k, v in sorted(remembered_choices.items()))
        prefs_lines = f"\n\nUSER DISAMBIGUATION PREFERENCES (apply strictly):\n{formatted}"

    user_prompt = (
        f"{retrieved.prompt_text}"
        f"{prefs_lines}\n\n"
        f"USER QUESTION: {question}"
    )

    agent = Agent(
        model=model,
        output_type=dynamic_plan_cls,
        instructions=SYSTEM_INSTRUCTIONS,
        model_settings=ModelSettings(
            temperature=0.0,
            timeout=cfg.llm_timeout_seconds,
        ),
        retries=2,
    )

    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            result = await agent.run(user_prompt)
            return normalize_dynamic_plan(result.output)
        except MissingAPIKeyError:
            raise
        except TimeoutError as exc:
            raise MapperExecutionError("LLM request timed out while mapping the question.") from exc
        except Exception as exc:
            last_exc = exc
            msg = str(exc)
            if ("429" in msg or "503" in msg or "RESOURCE_EXHAUSTED" in msg or "UNAVAILABLE" in msg) and attempt < 2:
                await asyncio.sleep(2.5 * (attempt + 1))
                continue
            break

    raise MapperExecutionError(f"Failed to map question to a valid QueryPlan: {last_exc}") from last_exc


def map_question_to_plan_sync(
    question: str,
    semantic_layer: SemanticLayer,
    provider: Literal["openai", "gemini"] | None = None,
    remembered_choices: dict[str, str] | None = None,
    model_override: Model | None = None,
    settings: Settings | None = None,
) -> QueryPlan:
    """Synchronous wrapper around `map_question_to_plan`."""
    return asyncio.run(
        map_question_to_plan(
            question=question,
            semantic_layer=semantic_layer,
            provider=provider,
            remembered_choices=remembered_choices,
            model_override=model_override,
            settings=settings,
        )
    )
