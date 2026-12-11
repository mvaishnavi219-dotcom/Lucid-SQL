"""Application configuration loaded from environment variables and .env."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Centralized runtime settings for Lucid SQL."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    llm_provider: Literal["openai", "gemini"] = Field(default="openai", alias="LLM_PROVIDER")
    llm_model: str = Field(default="gpt-4o-mini", alias="LLM_MODEL")
    backend_url: str = Field(default="http://127.0.0.1:8000", alias="BACKEND_URL")
    duckdb_path: str = Field(default="data/lucid_ecommerce.duckdb", alias="DUCKDB_PATH")
    semantic_layer_path: str = Field(
        default="backend/semantic/semantic_layer.yaml",
        alias="SEMANTIC_LAYER_PATH",
    )
    default_limit: int = 1000
    llm_timeout_seconds: float = 45.0

    @property
    def resolved_duckdb_path(self) -> Path:
        """Return absolute path to the DuckDB file."""
        p = Path(self.duckdb_path)
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def resolved_semantic_layer_path(self) -> Path:
        """Return absolute path to the semantic layer YAML file."""
        p = Path(self.semantic_layer_path)
        return p if p.is_absolute() else PROJECT_ROOT / p

    def configured_providers(self) -> dict[str, bool]:
        """Return non-sensitive availability flags for each LLM provider."""
        return {
            "openai": bool(self.openai_api_key.strip()),
            "gemini": bool(self.gemini_api_key.strip()),
        }

    def default_model_for(self, provider: Literal["openai", "gemini"]) -> str:
        """Return the model name to use for the requested provider."""
        if provider == "gemini":
            if self.llm_provider == "gemini" and self.llm_model.strip():
                return self.llm_model.strip()
            return "gemini-2.5-flash"
        if self.llm_provider == "openai" and self.llm_model.strip():
            return self.llm_model.strip()
        return "gpt-4o-mini"

    def resolve_active_provider(self, requested: str | None = None) -> Literal["openai", "gemini"]:
        """Resolve provider from explicit request, configured default, or available key."""
        if requested:
            norm = requested.strip().lower()
            if norm in ("openai", "gemini"):
                return norm  # type: ignore[return-value]
        if self.llm_provider == "openai" and not self.openai_api_key.strip() and self.gemini_api_key.strip():
            return "gemini"
        if self.llm_provider == "gemini" and not self.gemini_api_key.strip() and self.openai_api_key.strip():
            return "openai"
        return self.llm_provider


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
