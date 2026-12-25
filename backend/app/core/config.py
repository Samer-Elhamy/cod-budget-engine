from __future__ import annotations

import warnings
from typing import Literal, Self

from pydantic import EmailStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_ignore_empty=True,
        extra="ignore",
    )

    PROJECT_NAME: str = "COD Budget Engine"
    API_V1_STR: str = "/api/v1"
    SECRET_KEY: str = "changethis-dev-only"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 8
    FRONTEND_HOST: str = "http://localhost:5173"
    ENVIRONMENT: Literal["local", "staging", "production"] = "local"

    DATABASE_URL: str = "sqlite:///./app.db"

    CONNECTOR_CREDENTIALS_KEY: str = "changethis-32-byte-fernet-key!!!!"

    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"
    CELERY_TASK_ALWAYS_EAGER: bool = True

    ENGINE: Literal["a2", "milp", "a"] | None = None
    TEAM: Literal["d0", "s", "s_plus"] | None = None

    FIRST_SUPERUSER_EMAIL: EmailStr = "admin@example.com"
    FIRST_SUPERUSER_PASSWORD: str = "changethis-demo-admin"
    DEMO_STORE_OWNER_EMAIL: EmailStr = "owner@example.com"
    DEMO_STORE_OWNER_PASSWORD: str = "changethis-demo-owner"
    DEMO_MEDIA_BUYER_EMAIL: EmailStr = "buyer@example.com"
    DEMO_MEDIA_BUYER_PASSWORD: str = "changethis-demo-buyer"
    DEMO_OPERATOR_EMAIL: EmailStr = "operator@example.com"
    DEMO_OPERATOR_PASSWORD: str = "changethis-demo-operator"

    EXPERIMENTS_DIR: str = "experiments"
    UPLOAD_DIR: str = "data/uploads"

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")

    @property
    def cors_origins(self) -> list[str]:
        origins = ["http://localhost:5173"]
        if self.FRONTEND_HOST and self.FRONTEND_HOST not in origins:
            origins.append(self.FRONTEND_HOST)
        return origins

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        url = str(value)
        for scheme in ("postgres://", "postgresql://"):
            if url.startswith(scheme) and "+psycopg" not in url:
                return url.replace(scheme, "postgresql+psycopg://", 1)
        return url

    @model_validator(mode="after")
    def _warn_default_secrets(self) -> Self:
        if self.ENVIRONMENT == "local":
            for name, val in (
                ("SECRET_KEY", self.SECRET_KEY),
                ("CONNECTOR_CREDENTIALS_KEY", self.CONNECTOR_CREDENTIALS_KEY),
            ):
                if "changethis" in val:
                    warnings.warn(
                        f"{name} uses a default value; set env in production.",
                        stacklevel=1,
                    )
        return self


settings = Settings()