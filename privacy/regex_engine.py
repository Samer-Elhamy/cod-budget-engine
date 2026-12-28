"""Regex-based PII scrubbing (always available; Presidio optional)."""

from __future__ import annotations

import hashlib
import re
from typing import Any

EGYPT_MOBILE = re.compile(
    r"(?:(?:\+20|0020)\s*0?1[0125][0-9\u0660-\u0669]{8,9}"
    r"|(?<![0-9])0?1[0125][0-9\u0660-\u0669]{8}(?![0-9]))",
    re.UNICODE,
)
NATIONAL_ID = re.compile(r"(?<![0-9])[0-9\u0660-\u0669]{14}(?![0-9])")
EMAIL = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
ARABIC_NAME = re.compile(
    r"(?<!\w)(?:محمد|أحمد|احمد|مصطفى|علي|حسن|مريم|فاطمة|سارة|نور|خالد|عمر|يوسف|إبراهيم|ابراهيم)"
    r"(?:\s+(?:محمد|أحمد|احمد|علي|حسن|السيد|عبد|عبدال|إبراهيم|ابراهيم)){0,3}(?!\w)",
    re.UNICODE,
)
ADDRESS = re.compile(
    r"(?:شارع|ش\.|عمارة|عماره|الدور|مدينة|محافظة|القاهرة|الجيزة|الإسكندرية|اسكندرية|"
    r"الدقهلية|الشرقية|البحيرة|المنوفية|القليوبية|الغربية|كفر الشيخ|سوهاج|أسيوط|اسيوط|"
    r"المنيا|بني سويف|الفيوم|الإسماعيلية|بورسعيد|دمياط|السويس|شمال سيناء|جنوب سيناء|"
    r"البحر الأحمر|الوادي الجديد|مطروح|الأقصر|أسوان|اسوان)[^\n،,]{0,80}",
    re.UNICODE,
)

_ARABIC_INDIC = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def _normalize_digits(text: str) -> str:
    return text.translate(_ARABIC_INDIC)


def _hash_id(value: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{value}".encode()).hexdigest()[:16]


def scrub_text_regex(text: str) -> str:
    if not text:
        return text
    normalized = _normalize_digits(text)
    normalized = EGYPT_MOBILE.sub("<PHONE>", normalized)
    normalized = NATIONAL_ID.sub("<NATIONAL_ID>", normalized)
    normalized = EMAIL.sub("<EMAIL>", normalized)
    normalized = ARABIC_NAME.sub("<NAME>", normalized)
    normalized = ADDRESS.sub("<ADDRESS>", normalized)
    return normalized


def _scrub_nested(value: Any, salt: str) -> Any:
    if isinstance(value, str):
        return scrub_text_regex(value)
    if isinstance(value, dict):
        return scrub_record_regex(value, None, salt)
    if isinstance(value, list):
        return [_scrub_nested(item, salt) for item in value]
    if isinstance(value, tuple):
        return tuple(_scrub_nested(item, salt) for item in value)
    return value


def scrub_record_regex(
    record: dict[str, Any],
    fields: list[str] | None,
    salt: str,
) -> dict[str, Any]:
    """Scrub strings recursively, including values nested in arrays."""
    output = dict(record)
    keys = fields if fields is not None else list(output.keys())
    for key in keys:
        if key not in output:
            continue
        value = output[key]
        if key in ("customer_id", "client_id", "user_id") and value is not None:
            output[key] = f"cust_{_hash_id(str(value), salt)}"
        else:
            output[key] = _scrub_nested(value, salt)
    return output
