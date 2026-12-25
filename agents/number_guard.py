"""Strip/flag numbers in LLM output not present in tool results."""

from __future__ import annotations

import re
from typing import Any

_NUM = re.compile(r"(?<!\w)(?:\d{1,3}(?:,\d{3})*|\d+)(?:\.\d+)?(?!\w)")


def collect_allowed_numbers(tool_results: list[dict[str, Any]]) -> set[str]:
    allowed: set[str] = set()

    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)
        elif isinstance(obj, (int, float)):
            allowed.add(str(obj))
            allowed.add(f"{obj:.2f}".rstrip("0").rstrip("."))
        elif isinstance(obj, str):
            for m in _NUM.findall(obj):
                allowed.add(m.replace(",", ""))

    for tr in tool_results:
        walk(tr)
    allowed.update({"0", "1", "0.1", "0.2", "0.3", "0.25", "20", "30"})
    return allowed


def audit_numbers(text: str, allowed: set[str]) -> tuple[str, list[str]]:
    flags: list[str] = []

    def repl(m: re.Match[str]) -> str:
        raw = m.group(0).replace(",", "")
        if raw in allowed:
            return m.group(0)
        flags.append(raw)
        return "[NUM?]"

    cleaned = _NUM.sub(repl, text)
    return cleaned, flags