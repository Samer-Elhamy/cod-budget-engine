"""Prompt loading and freeze verification."""

from __future__ import annotations

import hashlib
from pathlib import Path

_PROMPTS_DIR = Path(__file__).resolve().parent
_LOCK = _PROMPTS_DIR / "FROZEN.lock"

PROMPT_FILES = (
    "diagnostician.txt",
    "analyst.txt",
    "constraint_translator.txt",
    "creative.txt",
    "critic.txt",
    "orchestrator.txt",
)


def load(name: str) -> str:
    path = _PROMPTS_DIR / name
    return path.read_text(encoding="utf-8")


def file_hash(name: str) -> str:
    """Hash prompt bytes after normalizing platform-specific line endings."""
    data = (_PROMPTS_DIR / name).read_bytes()
    normalized_lf = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    # FROZEN.lock was sealed with CRLF hashes. Re-emit that canonical form
    # after normalization so the existing lock remains valid on every OS.
    canonical = normalized_lf.replace(b"\n", b"\r\n")
    return hashlib.sha256(canonical).hexdigest()


def frozen_hashes() -> dict[str, str]:
    if not _LOCK.is_file():
        return {}
    lines = _LOCK.read_text(encoding="utf-8").strip().splitlines()
    out: dict[str, str] = {}
    for line in lines:
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def verify_frozen() -> list[str]:
    """Return list of drift errors (empty if ok or lock missing)."""
    expected = frozen_hashes()
    if not expected:
        return []
    errors: list[str] = []
    for name, h in expected.items():
        if file_hash(name) != h:
            errors.append(f"Prompt drift: {name}")
    return errors


def write_freeze_lock() -> None:
    rows = ["# Prompt freeze hashes — do not edit prompts after sealing causes"]
    for name in PROMPT_FILES:
        rows.append(f"{name}={file_hash(name)}")
    _LOCK.write_text("\n".join(rows) + "\n", encoding="utf-8")
