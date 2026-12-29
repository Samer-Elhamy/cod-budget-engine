"""Load separately authored playbook documents with ground-truth isolation and PII scrubbing."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from kb.models import ALLOWED_STATUSES, FORBIDDEN_METADATA_KEYS, KbDocument, contains_forbidden_key
from privacy.scrub import scrub_text

_URL_PATH_RE = re.compile(r"https?://[^\s?#)]+", re.IGNORECASE)
_URL_PATH_NAT_ID_RE = re.compile(
    r"(?<!\d)[23]\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{7}(?!\d)"
)
_URL_PATH_PHONE_RE = re.compile(r"(?<!\d)01[0125]\d{8}(?!\d)")
_URL_PATH_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _reject_surviving_url_path_pii(source_ref: str, *, doc_id: str, origin_file: Path) -> None:
    """Reject a KB document if PII still survives inside a ``source_ref`` URL path."""
    for url_match in _URL_PATH_RE.finditer(source_ref):
        url_path = url_match.group(0)
        if _URL_PATH_EMAIL_RE.search(url_path):
            raise ValueError(
                f"KB document '{doc_id}' source_ref URL path contains unredacted email in {origin_file}"
            )
        if _URL_PATH_PHONE_RE.search(url_path):
            raise ValueError(
                f"KB document '{doc_id}' source_ref URL path contains unredacted phone number in {origin_file}"
            )
        if _URL_PATH_NAT_ID_RE.search(url_path):
            raise ValueError(
                f"KB document '{doc_id}' source_ref URL path contains unredacted national ID in {origin_file}"
            )


_SAFE_SOURCE_REF_RE = re.compile(
    r"https?://doi\.org/10\.\d{4,9}/[^\s,;?#)]+"
    r"|doi:\s*10\.\d{4,9}/[^\s,;?#)]+"
    r"|\bisbn[:\s-]*[0-9][0-9Xx-]{9,16}\b"
    r"|https?://[^\s?#)]+",
    re.IGNORECASE,
)


def scrub_source_ref(value: str) -> str:
    """Scrub PII from ``source_ref`` while preserving structured URL paths, DOIs, and ISBNs.

    URL query strings and any surrounding prose are still scrubbed so embedded
    emails, phone numbers, and standalone national IDs are redacted.
    """
    if not value:
        return ""
    placeholders: dict[str, str] = {}

    def _protect(match: re.Match[str]) -> str:
        token = match.group(0)
        # Never shield an embedded email address or bare Egyptian mobile number inside a ref.
        if "@" in token:
            return scrub_text(token)
        if re.fullmatch(r"https?://[^\s]*\b01[0125]\d{8}\b[^\s]*", token):
            return scrub_text(token)
        key = f"__KB_REF_{len(placeholders)}__"
        placeholders[key] = token
        return key

    protected = _SAFE_SOURCE_REF_RE.sub(_protect, value)
    scrubbed = scrub_text(protected)
    for key, original in placeholders.items():
        scrubbed = scrubbed.replace(key, original)
    return scrubbed

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PLAYBOOKS_DIR = REPO_ROOT / "kb" / "playbooks"
PLAYBOOKS_DIR_ENV = "COD_KB_PLAYBOOKS_DIR"

ALLOWED_KINDS = frozenset({"playbook", "checklist", "glossary", "guideline"})
ALLOWED_TOP_LEVEL_KEYS = frozenset(
    {
        "doc_id",
        "kind",
        "title",
        "text",
        "source_ref",
        "license",
        "language",
        "tags",
        "metadata",
        "status",
        "version",
        "approved_by",
        "approved_at",
    }
)
_FORBIDDEN_PATH_TOKENS = ("causes_known", "causes_sealed", "seed_demo", "sealed")


def _scrub_value(value: Any) -> Any:
    if isinstance(value, str):
        return scrub_text(value)
    if isinstance(value, list):
        return [_scrub_value(v) for v in value]
    if isinstance(value, dict):
        return {k: _scrub_value(v) for k, v in value.items()}
    return value


def validate_kb_path(path: Path) -> Path:
    """Reject simulator, ground-truth, and sealed paths (including via symlinks)."""
    raw_str = str(path).replace("\\", "/").lower()
    raw_parts = [p.lower() for p in path.parts]
    resolved = path.resolve()
    res_str = str(resolved).replace("\\", "/").lower()
    res_parts = [p.lower() for p in resolved.parts]

    if "sim" in raw_parts or "sim" in res_parts:
        raise ValueError(f"Refusing to load KB content from simulator path: {path}")
    for token in _FORBIDDEN_PATH_TOKENS:
        if token in raw_str or token in res_str:
            raise ValueError(f"Refusing to load KB content from forbidden path ({token}): {path}")
    return resolved


def _parse_entry(raw: dict[str, Any], origin_file: Path) -> KbDocument:
    if not isinstance(raw, dict):
        raise ValueError(f"Invalid KB entry (expected object) in {origin_file}")

    for key in raw:
        if isinstance(key, str) and key.strip().lower() in FORBIDDEN_METADATA_KEYS:
            raise ValueError(f"Forbidden field '{key}' in {origin_file}")
    unknown_keys = sorted(k for k in raw if k not in ALLOWED_TOP_LEVEL_KEYS)
    if unknown_keys:
        raise ValueError(
            f"Unknown KB document field(s) {unknown_keys} in {origin_file}; "
            f"allowed={sorted(ALLOWED_TOP_LEVEL_KEYS)}"
        )

    doc_id = str(raw.get("doc_id") or "").strip() if isinstance(raw.get("doc_id"), str) else ""
    kind_raw = raw.get("kind")
    if kind_raw is None:
        kind = "playbook"
    elif isinstance(kind_raw, str):
        kind = kind_raw.strip().lower()
    else:
        raise ValueError(f"Invalid KB kind type {type(kind_raw).__name__} in {origin_file}")
    if kind not in ALLOWED_KINDS:
        raise ValueError(f"Unsupported KB kind '{kind}' in {origin_file}; allowed={sorted(ALLOWED_KINDS)}")

    title = scrub_text(str(raw.get("title") or "").strip())
    text = scrub_text(str(raw.get("text") or "").strip())
    source_ref = scrub_source_ref(str(raw.get("source_ref") or "").strip())
    _reject_surviving_url_path_pii(source_ref, doc_id=doc_id, origin_file=origin_file)
    license_id = str(raw.get("license") or "").strip()
    language = str(raw.get("language") or "ar").strip()

    if "tags" in raw:
        tags_raw = raw["tags"]
        if not isinstance(tags_raw, (list, tuple)):
            raise ValueError(f"KB document '{doc_id}' tags must be a list of non-empty strings in {origin_file}")
        cleaned_tags: list[str] = []
        for idx, item in enumerate(tags_raw):
            if not isinstance(item, str) or not item.strip():
                raise ValueError(f"KB document '{doc_id}' tags[{idx}] must be a non-empty string in {origin_file}")
            cleaned_tags.append(scrub_text(item.strip()))
        tags = tuple(cleaned_tags)
    else:
        tags = ()

    if "metadata" in raw:
        meta_raw = raw["metadata"]
        if not isinstance(meta_raw, dict):
            raise ValueError(f"KB document '{doc_id}' metadata must be a JSON object in {origin_file}")
        forbidden_meta = contains_forbidden_key(meta_raw)
        if forbidden_meta is not None:
            raise ValueError(
                f"Forbidden key '{forbidden_meta}' inside metadata of KB document '{doc_id}' in {origin_file}"
            )
        metadata = _scrub_value(dict(meta_raw))
    else:
        metadata = {}
    metadata.setdefault("origin_file", origin_file.name)

    if "status" not in raw or raw["status"] is None:
        # Missing status never implicitly grants approval.
        status = "draft"
    elif isinstance(raw["status"], str):
        status = raw["status"].strip().lower()
        if status not in ALLOWED_STATUSES:
            raise ValueError(
                f"Invalid KB status {raw['status']!r} in {origin_file}; allowed={sorted(ALLOWED_STATUSES)}"
            )
    else:
        raise ValueError(f"KB document '{doc_id}' status must be a string in {origin_file}")

    version: str | None = None
    if "version" in raw and raw["version"] is not None:
        if not isinstance(raw["version"], str) or not raw["version"].strip():
            raise ValueError(f"KB document '{doc_id}' version must be a non-empty string in {origin_file}")
        version = raw["version"].strip()

    approved_by: str | None = None
    if "approved_by" in raw and raw["approved_by"] is not None:
        if not isinstance(raw["approved_by"], str) or not raw["approved_by"].strip():
            raise ValueError(f"KB document '{doc_id}' approved_by must be a non-empty string in {origin_file}")
        approved_by = raw["approved_by"].strip()

    approved_at: str | None = None
    if "approved_at" in raw and raw["approved_at"] is not None:
        if not isinstance(raw["approved_at"], str) or not raw["approved_at"].strip():
            raise ValueError(f"KB document '{doc_id}' approved_at must be a non-empty ISO-8601 string in {origin_file}")
        approved_at = raw["approved_at"].strip()

    doc = KbDocument(
        doc_id=doc_id,
        kind=kind,
        title=title,
        text=text,
        source_ref=source_ref,
        license=license_id,
        language=language,
        tags=tags,
        metadata=metadata,
        status=status,
        version=version,
        approved_by=approved_by,
        approved_at=approved_at,
    )
    doc.validate()
    return doc


def load_playbook_file(path: Path) -> list[KbDocument]:
    """Load and validate a single JSON playbook file after path firewall and PII scrubbing."""
    resolved = validate_kb_path(path)
    if not resolved.is_file():
        raise FileNotFoundError(f"Playbook file not found: {resolved}")
    payload = json.loads(resolved.read_text(encoding="utf-8"))
    if isinstance(payload, dict) and isinstance(payload.get("documents"), list):
        items = payload["documents"]
    elif isinstance(payload, list):
        items = payload
    else:
        raise ValueError(f"Expected JSON list or {{'documents': [...]}} in {resolved}")
    docs = [_parse_entry(item, resolved) for item in items]
    docs.sort(key=lambda d: d.doc_id)
    return docs


def load_documents(playbooks_dir: Path | None = None, *, approved_only: bool = False) -> list[KbDocument]:
    """Load all validated playbook JSON files from ``playbooks_dir`` (empty dir -> [])."""
    target = Path(playbooks_dir) if playbooks_dir is not None else DEFAULT_PLAYBOOKS_DIR
    resolved_dir = validate_kb_path(target)
    if not resolved_dir.exists():
        return []
    if not resolved_dir.is_dir():
        raise ValueError(f"KB playbooks path is not a directory: {resolved_dir}")

    docs: list[KbDocument] = []
    seen_ids: set[str] = set()
    for json_path in sorted(resolved_dir.glob("*.json")):
        for doc in load_playbook_file(json_path):
            if doc.doc_id in seen_ids:
                raise ValueError(f"Duplicate KB doc_id '{doc.doc_id}' in {json_path}")
            seen_ids.add(doc.doc_id)
            if not approved_only or doc.is_approved:
                docs.append(doc)
    docs.sort(key=lambda d: d.doc_id)
    return docs


def configured_playbooks_dir() -> Path:
    """Return the configured playbooks directory (defaults to empty ``kb/playbooks/``)."""
    env_dir = os.environ.get(PLAYBOOKS_DIR_ENV, "").strip()
    return Path(env_dir) if env_dir else DEFAULT_PLAYBOOKS_DIR


def load_default_documents(*, approved_only: bool = True) -> list[KbDocument]:
    """Load validated playbooks from the configured directory (approved only by default)."""
    return load_documents(configured_playbooks_dir(), approved_only=approved_only)
