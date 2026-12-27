"""Load separately authored playbook documents with ground-truth isolation and PII scrubbing."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from kb.models import KbDocument
from privacy.scrub import scrub_text

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PLAYBOOKS_DIR = REPO_ROOT / "kb" / "playbooks"
PLAYBOOKS_DIR_ENV = "COD_KB_PLAYBOOKS_DIR"

ALLOWED_KINDS = frozenset({"playbook", "checklist", "glossary", "guideline"})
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
    doc_id = str(raw.get("doc_id") or "").strip()
    kind = str(raw.get("kind") or "playbook").strip().lower()
    if kind not in ALLOWED_KINDS:
        raise ValueError(f"Unsupported KB kind '{kind}' in {origin_file}; allowed={sorted(ALLOWED_KINDS)}")

    title = scrub_text(str(raw.get("title") or "").strip())
    text = scrub_text(str(raw.get("text") or "").strip())
    source_ref = str(raw.get("source_ref") or "").strip()
    license_id = str(raw.get("license") or "").strip()
    language = str(raw.get("language") or "ar").strip()
    tags_raw = raw.get("tags") or ()
    tags = tuple(str(t).strip() for t in tags_raw if str(t).strip()) if isinstance(tags_raw, (list, tuple)) else ()
    meta_raw = raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {}
    metadata = _scrub_value(dict(meta_raw))
    metadata.setdefault("origin_file", origin_file.name)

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


def load_documents(playbooks_dir: Path | None = None) -> list[KbDocument]:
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
            docs.append(doc)
    docs.sort(key=lambda d: d.doc_id)
    return docs


def configured_playbooks_dir() -> Path:
    """Return the configured playbooks directory (defaults to empty ``kb/playbooks/``)."""
    env_dir = os.environ.get(PLAYBOOKS_DIR_ENV, "").strip()
    return Path(env_dir) if env_dir else DEFAULT_PLAYBOOKS_DIR


def load_default_documents() -> list[KbDocument]:
    """Load validated playbooks from the configured directory."""
    return load_documents(configured_playbooks_dir())
