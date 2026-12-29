"""Knowledge-base document types and governance validation."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

ALLOWED_STATUSES = frozenset({"draft", "pending_review", "approved", "deprecated"})
FORBIDDEN_METADATA_KEYS = frozenset({"related_known_cause"})


def contains_forbidden_key(value: Any, forbidden: frozenset[str] = FORBIDDEN_METADATA_KEYS) -> str | None:
    """Recursively return the first forbidden key found inside nested dicts/lists."""
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str) and key.strip().lower() in forbidden:
                return key
            nested = contains_forbidden_key(item, forbidden)
            if nested is not None:
                return nested
    elif isinstance(value, (list, tuple)):
        for item in value:
            nested = contains_forbidden_key(item, forbidden)
            if nested is not None:
                return nested
    return None


def is_valid_iso_date_or_datetime(value: str) -> bool:
    """Return True if *value* is a valid ISO-8601 date or datetime string."""
    raw = value.strip()
    if not raw:
        return False
    if "T" in raw or "t" in raw or " " in raw:
        try:
            datetime.fromisoformat(raw.replace("Z", "+00:00").replace("z", "+00:00"))
            return True
        except ValueError:
            return False
    try:
        date.fromisoformat(raw)
        return True
    except ValueError:
        return False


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
    status: str = "draft"
    version: str | None = None
    approved_by: str | None = None
    approved_at: str | None = None

    @property
    def is_approved(self) -> bool:
        return self.status == "approved"

    def validate(self) -> None:
        """Require provenance, strict field types, forbidden-key isolation, and approval governance."""
        for field_name in ("doc_id", "kind", "title", "text", "source_ref", "license", "language"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"KbDocument.{field_name} must be a non-empty string")
        if self.kind.strip().lower() == "known_cause":
            raise ValueError("KbDocument.kind='known_cause' is forbidden to protect evaluation ground truth")

        if not isinstance(self.tags, tuple):
            raise ValueError("KbDocument.tags must be a tuple of non-empty strings")
        for idx, tag in enumerate(self.tags):
            if not isinstance(tag, str) or not tag.strip():
                raise ValueError(f"KbDocument.tags[{idx}] must be a non-empty string")

        if not isinstance(self.metadata, dict):
            raise ValueError("KbDocument.metadata must be a dict")
        forbidden = contains_forbidden_key(self.metadata)
        if forbidden is not None:
            raise ValueError(f"Forbidden key '{forbidden}' inside KbDocument.metadata")

        if not isinstance(self.status, str) or self.status.strip().lower() not in ALLOWED_STATUSES:
            raise ValueError(
                f"KbDocument.status must be one of {sorted(ALLOWED_STATUSES)}, got {self.status!r}"
            )
        if self.version is not None and (not isinstance(self.version, str) or not self.version.strip()):
            raise ValueError("KbDocument.version must be a non-empty string when provided")

        if self.approved_by is not None and (not isinstance(self.approved_by, str) or not self.approved_by.strip()):
            raise ValueError("KbDocument.approved_by must be a non-empty string when provided")
        if self.approved_at is not None and (
            not isinstance(self.approved_at, str) or not is_valid_iso_date_or_datetime(self.approved_at)
        ):
            raise ValueError(
                f"KbDocument.approved_at must be a valid ISO-8601 date or datetime, got {self.approved_at!r}"
            )

        if self.status.strip().lower() == "approved":
            if not isinstance(self.approved_by, str) or not self.approved_by.strip():
                raise ValueError("Approved KbDocument requires non-empty 'approved_by'")
            if not isinstance(self.approved_at, str) or not is_valid_iso_date_or_datetime(self.approved_at):
                raise ValueError("Approved KbDocument requires valid ISO-8601 'approved_at'")


@dataclass(frozen=True)
class SearchHit:
    document: KbDocument
    score: float
    matched_terms: tuple[str, ...] = ()
    injection_flags: tuple[str, ...] = ()
