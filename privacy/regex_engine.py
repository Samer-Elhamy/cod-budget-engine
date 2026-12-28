"""Regex-based PII scrubbing (always available; Presidio optional)."""

from __future__ import annotations

import hashlib
import re
from typing import Any

EGYPT_MOBILE = re.compile(r"(?:\+20|0020|0)?1[0125][0-9\u0660-\u0669]{8}", re.UNICODE)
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
_ID_KEYS = {"customer_id", "client_id", "user_id"}
_PHONE_KEYS = {"phone", "mobile", "telephone", "phone_number", "mobile_number"}
_EMAIL_KEYS = {"email", "email_address"}
_IDENTITY_KEYS = {"national_id", "national_number", "identity_number"}
_ADDRESS_KEYS = {"address", "street_address", "shipping_address", "billing_address"}
_NAME_KEYS = {"first_name", "last_name", "full_name", "customer_name", "recipient_name"}
_PRIVATE_CONTAINERS = {"customer", "billing", "shipping", "contact", "recipient", "profile"}


def _normalize_digits(text: str) -> str:
    return text.translate(_ARABIC_INDIC)


def _hash_id(value: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{value}".encode()).hexdigest()[:16]


def scrub_text_regex(text: str) -> str:
    if not text:
        return text
    value = _normalize_digits(text)
    value = EGYPT_MOBILE.sub("<PHONE>", value)
    value = NATIONAL_ID.sub("<NATIONAL_ID>", value)
    value = EMAIL.sub("<EMAIL>", value)
    value = ARABIC_NAME.sub("<NAME>", value)
    value = ADDRESS.sub("<ADDRESS>", value)
    return value


def _scrub_value(
    value: Any,
    salt: str,
    key: str | None = None,
    private_context: bool = False,
) -> Any:
    if value is None:
        return None

    normalized_key = (key or "").strip().casefold()
    is_private_context = private_context or normalized_key in _PRIVATE_CONTAINERS

    if normalized_key in _ID_KEYS or (is_private_context and normalized_key == "id"):
        return f"cust_{_hash_id(str(value), salt)}"
    if normalized_key in _PHONE_KEYS:
        return "<PHONE>"
    if normalized_key in _EMAIL_KEYS:
        return "<EMAIL>"
    if normalized_key in _IDENTITY_KEYS:
        return "<NATIONAL_ID>"
    if normalized_key in _ADDRESS_KEYS:
        return "<ADDRESS>"
    if normalized_key in _NAME_KEYS or (is_private_context and normalized_key == "name"):
        return "<NAME>"

    if isinstance(value, str):
        return scrub_text_regex(value)
    if isinstance(value, dict):
        return {
            str(child_key): _scrub_value(child, salt, str(child_key), is_private_context)
            for child_key, child in value.items()
        }
    if isinstance(value, list):
        return [_scrub_value(item, salt, private_context=private_context) for item in value]
    if isinstance(value, tuple):
        return tuple(_scrub_value(item, salt, private_context=private_context) for item in value)
    return value


def scrub_record_regex(
    record: dict[str, Any],
    fields: list[str] | None,
    salt: str,
) -> dict[str, Any]:
    keys = list(record) if fields is None else [key for key in fields if key in record]
    output = dict(record)
    for key in keys:
        output[key] = _scrub_value(record[key], salt, key)
    return output
