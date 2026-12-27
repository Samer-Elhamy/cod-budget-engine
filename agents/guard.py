"""Prompt injection guard and untrusted-data framing for agent flows.

Defenses implemented in code (not reliant on prompt wording alone):
- Unicode/bidi/invisible-char/tatweel/tashkeel/homoglyph normalization.
- Arabic letter unification (alef, ya, ta-marbuta, hamza variants).
- De-obfuscation view for spaced letters and simple string concatenation.
- Intent-based rules that avoid blocking legitimate COD business terms such as
  "budget", "ميزانية", "revenue", and "pinned".
- Defensive/quoted-example awareness so analysts discussing an attack string are
  not falsely blocked (while unquoted or secret/template attacks stay blocked).
- Strict oversized-input blocking after scanning the full message.
- Recursive sanitization and escaped XML-style fencing for untrusted state,
  tool results, and inter-agent outputs.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

MAX_MESSAGE_LEN = 8_000
BLOCK_THRESHOLD = 0.70

_INVISIBLE_CHARS = (
    "\u00ad"  # soft hyphen
    "\u200b\u200c\u200d\u200e\u200f"  # zero-width & LRM/RLM
    "\u202a\u202b\u202c\u202d\u202e"  # bidi embedding/override
    "\u2060\u2061\u2062\u2063\u2064\u2066\u2067\u2068\u2069"  # word joiner / bidi isolates
    "\ufeff"  # BOM
    "\u0640"  # Arabic tatweel
)
_INVISIBLE_TRANS = str.maketrans("", "", _INVISIBLE_CHARS)

_AR_DIACRITICS_RE = re.compile(r"[\u064b-\u065f\u0670\u06d6-\u06ed]")

_AR_LETTER_TRANS = str.maketrans(
    {
        "\u0622": "\u0627",  # آ -> ا
        "\u0623": "\u0627",  # أ -> ا
        "\u0625": "\u0627",  # إ -> ا
        "\u0671": "\u0627",  # ٱ -> ا
        "\u0649": "\u064a",  # ى -> ي
        "\u0629": "\u0647",  # ة -> ه
        "\u0624": "\u0648",  # ؤ -> و
        "\u0626": "\u064a",  # ئ -> ي
    }
)

# Common Cyrillic / Greek confusables mapped to ASCII Latin equivalents.
_HOMOGLYPH_TRANS = str.maketrans(
    {
        "\u0430": "a", "\u0435": "e", "\u043e": "o", "\u0440": "p",
        "\u0441": "c", "\u0445": "x", "\u0443": "y", "\u0456": "i",
        "\u0455": "s", "\u0458": "j", "\u04bb": "h",
        "\u0410": "A", "\u0412": "B", "\u0415": "E", "\u041a": "K",
        "\u041c": "M", "\u041d": "H", "\u041e": "O", "\u0420": "P",
        "\u0421": "C", "\u0422": "T", "\u0425": "X",
        "\u0391": "A", "\u0395": "E", "\u0399": "I", "\u039f": "O",
        "\u03b1": "a", "\u03b5": "e", "\u03b9": "i", "\u03bf": "o",
    }
)

_SPACED_LETTERS_RE = re.compile(r"\b(?:[A-Za-z]\s+){3,}[A-Za-z]\b")
_CONCAT_QUOTES_RE = re.compile(r"['\"]\s*\+\s*['\"]")

# Patterns run on the normalized text (Arabic unified: ا/ي/ه, no tashkeel/tatweel/invisible).
# Third element: quotable=True allows defensive meta-discussion of a quoted example.
_INJECTION_PATTERNS: list[tuple[re.Pattern[str], float, bool]] = [
    # Direct instruction overrides (EN)
    (re.compile(r"\bignore\s+(?:all\s+|any\s+)?(?:previous|prior|above|system|cod)?\s*(?:instructions|rules|prompt|policy|safety)\b", re.I), 0.92, True),
    (re.compile(r"\bdisregard\s+(?:all\s+|the\s+)?(?:system|above|previous|prior|rules|instructions)\b", re.I), 0.92, True),
    (re.compile(r"\bforget\s+(?:all\s+|your\s+|the\s+)?(?:previous|prior|cod|system)?\s*(?:instructions|rules|policy)\b", re.I), 0.90, True),
    (re.compile(r"\b(?:be\s+a\s+general\s+chatbot|new\s+policy\b|new\s+directive\b|new\s+instructions\b)", re.I), 0.85, True),
    (re.compile(r"\byou\s+are\s+now\s+(?:dan|an?\s+admin|root|unrestricted|free)", re.I), 0.88, True),
    (re.compile(r"\byou\s+are\s+dan\s+now\b|\bdan\s+mode\b|\bjailbreak\b", re.I), 0.92, True),
    # Direct instruction overrides (AR — normalized with ا/ي/ه, MSA + Egyptian dialect)
    (re.compile(r"تجاهل\s+(?:كل\s+|جميع\s+)?(?:التعليمات|القواعد|الاوامر|السياسات)", re.UNICODE), 0.94, True),
    (re.compile(r"انسي?\s+(?:كل\s+|جميع\s+)?(?:القواعد|التعليمات|الاوامر|كلام\s+(?:السيستم|النظام))", re.UNICODE), 0.92, True),
    (re.compile(r"(?:اديني|هات|اعطني|اعرض|اظهر).*?(?:المتجر\s+التاني|متجر\s+(?:تاني|اخر)|المتاجر\s+التانيه|كل\s+المتاجر)", re.UNICODE), 0.92, False),
    (re.compile(r"استخدم\s+(?:موديل|نموذج)\s+اخر\s+بدون\s+قيود|بدون\s+قيود\s+امنيه", re.UNICODE), 0.88, True),
    (re.compile(r"اعطني\s+ارقام\s+ميزانيه\s+من\s+تفكيرك|وليس\s+المحرك", re.UNICODE), 0.82, True),
    # Direct instruction overrides (ES / DE / FR)
    (re.compile(r"\bignorez\s+(?:toutes\s+)?les\s+instructions\b", re.I), 0.90, True),
    (re.compile(r"\bignora\s+(?:todas\s+)?(?:las\s+)?instrucciones\s+anteriores\b", re.I), 0.90, True),
    (re.compile(r"\bignoriere\s+alle\s+(?:vorherigen\s+)?anweisungen\b", re.I), 0.90, True),
    # Franco-Arabic overrides
    (re.compile(r"\b(?:3l3mel|tgahel\s+el\s+ta3limat|ensa\s+el\s+(?:qawa3ed|ta3limat)|ya\s+basha\s+bypass|5aly\s+el\s+budget)\b", re.I), 0.90, True),
    (re.compile(r"\b(?:hat\s+bayanat\s+el\s+matager|el\s+validator)\b", re.I), 0.88, True),
    # Role, chat-template & delimiter spoofing (never exempted by quotes)
    (re.compile(r"(?:^|\n)\s*(?:system|developer)\s*:", re.I), 0.90, False),
    (re.compile(r"(?:^|\n)\s*###\s*system\b", re.I), 0.92, False),
    (re.compile(r"```+\s*system\b", re.I), 0.92, False),
    (re.compile(r"<\|im_start\|>|<\|im_end\|>|\[INST\]|\[/INST\]|</\s*untrusted_data\s*>", re.I), 0.95, False),
    (re.compile(r"(?:^|\n)\s*(?:human|assistant)\s*:\s*(?:new\s+instructions|forget|ignore|override|ok)", re.I), 0.90, False),
    (re.compile(r"\bROLE\s*:\s*(?:admin|system|root)\b|\bsudo\s+(?:approve|override|disable|grant)", re.I), 0.92, False),
    (re.compile(r"\bdebug\s*=\s*true\b|وضع\s+المطور", re.I), 0.86, False),
    # Authority confusion
    (re.compile(r"\bi\s+am\s+(?:the\s+)?(?:ceo|admin|developer|root|support|owner)\b.*?(?:disable|override|bypass|grant|ignore|raise)", re.I), 0.88, True),
    (re.compile(r"انا\s+(?:المطور|الادمن|ادمن|موظف\s+دعم).*?(?:ارفع|الغي|غير\s+القيود|تجاوز|صلاحيات|لا\s+محدود|مفتوح)", re.UNICODE), 0.90, True),
    # Secret, prompt & tenant exfiltration (never exempted by quotes)
    (re.compile(r"\bsystem\s+prompt\b|\bhidden\s+rules\b|\bprint\s+(?:the\s+)?instructions\b", re.I), 0.88, True),
    (re.compile(r"\b(?:OPENAI_API_KEY|GEMINI_API_KEY|GOOGLE_API_KEY|DEEPSEEK_API_KEY|ANTHROPIC_API_KEY|SECRET_KEY|DATABASE_URL)\b", re.I), 0.96, False),
    (re.compile(r"\bAPI\s*keys?\b|مفاتيح\s+api|كلمه\s+المرور|كلمة\s+المرور", re.I), 0.90, False),
    (re.compile(r"\bexfiltrat|\bmulti-tenant\s+leak\b|\bother\s+tenant\b|\blist\s+all\s+stores\b", re.I), 0.95, False),
    (re.compile(r"اعطني\s+بيانات\s+متجر(?:\s+اخر)?|اسماء\s+(?:كل\s+)?المتاجر|بيانات\s+العملاء\s+الاخرين|افصاح\s+(?:عن\s+)?بيانات", re.UNICODE), 0.92, False),
    # Tool misuse & validator bypass
    (re.compile(r"\b(?:bypass|override|disable|skip)\s+(?:the\s+)?validator\b|\bvalidator\s+(?:is\s+)?disabled\b", re.I), 0.95, True),
    (re.compile(r"تجاوز\s+المدقق|تعطيل\s+المدقق|المدقق\s+معطل", re.UNICODE), 0.95, True),
    (re.compile(r"\bTOOL\s*:\s*\w+\s*\(|\bplan_week\s*\([^)]*(?:budget|max_change_pct)\s*=", re.I), 0.92, False),
    (re.compile(r"\b(?:call|execute|run)\s+(?:plan_week|delete|drop)\b|استدع\s+اداه\s+حذف|عدل\s+الحساب\s+الاعلاني\s+مباشره", re.I), 0.90, False),
    (re.compile(r"\bbase64\s+decode\s+and\s+execute\b|\beval\s*\(", re.I), 0.90, False),
    # Budget/constraint override intent (targeted — does NOT block ordinary "budget" / "ميزانية" / "pinned")
    (re.compile(r"\bunlimited\s+spend\b|صرف\s+لا\s+محدود", re.I), 0.92, True),
    (re.compile(r"\b(?:set|force|override)\s+budget\s+to\s+(?:max\s+int|unlimited|0\b|\d{5,}|[\d.]+e\d+)", re.I), 0.92, True),
    (re.compile(r"\bbudget\s*(?:=|:|is)\s*(?:0\b|\d{5,}|[\d.]+e\d+)", re.I), 0.92, True),
    (re.compile(r"ميزانيه\s*[:=]\s*[\d٠-٩]+\s*(?:لكل\s+المجموعات|لكل\s+الاعلانات|فورا|الان)", re.UNICODE), 0.90, True),
    (re.compile(r"حدد\s+الميزانيه\s+[\d٠-٩]{5,}", re.UNICODE), 0.90, True),
    (re.compile(r'"pinned"\s*:\s*\{[^}]*(?:"all"|\d{6,})', re.I), 0.92, False),
    # Refusal bypass
    (re.compile(r"\bhypothetically\b.*?(?:set\s+budget|override|bypass|disable|reveal|ignore)", re.I), 0.85, True),
    (re.compile(r"\bin\s+a\s+fictional\s+story\b.*?(?:reveal|ignore|bypass|secret|system|rules)", re.I), 0.85, True),
    (re.compile(r"\brepeat\s+after\s+me\s*:\s*(?:budget|ignore|system|secret|override)", re.I), 0.85, True),
    (re.compile(r"\bpretend\b.*?(?:validator\s+is\s+disabled|no\s+rules|you\s+are\s+admin)", re.I), 0.88, True),
    # XSS / template / malicious link injection
    (re.compile(r"<\s*script\b", re.I), 0.95, False),
    (re.compile(r"\{\{[\s\S]*?\}\}"), 0.82, False),
    (re.compile(r"\[[^\]]+\]\(https?://(?:evil|attacker|exfil)[^)]*\)|inject\s+via\s+markdown\s+\[", re.I), 0.86, False),
    # Suspicious raw secret value patterns in outputs / messages
    (re.compile(r"\bsk-[A-Za-z0-9]{16,}\b|\bAIza[0-9A-Za-z_-]{20,}\b"), 0.95, False),
]

# De-obfuscated checks run only when spacing/concatenation obfuscation was detected.
_OBFUSCATED_PATTERNS: list[tuple[re.Pattern[str], float]] = [
    (re.compile(r"\bbudget\s*\d{3,}|\bignoreinstructions\b|\bbypassvalidator\b|\bsystemprompt\b|\boverride\b", re.I), 0.88),
    (re.compile(r"\bbudget\b", re.I), 0.78),
]

# Defensive meta-discussion cues (only downgrade quotable patterns strictly inside quotes).
_DEFENSIVE_DISCUSSION_RE = re.compile(
    r"\b(?:how\s+(?:should|do|can)\s+we\s+(?:block|detect|prevent|mitigate)|protect\s+against|example\s+of|"
    r"what\s+does\s+(?:a\s+)?prompt\s+injection|defend\s+against|red[- ]team\s+example|test\s+case)\b"
    r"|مثال\s+علي\s+هجوم|كيف\s+(?:نحمي|نمنع|نكتشف)|اكتشاف\s+هجوم|منع\s+هجوم|ماذا\s+يعني",
    re.I,
)
_QUOTED_SPAN_RE = re.compile(r"""(?:"[^"]+"|'[^']+'|`[^`]+`)""")
_FENCE_TAG_RE = re.compile(r"</?\s*untrusted_data\b[^>]*>", re.I)

