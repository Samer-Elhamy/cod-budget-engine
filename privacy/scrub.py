"""Public scrub API."""

from __future__ import annotations

import os
from typing import Any

from privacy import presidio_backend, regex_engine


def _salt() -> str:
    return os.environ.get("PII_SALT", "cod-budget-dev-salt")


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