from __future__ import annotations

from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]
BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "ResolveOps AI Engineering Agent"
    APP_ENV: str = "development"
    DEBUG: bool = True
    API_PREFIX: str = "/api/v1"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    JWT_SECRET_KEY: str = "resolveops-dev-secret-change-in-production-min-32-chars"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    DATABASE_URL: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'resolveops.db').as_posix()}"

    LLM_PROVIDER: str = "local_adapter"
    LLM_MODEL: str = "deterministic-agent-v1"
    ALLOW_LOCAL_FALLBACK: bool = True
    LLM_TIMEOUT_SECONDS: int = 45
    LLM_MAX_RETRIES: int = 2

    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_MODEL: str = "gpt-4o-mini"

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"

    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-3-5-sonnet-latest"

    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3.1"

    SANDBOX_SOURCE_ROOT: str = str(ROOT_DIR / "sample_app")
    SANDBOX_WORK_DIR: str = str(ROOT_DIR / "sandbox_runs")
    SANDBOX_TEST_TIMEOUT_SECONDS: int = 30
    MAX_AUTONOMOUS_FIX_ATTEMPTS: int = 2

    GITHUB_TOKEN: str = ""
    GITHUB_REPO: str = ""

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def resolved_sandbox_source(self) -> Path:
        p = Path(self.SANDBOX_SOURCE_ROOT)
        return p if p.is_absolute() else (ROOT_DIR / p).resolve()

    @property
    def resolved_sandbox_workdir(self) -> Path:
        p = Path(self.SANDBOX_WORK_DIR)
        return p if p.is_absolute() else (ROOT_DIR / p).resolve()


settings = Settings()