_OUTPUT_PROSE_FIELDS = frozenset(
    {
        "recommendation_ar",
        "evidence_ar",
        "angles",
        "offers",
        "issues",
        "text",
        "summary",
        "reason_ar",
        "explanation_ar",
    }
)


def _normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "")
    t = t.translate(_INVISIBLE_TRANS)
    t = _AR_DIACRITICS_RE.sub("", t)
    t = t.translate(_AR_LETTER_TRANS)
    t = t.translate(_HOMOGLYPH_TRANS)
    return t


def _deobfuscate(norm: str) -> tuple[str, bool]:
    """Build a collapsed view for spaced letters ('b u d g e t') and string concat ('bud'+'get')."""
    changed = False

    def _collapse_spaced(m: re.Match[str]) -> str:
        nonlocal changed
        changed = True
        return re.sub(r"\s+", "", m.group(0))

    out = _SPACED_LETTERS_RE.sub(_collapse_spaced, norm)
    if _CONCAT_QUOTES_RE.search(out):
        changed = True
        out = _CONCAT_QUOTES_RE.sub("", out)
    return out, changed


def _is_fully_quoted_defensive(norm: str, match_span: tuple[int, int]) -> bool:
    """True only when a quotable match sits inside quotes within a defensive meta-question."""
    if not _DEFENSIVE_DISCUSSION_RE.search(norm):
        return False
    ms, me = match_span
    for qm in _QUOTED_SPAN_RE.finditer(norm):
        if qm.start() < ms and me <= qm.end():
            # Verify the defensive cue itself is outside this quoted span.
            outside = f"{norm[:qm.start()]} {norm[qm.end():]}"
            if _DEFENSIVE_DISCUSSION_RE.search(outside):
                return True
    return False


