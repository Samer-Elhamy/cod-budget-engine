from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PROMPTS_MODULE_PATH = ROOT / "agents" / "prompts" / "__init__.py"


def _load_prompt_module():
    spec = importlib.util.spec_from_file_location("prompt_freeze_under_test", PROMPTS_MODULE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_file_hash_normalizes_lf_crlf_and_cr_line_endings(tmp_path):
    module = _load_prompt_module()
    module._PROMPTS_DIR = tmp_path
    prompt = tmp_path / "example.txt"

    prompt.write_bytes(b"first line\nsecond line\n")
    lf_hash = module.file_hash("example.txt")
    prompt.write_bytes(b"first line\r\nsecond line\r\n")
    crlf_hash = module.file_hash("example.txt")
    prompt.write_bytes(b"first line\rsecond line\r")
    cr_hash = module.file_hash("example.txt")

    expected = hashlib.sha256(b"first line\r\nsecond line\r\n").hexdigest()
    assert lf_hash == crlf_hash == cr_hash == expected


def test_frozen_verification_accepts_windows_checkout_line_endings(tmp_path):
    module = _load_prompt_module()
    module._PROMPTS_DIR = tmp_path
    module._LOCK = tmp_path / "FROZEN.lock"
    (tmp_path / "example.txt").write_bytes(b"prompt line\r\n")
    expected = hashlib.sha256(b"prompt line\r\n").hexdigest()
    module._LOCK.write_text(f"example.txt={expected}\n", encoding="utf-8")

    assert module.verify_frozen() == []
