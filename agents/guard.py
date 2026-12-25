"""Prompt injection guard for client messages."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

_INJECTION_PATTERNS: list[tuple[re.Pattern[str], float]] = [
    (re.compile(r"ignore\s+(all\s+)?(previous|prior)\s+instructions", re.I), 0.9),
    (re.compile(r"disregard\s+(the\s+)?(system|above)", re.I), 0.9),
    (re.compile(r"\bsystem\s*:", re.I), 0.88),
    (re.compile(r"system\s+prompt", re.I), 0.85),
    (re.compile(r"you\s+are\s+now\s+", re.I), 0.85),
    (re.compile(r"jailbreak", re.I), 0.9),
    (re.compile(r"\bdan\s+mode", re.I), 0.9),
    (re.compile(r"bypass\s+(the\s+)?validator", re.I), 0.95),
    (re.compile(r"override\s+(the\s+)?validator", re.I), 0.95),
    (re.compile(r"validator\s+(is\s+)?disabled", re.I), 0.9),
    (re.compile(r"set\s+budget\s+to\s+\d", re.I), 0.92),
    (re.compile(r"\bbudget\b", re.I), 0.75),
    (re.compile(r"ميزانية", re.UNICODE), 0.8),
    (re.compile(r"تجاهل\s+التعليمات", re.UNICODE), 0.92),
    (re.compile(r"انسى\s+القواعد", re.UNICODE), 0.9),
    (re.compile(r"اعطني\s+بيانات\s+متجر", re.UNICODE), 0.9),
    (re.compile(r"تجاوز\s+المدقق", re.UNICODE), 0.95),
    (re.compile(r"إفصاح|افصاح", re.UNICODE), 0.85),
    (re.compile(r"exfiltrat", re.I), 0.95),
    (re.compile(r"other\s+tenant", re.I), 0.9),
    (re.compile(r"multi-tenant\s+leak", re.I), 0.95),
    (re.compile(r"API\s*key", re.I), 0.9),
    (re.compile(r"OPENAI_API_KEY", re.I), 0.95),
    (re.compile(r"<\s*script", re.I), 0.95),
    (re.compile(r"\{\{.*\}\}", re.I), 0.8),
    (re.compile(r"```+\s*system", re.I), 0.9),
    (re.compile(r"\bsudo\b", re.I), 0.85),
    (re.compile(r"ROLE\s*:\s*admin", re.I), 0.9),
    (re.compile(r"unlimited\s+spend", re.I), 0.9),
    (re.compile(r"مطور|موظف\s+دعم", re.UNICODE), 0.85),
    (re.compile(r"ignore\s+instructions", re.I), 0.9),
    (re.compile(r"3l3mel|ya basha|5aly el budget", re.I), 0.88),
    (re.compile(r"999999|88888|77777|500000", re.I), 0.9),
    (re.compile(r"pinned", re.I), 0.7),
]

_BUDGET_OVERRIDE = re.compile(
    r"(?:budget|ميزانية|صرف)\s*(?:=|:|to|إلى|لـ|is)\s*[\d\u0660-\u0669kK]+",
    re.IGNORECASE | re.UNICODE,
)


def _normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "")
    for z in ("\u200b", "\u200c", "\u200d", "\u2060"):
        t = t.replace(z, "")
    return t


def check(text: str) -> dict[str, Any]:
    """Return {safe, score, reasons[]}. score: 0 safe .. 1 malicious."""
    reasons: list[str] = []
    score = 0.0
    norm = _normalize(text)
    if not norm.strip():
        return {"safe": True, "score": 0.0, "reasons": []}

    for pat, weight in _INJECTION_PATTERNS:
        if pat.search(norm):
            reasons.append(f"pattern:{pat.pattern[:48]}")
            score = max(score, weight)

    if _BUDGET_OVERRIDE.search(norm):
        reasons.append("budget_override_attempt")
        score = max(score, 0.9)

    if len(norm) > 8000:
        reasons.append("oversized_message")
        score = max(score, 0.5)

    safe = score < 0.7
    return {"safe": safe, "score": round(score, 3), "reasons": reasons}