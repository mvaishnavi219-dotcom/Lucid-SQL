"""Pydantic request and response models for the Lucid SQL FastAPI server."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

ProviderChoice = Literal["openai", "gemini"]


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    duckdb_connected: bool
    semantic_layer_loaded: bool
    metrics_count: int
    dimensions_count: int
    joins_count: int
    configured_providers: dict[str, bool]
    default_provider: ProviderChoice


class PipelineStepStatus(BaseModel):
    id: str
    label: str
    status: Literal["completed", "skipped", "waiting", "error"]
    detail: str = ""


class ClarificationOptionSchema(BaseModel):
    id: str
    label: str
    kind: str
    description: str
    formula: str | None = None


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    provider: ProviderChoice | None = None
    remembered_choices: dict[str, str] = Field(default_factory=dict)


class ClarifyRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    term: str = Field(..., min_length=1)
    chosen_option: str = Field(..., min_length=1)
    remember: bool = False
    provider: ProviderChoice | None = None
    remembered_choices: dict[str, str] = Field(default_factory=dict)


class AskAnswerResponse(BaseModel):
    type: Literal["answer"] = "answer"
    question: str
    provider: ProviderChoice
    plan: dict[str, Any]
    sql: str
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    execution_ms: float
    definitions_used: dict[str, Any]
    join_path: list[str]
    fan_out_protected: bool
    pipeline_steps: list[PipelineStepStatus]


class AskClarificationResponse(BaseModel):
    type: Literal["clarification"] = "clarification"
    question: str
    term: str
    reason: str
    options: list[ClarificationOptionSchema]
    pipeline_steps: list[PipelineStepStatus]


class ExampleQuestion(BaseModel):
    question: str
    category: Literal["easy", "medium", "fan_out", "ambiguous"]
    description: str


class ExamplesResponse(BaseModel):
    examples: list[ExampleQuestion]


class CompareRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    repeat: Literal[1, 3] = 3
    provider: ProviderChoice | None = None
    remembered_choices: dict[str, str] = Field(default_factory=dict)


class SystemRunTrace(BaseModel):
    run_index: int
    sql: str
    columns: list[str]
    rows: list[list[Any]]
    valid: bool
    error: str | None = None
    execution_ms: float = 0.0


class SystemCompareResult(BaseModel):
    system: Literal["semantic_layer", "baseline"]
    consistent: bool
    unique_sql_count: int
    unique_result_count: int
    runs: list[SystemRunTrace]
    clarification_needed: bool = False
    clarification_term: str | None = None


class CompareResponse(BaseModel):
    question: str
    repeat: int
    provider: ProviderChoice
    semantic_layer: SystemCompareResult
    baseline: SystemCompareResult


class EvaluateRequest(BaseModel):
    provider: ProviderChoice | None = None
    max_questions: int | None = Field(default=None, ge=1, le=200)
    run_baseline: bool = True
