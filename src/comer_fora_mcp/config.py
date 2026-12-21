"""Configuração lida do ambiente e do arquivo ``.env``."""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ModoDeBusca = Literal["bm25", "embedding", "hybrid"]


class Config(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_ignore_empty=True, extra="ignore", hide_input_in_errors=True
    )

    gemini_api_key: SecretStr | None = None
    mcp_bearer_token: SecretStr | None = Field(default=None, min_length=16)
    embedding_model: str | None = None
    embedding_cache_dir: Path = Path(".cache/embeddings")
    retrieval_mode: ModoDeBusca = "hybrid"
    coverage_threshold: float | None = Field(default=None, ge=0, le=1)
    kb_dir: Path = Path("kb")
    host: str = "0.0.0.0"
    port: int = 8000
