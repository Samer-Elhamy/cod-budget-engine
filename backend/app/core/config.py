from __future__ import annotations

import warnings
from typing import Literal, Self

from pydantic import EmailStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_ignore_empty=True, extra="ignore")

    PROJECT_NAME: str = "COD Budget Engine"
    API_V1_STR: str = "/api/v1"
    SECRET_KEY: str = "changethis-dev-only"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 8
    FRONTEND_HOST: str = "http://localhost:5173"
    ENVIRONMENT: Literal["local", "staging", "production"] = "local"

    DATABASE_URL: str = "sqlite:///./app.db"
    MIGRATION_DATABASE_URL: str | None = None
    APP_DB_ROLE: str = "cod_app"
    ALLOW_DEMO_DATA: bool = False

    CONNECTOR_CREDENTIALS_KEY: str = "changethis-32-byte-fernet-key!!!!"
    PII_SALT: str | None = None
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"
    CELERY_TASK_ALWAYS_EAGER: bool = True

    ENGINE: Literal["a2", "milp", "a"] | None = None
    TEAM: Literal["d0", "s", "s_plus"] | None = None

    FIRST_SUPERUSER_EMAIL: EmailStr = "admin@example.com"
    FIRST_SUPERUSER_PASSWORD: str = "changethis"
    DEMO_STORE_OWNER_EMAIL: EmailStr = "owner@example.com"
    DEMO_STORE_OWNER_PASSWORD: str = "changethis"
    DEMO_MEDIA_BUYER_EMAIL: EmailStr = "buyer@example.com"
    DEMO_MEDIA_BUYER_PASSWORD: str = "changethis"
    DEMO_OPERATOR_EMAIL: EmailStr = "operator@example.com"
    DEMO_OPERATOR_PASSWORD: str = "changethis"

    EXPERIMENTS_DIR: str = "experiments"
    UPLOAD_DIR: str = "data/uploads"

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")

    @field_validator("DATABASE_URL", "MIGRATION_DATABASE_URL", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        url = str(value)
        for scheme in ("postgres://", "postgresql://"):
            if url.startswith(scheme) and "+psycopg" not in url:
                return url.replace(scheme, "postgresql+psycopg://", 1)
        return url

    @model_validator(mode="after")
    def _validate_environment(self) -> Self:
        if self.ENVIRONMENT == "local":
            for name, value in (
                ("SECRET_KEY", self.SECRET_KEY),
                ("CONNECTOR_CREDENTIALS_KEY", self.CONNECTOR_CREDENTIALS_KEY),
            ):
                if "changethis" in value:
                    warnings.warn(f"{name} uses a default value; set env in production.", stacklevel=1)
        if self.ENVIRONMENT == "production":
            if self.ALLOW_DEMO_DATA:
                raise ValueError("ALLOW_DEMO_DATA must be false in production.")
            if "changethis" in self.SECRET_KEY:
                raise ValueError("SECRET_KEY must be replaced before production.")
            if "changethis" in self.CONNECTOR_CREDENTIALS_KEY:
                raise ValueError("CONNECTOR_CREDENTIALS_KEY must be replaced before production.")
            if not self.PII_SALT or len(self.PII_SALT) < 32:
                raise ValueError("PII_SALT must contain at least 32 characters in production.")
        return self


settings = Settings()
