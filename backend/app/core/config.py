
"""Centralized backend application configuration."""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):

    # ==========================================
    # APPLICATION CONFIGURATION
    # ==========================================

    APP_NAME: str = "Agentic AI Business Intelligence"
    APP_VERSION: str = "0.1.0"
    APP_ENV: str = "development"
    APP_DEBUG: bool = False

    API_HOST: str = "127.0.0.1"
    API_PORT: int = 8000

    LOG_LEVEL: str = "INFO"

    # ==========================================
    # LLM CONFIGURATION
    # ==========================================

    LLM_PROVIDER: Literal["databricks"] = "databricks"

    LLM_TEMPERATURE: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
    )

    LLM_MAX_TOKENS: int = Field(
        default=1024,
        gt=0,
    )

    LLM_TIMEOUT: float = Field(
        default=60.0,
        gt=0,
    )

    LLM_MAX_RETRIES: int = Field(
        default=1,
        ge=0,
        le=5,
    )

    # ==========================================
    # DATABRICKS CONFIGURATION
    # ==========================================

    DATABRICKS_SERVER_HOSTNAME: str = ""

    DATABRICKS_TOKEN: SecretStr | None = None

    QUERY_TIMEOUT_SECONDS: int = Field(
        default=60,
        ge=1,
        le=172800,
    )

    LLM_DATABRICKS_ENDPOINT: str = ""

    LLM_DATABRICKS_AUTH: Literal["cli", "pat"] = "cli"

    LLM_DATABRICKS_PROFILE: str = "retail-bi"

    # ==========================================
    # ENVIRONMENT CONFIGURATION
    # ==========================================

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ======================================
    # QUERY CACHE CONFIGURATION
    # ======================================

    QUERY_CACHE_ENABLED: bool = False

    QUERY_CACHE_TTL_SECONDS: int = Field(default=300,ge=1,le=3600,)

    QUERY_CACHE_MAX_ENTRIES: int = Field(default=128,ge=1,le=1000,)

    # ======================================
    # POSTGRESQL CONFIGURATION
    # ======================================

    POSTGRES_HOST: str = "localhost"

    POSTGRES_PORT: int = Field(default=5432,ge=1,le=65535,)

    POSTGRES_DB: str = "agentic_ai"

    POSTGRES_USER: str = "agentic_bi_user"

    POSTGRES_PASSWORD: SecretStr | None = None

    POSTGRES_POOL_SIZE: int = Field(default=5,ge=1,)

    POSTGRES_MAX_OVERFLOW: int = Field(default=5,ge=0,)

    POSTGRES_POOL_TIMEOUT: int = Field(default=30,ge=1,)

    POSTGRES_CONNECT_TIMEOUT: int = Field(default=5,ge=1,)
    
    # DEVELOPMENT AUTHENTICATION
    API_KEY_USER_A: SecretStr | None = None
    API_KEY_USER_B: SecretStr | None = None
    
@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application configuration."""

    return Settings()
