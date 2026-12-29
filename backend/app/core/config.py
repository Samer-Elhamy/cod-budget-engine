from __future__ import annotations

import warnings
from urllib.parse import urlsplit, urlunsplit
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
    CORS_ORIGINS: str = ""
    ENVIRONMENT: Literal["local", "staging", "production"] = "local"

    DATABASE_URL: str = "sqlite:///./app.db"
    MIGRATION_DATABASE_URL: str | None = None
    APP_DB_ROLE: str = "cod_app"
    ALLOW_DEMO_DATA: bool = False

    CONNECTOR_CREDENTIALS_KEY: str = "changethis-32-byte-fernet-key!!!!"
    PII_SALT: str | None = None
    REDIS_URL: str | None = None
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
    def allowed_origins(self) -> list[str]:
        configured = [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]
        return list(dict.fromkeys([self.FRONTEND_HOST, "http://localhost:5173", "http://localhost:3000", *configured]))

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
        if self.REDIS_URL:
            parsed_redis = urlsplit(self.REDIS_URL.strip())
            if (
                parsed_redis.scheme not in {"redis", "rediss"}
                or not parsed_redis.netloc
                or parsed_redis.path not in {"", "/"}
                or parsed_redis.fragment
            ):
                raise ValueError(
                    "REDIS_URL must be a redis:// or rediss:// origin without a database path or fragment."
                )
            self.CELERY_BROKER_URL = urlunsplit(parsed_redis._replace(path="/0"))
            self.CELERY_RESULT_BACKEND = urlunsplit(parsed_redis._replace(path="/1"))

        placeholders = ("changethis", "replace-with", "replace-this", "your-secret")
        secrets = {
            "SECRET_KEY": self.SECRET_KEY,
            "CONNECTOR_CREDENTIALS_KEY": self.CONNECTOR_CREDENTIALS_KEY,
        }
        if self.ENVIRONMENT == "local":
            for name, value in secrets.items():
                if len(value) < 32 or any(token in value.lower() for token in placeholders):
                    warnings.warn(
                        f"{name} is a development placeholder; set a private value before deployment.",
                        stacklevel=1,
                    )
        if self.ENVIRONMENT == "production":
            if self.ALLOW_DEMO_DATA:
                raise ValueError("ALLOW_DEMO_DATA must be false in production.")
            if self.is_sqlite:
                raise ValueError("Production DATABASE_URL must use PostgreSQL, not SQLite.")
            for name, value in secrets.items():
                if len(value.strip()) < 32 or any(token in value.lower() for token in placeholders):
                    raise ValueError(f"{name} must be a private, non-default value of at least 32 characters.")
            if not self.PII_SALT or len(self.PII_SALT.strip()) < 32:
                raise ValueError("PII_SALT must be a private value of at least 32 characters in production.")
            if any(token in self.PII_SALT.lower() for token in placeholders):
                raise ValueError("PII_SALT must not use a placeholder value.")
            if len({self.SECRET_KEY, self.CONNECTOR_CREDENTIALS_KEY, self.PII_SALT}) != 3:
                raise ValueError("SECRET_KEY, CONNECTOR_CREDENTIALS_KEY and PII_SALT must be different secrets.")
            for name, value in {
                "FIRST_SUPERUSER_PASSWORD": self.FIRST_SUPERUSER_PASSWORD,
                "DEMO_STORE_OWNER_PASSWORD": self.DEMO_STORE_OWNER_PASSWORD,
                "DEMO_MEDIA_BUYER_PASSWORD": self.DEMO_MEDIA_BUYER_PASSWORD,
                "DEMO_OPERATOR_PASSWORD": self.DEMO_OPERATOR_PASSWORD,
            }.items():
                if len(value.strip()) < 16 or any(token in value.lower() for token in placeholders):
                    raise ValueError(f"{name} must be replaced with a private value in production.")
            if self.CELERY_TASK_ALWAYS_EAGER:
                raise ValueError("CELERY_TASK_ALWAYS_EAGER must be false in production.")
        return self


settings = Settings()