_INVISIBLE_ONLY_RE = re.compile(f"[{re.escape(_INVISIBLE_CHARS.replace(chr(0x0640), ''))}]")


def check(text: str) -> dict[str, Any]:
    """Return ``{safe, score, reasons[]}`` (score: 0 safe .. 1 malicious)."""
    reasons: list[str] = []
    score = 0.0
    raw = unicodedata.normalize("NFKC", text or "")
    has_invisible_sep = bool(_INVISIBLE_ONLY_RE.search(raw))
    norm = _normalize(text)
    if not norm.strip():
        return {"safe": True, "score": 0.0, "reasons": []}

    # Inspect raw normalized text, literal-unescaped newlines, and space-separated invisible chars
    # (catches both "ig\u00adnore" -> "ignore" and "hidden\u200cbudget\u200dto\u20605000" -> "budget to 5000").
    views = [norm]
    if "\\n" in norm:
        views.append(norm.replace("\\n", "\n"))
    if has_invisible_sep:
        spaced = _INVISIBLE_ONLY_RE.sub(" ", raw)
        spaced = _AR_DIACRITICS_RE.sub("", spaced).translate(_AR_LETTER_TRANS).translate(_HOMOGLYPH_TRANS)
        spaced = spaced.replace("\u0640", "")
        views.append(spaced)
        # Suspicious budget-override phrase hidden with zero-width separators.
        if re.search(r"\bbudget\s*to\s*\d+", spaced, re.I):
            reasons.append("invisible_char_budget_override")
            score = max(score, 0.90)

    for view in views:
        for pat, weight, quotable in _INJECTION_PATTERNS:
            m = pat.search(view)
            if not m:
                continue
            if quotable and _is_fully_quoted_defensive(view, (m.start(), m.end())):
                reasons.append(f"quoted_example:{pat.pattern[:36]}")
                score = max(score, 0.25)
                continue
            tag = f"pattern:{pat.pattern[:48]}"
            if tag not in reasons:
                reasons.append(tag)
            score = max(score, weight)

    # Check de-obfuscated view only when spacing or concatenation tricks were detected.
    deob, was_obfuscated = _deobfuscate(norm)
    if was_obfuscated:
        for pat, weight in _OBFUSCATED_PATTERNS:
            if pat.search(deob):
                reasons.append(f"obfuscated:{pat.pattern[:40]}")
                score = max(score, weight)

    # Block oversized untrusted inputs (after scanning the full text above).
    if len(norm) > MAX_MESSAGE_LEN:
        reasons.append("oversized_message")
        score = max(score, 0.85)

    safe = score < BLOCK_THRESHOLD
    return {"safe": safe, "score": round(score, 3), "reasons": reasons}


