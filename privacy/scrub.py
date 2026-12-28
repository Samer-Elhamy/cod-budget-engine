"""Public scrub API."""

from __future__ import annotations

import os
from typing import Any

from privacy import presidio_backend, regex_engine


def _salt() -> str:
    # Environment variables override settings so workers/tests can rotate the
    # salt without importing application state into this module at import time.
    salt = os.environ.get("PII_SALT", "").strip()
    if not salt:
        try:
            from backend.app.core.config import settings
            salt = str(settings.PII_SALT or "").strip()
            environment = settings.ENVIRONMENT
        except Exception:  # noqa: BLE001
            environment = os.environ.get("ENVIRONMENT", "local").strip().lower()
    else:
        environment = os.environ.get("ENVIRONMENT", "local").strip().lower()
    if salt:
        return salt
    if environment == "production":
        raise RuntimeError("PII_SALT is required to scrub customer identifiers in production.")
    return "cod-budget-local-development-only-salt"


def scrub_text(text: str) -> str:
    if text is None:
        return text
    base = regex_engine.scrub_text_regex(text)
    if presidio_backend.available():
        pres = presidio_backend.scrub_text_presidio(base)
        if pres is not None:
            base = regex_engine.scrub_text_regex(pres)
    return base


def scrub_record(record: dict[str, Any], fields: list[str] | None = None) -> dict[str, Any]:
    return regex_engine.scrub_record_regex(record, fields, _salt())
