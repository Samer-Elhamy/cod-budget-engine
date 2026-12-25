"""Simple lexical tokenization (Arabic + Latin, no external deps)."""

from __future__ import annotations

import re

_TOKEN = re.compile(r"[\w\u0600-\u06FF]+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    raw = _TOKEN.findall(text.lower())
    return [t for t in raw if len(t) > 1 or t.isdigit()]