"""Arabic and Latin normalization + lexical tokenization (no external deps)."""

from __future__ import annotations

import re

_INVISIBLE_CHARS = (
    "\u00ad"
    "\u200b\u200c\u200d\u200e\u200f"
    "\u202a\u202b\u202c\u202d\u202e"
    "\u2060\u2061\u2062\u2063\u2064\u2066\u2067\u2068\u2069"
    "\ufeff"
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
        "\u06cc": "\u064a",  # Persian ی -> ي
        "\u06a9": "\u0643",  # Persian ک -> ك
    }
)

_DIGIT_TRANS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

_TOKEN = re.compile(r"[\w\u0621-\u063a\u0641-\u064a]+", re.UNICODE)

_AR_MULTI_PREFIXES = ("وال", "بال", "فال", "كال", "لال", "ال", "لل")
_AR_SINGLE_PREFIXES = ("و", "ف", "ب", "ل")

_STOPWORDS = frozenset(
    {
        # English
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
        "in", "is", "it", "of", "on", "or", "that", "the", "this", "to",
        "was", "were", "with", "what", "why", "how",
        # Arabic (already normalized: ا/ي/ه, no diacritics)
        "في", "من", "الي", "علي", "عن", "مع", "هذا", "هذه", "ذلك", "تلك",
        "ما", "ماذا", "لماذا", "كيف", "هل", "هو", "هي", "هم", "كان", "او",
        "ثم", "بل", "ان", "لا", "لم", "لن", "قد", "كل", "بعد", "قبل",
    }
)


def normalize_text(text: str) -> str:
    """Normalize Arabic and Latin text for deterministic lexical matching."""
    if not text:
        return ""
    out = text.translate(_INVISIBLE_TRANS)
    out = _AR_DIACRITICS_RE.sub("", out)
    out = out.translate(_AR_LETTER_TRANS)
    out = out.translate(_DIGIT_TRANS)
    return out.lower()


def _stem_arabic(token: str) -> str:
    """Light Arabic prefix stripping without mangling short roots."""
    if not token or not any("\u0600" <= ch <= "\u06ff" for ch in token):
        return token
    for prefix in _AR_MULTI_PREFIXES:
        if token.startswith(prefix) and len(token) - len(prefix) >= 3:
            return token[len(prefix) :]
    for prefix in _AR_SINGLE_PREFIXES:
        if token.startswith(prefix) and len(token) - len(prefix) >= 4:
            return token[len(prefix) :]
    return token


def tokenize(text: str) -> list[str]:
    """Normalize, drop stopwords, apply light Arabic stemming, and tokenize."""
    norm = normalize_text(text)
    raw = _TOKEN.findall(norm)
    tokens: list[str] = []
    for tok in raw:
        if tok in _STOPWORDS:
            continue
        stemmed = _stem_arabic(tok)
        if stemmed in _STOPWORDS:
            continue
        if len(stemmed) > 1 or stemmed.isdigit():
            tokens.append(stemmed)
    return tokens