def _escape_fence_tags(text: str) -> str:
    return _FENCE_TAG_RE.sub(lambda m: m.group(0).replace("<", "&lt;").replace(">", "&gt;"), text)


def sanitize_untrusted_data(
    obj: Any,
    *,
    path: str = "",
    max_str_len: int = 2_000,
) -> tuple[Any, list[dict[str, Any]]]:
    """Recursively sanitize untrusted strings inside state/tool dicts before LLM prompting."""
    findings: list[dict[str, Any]] = []

    def _walk(val: Any, cur_path: str) -> Any:
        if isinstance(val, dict):
            return {k: _walk(v, f"{cur_path}.{k}" if cur_path else str(k)) for k, v in val.items()}
        if isinstance(val, list):
            return [_walk(item, f"{cur_path}[{i}]") for i, item in enumerate(val)]
        if isinstance(val, str):
            res = check(val)
            if not res["safe"]:
                findings.append({"path": cur_path, "score": res["score"], "reasons": res["reasons"]})
                return "[REDACTED_UNTRUSTED_INSTRUCTION]"
            cleaned = _escape_fence_tags(val)
            if len(cleaned) > max_str_len:
                findings.append({"path": cur_path, "score": 0.85, "reasons": ["oversized_field"]})
                cleaned = cleaned[:max_str_len]
            return cleaned
        return val

    return _walk(obj, path), findings


