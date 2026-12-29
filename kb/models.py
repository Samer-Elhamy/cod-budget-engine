"""Knowledge-base document types."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class KbDocument:
    doc_id: str
    kind: str
    title: str
    text: str
    source_ref: str
    license: str
    language: str = "ar"
    tags: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        """Require non-empty identifiers, content, source reference, and license."""
        for field_name in ("doc_id", "kind", "title", "text", "source_ref", "license"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"KbDocument.{field_name} must be a non-empty string")
        if self.kind.strip().lower() == "known_cause":
            raise ValueError("KbDocument.kind='known_cause' is forbidden to protect evaluation ground truth")


@dataclass(frozen=True)
class SearchHit:
    document: KbDocument
    score: float
    matched_terms: tuple[str, ...] = ()
    injection_flags: tuple[str, ...] = ()
