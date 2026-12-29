from __future__ import annotations

import pytest
from pydantic import ValidationError

from backend.app.core.config import Settings


def _production_settings(**overrides):
    values = {
        "ENVIRONMENT": "production",
        "DATABASE_URL": "postgresql+psycopg://app:strong-password@localhost/cod_budget",
        "ALLOW_DEMO_DATA": False,
        "SECRET_KEY": "secret-key-with-at-least-32-unique-characters",
        "CONNECTOR_CREDENTIALS_KEY": "connector-key-with-at-least-32-unique-characters",
        "PII_SALT": "stable-private-pii-salt-with-32-characters",
        "FIRST_SUPERUSER_PASSWORD": "super-admin-private-password",
        "DEMO_STORE_OWNER_PASSWORD": "store-owner-private-password",
        "DEMO_MEDIA_BUYER_PASSWORD": "media-buyer-private-password",
        "DEMO_OPERATOR_PASSWORD": "operator-private-password",
        "CELERY_TASK_ALWAYS_EAGER": False,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_production_settings_accept_private_secrets_and_postgres() -> None:
    settings = _production_settings()
    assert settings.ENVIRONMENT == "production"
    assert settings.DATABASE_URL.startswith("postgresql+psycopg://")


@pytest.mark.parametrize(
    "overrides",
    [
        {"SECRET_KEY": "changethis"},
        {"CONNECTOR_CREDENTIALS_KEY": "replace-this-key"},
        {"PII_SALT": None},
        {"PII_SALT": "replace-this-salt-with-more-than-thirty-two-characters"},
        {"ALLOW_DEMO_DATA": True},
        {"DATABASE_URL": "sqlite:///./production.db"},
        {"CELERY_TASK_ALWAYS_EAGER": True},
        {"FIRST_SUPERUSER_PASSWORD": "changethis"},
    ],
)
def test_production_settings_reject_insecure_configuration(overrides) -> None:
    with pytest.raises(ValidationError):
        _production_settings(**overrides)


def test_production_settings_require_distinct_secrets() -> None:
    with pytest.raises(ValidationError):
        _production_settings(PII_SALT="secret-key-with-at-least-32-unique-characters")


def test_redis_url_derives_separate_celery_databases() -> None:
    settings = _production_settings(
        REDIS_URL="redis://default:private-password@redis.internal:6379"
    )
    assert settings.CELERY_BROKER_URL == "redis://default:private-password@redis.internal:6379/0"
    assert settings.CELERY_RESULT_BACKEND == "redis://default:private-password@redis.internal:6379/1"


def test_redis_url_rejects_embedded_database_path() -> None:
    with pytest.raises(ValidationError):
        _production_settings(REDIS_URL="redis://redis.internal:6379/4")
