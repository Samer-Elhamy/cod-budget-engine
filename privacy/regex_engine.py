"""Regex-based PII scrubbing (always available; Presidio optional)."""

from __future__ import annotations

import hashlib
import os
import re
from typing import Any

EGYPT_MOBILE = re.compile(
    r"(?:\+20|0020|0)?1[0125][0-9\u0660-\u0669]{8}",
    re.UNICODE,
)
NATIONAL_ID = re.compile(r"\b[0-9\u0660-\u0669]{14}\b")
EMAIL = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
ARABIC_NAME = re.compile(
    r"\b(?:محمد|أحمد|احمد|مصطفى|علي|حسن|مريم|فاطمة|سارة|نور|خالد|عمر|يوسف|إبراهيم|ابراهيم)"
    r"(?:\s+(?:محمد|أحمد|احمد|علي|حسن|السيد|عبد|عبدال|إبراهيم|ابراهيم)){0,3}\b",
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
    t = _normalize_digits(text)
    t = EGYPT_MOBILE.sub("<PHONE>", t)
    t = NATIONAL_ID.sub("<NATIONAL_ID>", t)
    t = EMAIL.sub("<EMAIL>", t)
    t = ARABIC_NAME.sub("<NAME>", t)
    t = ADDRESS.sub("<ADDRESS>", t)
    return t


def scrub_record_regex(record: dict[str, Any], fields: list[str] | None, salt: str) -> dict[str, Any]:
    out = dict(record)
    keys = fields if fields is not None else list(out.keys())
    for key in keys:
        if key not in out:
            continue
        val = out[key]
        if key in ("customer_id", "client_id", "user_id") and val is not None:
            out[key] = f"cust_{_hash_id(str(val), salt)}"
        elif isinstance(val, str):
            out[key] = scrub_text_regex(val)
        elif isinstance(val, dict):
            out[key] = scrub_record_regex(val, None, salt)
    return out