from __future__ import annotations

from typing import Any

from backend.app.core.integrations import scrub_record


def scrub_bundle(record: dict[str, Any]) -> dict[str, Any]:
    return scrub_record(record)