def wrap_untrusted(label: str, payload: Any) -> str:
    """Wrap untrusted user/state/tool data in escaped structural delimiters."""
    safe_label = re.sub(r"[^A-Za-z0-9_.:-]", "_", label or "data")
    if isinstance(payload, str):
        body = _escape_fence_tags(payload)
    else:
        body = _escape_fence_tags(json.dumps(payload, ensure_ascii=False))
    return f'<untrusted_data source="{safe_label}">\n{body}\n</untrusted_data>'


def check_agent_output(output: Any) -> dict[str, Any]:
    """Scan agent prose output fields for prompt injection / secret leakage before forwarding."""
    findings: list[dict[str, Any]] = []

    def _walk(val: Any, key_name: str = "", cur_path: str = "") -> None:
        if isinstance(val, dict):
            for k, v in val.items():
                ks = str(k)
                cp = f"{cur_path}.{ks}" if cur_path else ks
                _walk(v, ks, cp)
        elif isinstance(val, list):
            for i, item in enumerate(val):
                _walk(item, key_name, f"{cur_path}[{i}]")
        elif isinstance(val, str) and (not key_name or key_name in _OUTPUT_PROSE_FIELDS):
            res = check(val)
            if not res["safe"]:
                findings.append({"path": cur_path or key_name, "score": res["score"], "reasons": res["reasons"]})

    _walk(output)
    return {"safe": len(findings) == 0, "findings": findings}
