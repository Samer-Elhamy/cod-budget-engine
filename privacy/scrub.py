"""Public scrub API."""

from __future__ import annotations

import os
from typing import Any

from privacy import presidio_backend, regex_engine


def _salt() -> str:
    salt = os.environ.get("PII_SALT")
    environment = os.environ.get("ENVIRONMENT", "").lower()
    if not environment or not salt:
        try:
            from backend.app.core.config import settings

            environment = environment or settings.ENVIRONMENT.lower()
            salt = salt or settings.PII_SALT
        except Exception:  # noqa: BLE001
            environment = environment or "local"
    if environment == "production":
        if not salt or len(salt) < 32 or salt == "cod-budget-dev-salt":
            raise RuntimeError(
                "PII_SALT must be configured with at least 32 characters in production."
            )
        return salt
    return salt or "cod-budget-dev-salt"


def scrub_text(text: str) -> str:
    if text is None:
        return text
    # Regex path is primary for speed/CI; Presidio enriches when already initialized.
    base = regex_engine.scrub_text_regex(text)
    if presidio_backend.available():
        pres = presidio_backend.scrub_text_presidio(base)
        if pres is not None:
            base = regex_engine.scrub_text_regex(pres)
    return base


def scrub_record(record: dict[str, Any], fields: list[str] | None = None) -> dict[str, Any]:
    return regex_engine.scrub_record_regex(record, fields, _salt())