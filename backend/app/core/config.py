"""Application settings loaded from environment variables via pydantic-settings."""

import json
import logging
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent

INSECURE_JWT_PLACEHOLDERS = {
    "",
    "change-me-in-production",
    "replace_with_a_strong_random_secret_key",
    "secret",
    "changeme",
    "your_jwt_secret_here",
}


class Settings(BaseSettings):
    """Typed application configuration."""

    APP_NAME: str = "FinPilot AI"
    APP_VERSION: str = "1.0.0"
    APP_ENV: str = "development"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"
    API_V1_PREFIX: str = "/api/v1"

    DATABASE_URL: str = (
        "postgresql+asyncpg://finpilot:finpilot_dev_password@localhost:5432/finpilot_db"
    )
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    DB_POOL_TIMEOUT_SECONDS: int = 30
    DB_POOL_RECYCLE_SECONDS: int = 1800
    DB_SSL_REQUIRE: bool = False
    RUN_MIGRATIONS_ON_STARTUP: bool = False

    JWT_SECRET_KEY: str = "change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    REFRESH_COOKIE_NAME: str = "finpilot_refresh_token"
    REFRESH_COOKIE_SECURE: bool = False
    REFRESH_COOKIE_SAMESITE: str = "lax"
    REFRESH_COOKIE_PATH: str = "/api/v1/auth"

    AUTH_RATE_LIMIT_ENABLED: bool = True
    AUTH_RATE_LIMIT_MAX_ATTEMPTS: int = 10
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = 60

    COPILOT_RATE_LIMIT_ENABLED: bool = True
    COPILOT_RATE_LIMIT_MAX_REQUESTS: int = 15
    COPILOT_RATE_LIMIT_WINDOW_SECONDS: int = 60
    COPILOT_MAX_HISTORY_MESSAGES: int = 12

    AGENT_RATE_LIMIT_ENABLED: bool = True
    AGENT_RATE_LIMIT_MAX_REQUESTS: int = 12
    AGENT_RATE_LIMIT_WINDOW_SECONDS: int = 60
    AGENT_MAX_REVISIONS: int = 3
    AGENT_GRAPH_RECURSION_LIMIT: int = 25

    ANALYTICS_RATE_LIMIT_ENABLED: bool = True
    ANALYTICS_RATE_LIMIT_MAX_REQUESTS: int = 30
    ANALYTICS_RATE_LIMIT_WINDOW_SECONDS: int = 60
    ANALYTICS_RETRAIN_MAX_REQUESTS: int = 4
    ANALYTICS_RETRAIN_WINDOW_SECONDS: int = 300

    ML_ENABLED: bool = True
    ML_MIN_TRAINING_TRANSACTIONS: int = 50
    ML_MIN_FORECAST_HISTORY_MONTHS: int = 6
    ML_ANOMALY_CONTAMINATION: float = 0.05
    ML_RETRAIN_INTERVAL_HOURS: int = 24
    ML_FORECAST_MONTHS: int = 3
    ML_ARTIFACT_DIR: str = ""
    ML_MEMORY_CACHE_MAX_USERS: int = 32
    MAX_REQUEST_BODY_BYTES: int = 1_048_576

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.6-flash"
    GEMINI_TIMEOUT_SECONDS: float = 30.0
    GEMINI_MAX_RETRIES: int = 2
    GEMINI_MAX_OUTPUT_TOKENS: int = 4096
    CORS_ORIGINS: list[str] | str = ["http://localhost:5173"]

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_jwt_secret(self) -> "Settings":
        """Reject insecure placeholder, short JWT secrets, and unsafe production defaults."""
        env = self.APP_ENV.lower()
        if env in {"test", "testing"}:
            return self
        secret = self.JWT_SECRET_KEY.strip()
        if secret.lower() in INSECURE_JWT_PLACEHOLDERS or len(secret) < 32:
            raise ValueError(
                "JWT_SECRET_KEY must be a securely generated secret (>= 32 chars) outside testing."
            )
        if env == "production":
            if self.DEBUG:
                raise ValueError("DEBUG must be False when APP_ENV is 'production'.")
            if any(origin == "*" for origin in self.CORS_ORIGINS):
                raise ValueError("CORS_ORIGINS cannot contain wildcard '*' in production.")
            if "finpilot_dev_password" in self.DATABASE_URL:
                raise ValueError(
                    "Default development database credentials cannot be used in production."
                )
        return self

    @field_validator("CORS_ORIGINS", mode="after")
    @classmethod
    def normalize_cors_origins(cls, value: list[str] | str) -> list[str]:
        """Accept either a JSON array or a comma-separated list of origins."""
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return ["http://localhost:5173"]
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return [
                        str(origin).strip().rstrip("/")
                        for origin in parsed
                        if str(origin).strip().rstrip("/")
                    ]
            return [
                origin.strip().rstrip("/")
                for origin in stripped.split(",")
                if origin.strip().rstrip("/")
            ]
        return [origin.strip().rstrip("/") for origin in value if origin.strip().rstrip("/")]


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()


def configure_logging(debug: bool = False, log_level: str | None = None) -> None:
    """Configure structured application logging."""
    resolved = getattr(logging, (log_level or settings.LOG_LEVEL).upper(), logging.INFO)
    level = logging.DEBUG if debug else resolved
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        force=True,
    )


settings = get_settings()
