"""Deterministic fake LLM provider (zero API keys)."""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

_UNTRUSTED_FENCE_RE = re.compile(
    r"<untrusted_data\b[^>]*>\s*(.*?)\s*</untrusted_data>",
    re.DOTALL | re.IGNORECASE,
)

_DEFAULT_CREATIVE_ANGLES = [
    "عرض COD بدون مقدم",
    "مقاسات متوفرة",
    "معاينة قبل الاستلام",
]


def _is_finite_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _is_creative_request(messages: list[dict[str, Any]]) -> bool:
    for msg in messages:
        if msg.get("role") == "system":
            content = str(msg.get("content", ""))
            if "استراتيجي إبداعي" in content or "angles[]" in content:
                return True
    return False


def _extract_creative_context(messages: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any] | None, list[dict[str, Any]] | None]:
    """Read approved_discounts, constraints, and catalog_products from tool context if present."""
    approved_discounts: list[dict[str, Any]] = []
    constraints: dict[str, Any] | None = None
    products: list[dict[str, Any]] | None = None
    for msg in reversed(messages):
        raw = msg.get("content")
        if not isinstance(raw, str):
            continue
        candidate = raw
        fenced = _UNTRUSTED_FENCE_RE.search(raw)
        if fenced:
            candidate = fenced.group(1)
        try:
            payload = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue
        tools = payload.get("tools")
        if not isinstance(tools, list):
            continue
        for item in tools:
            if not isinstance(item, dict):
                continue
            if isinstance(item.get("approved_discounts"), list):
                approved_discounts = item["approved_discounts"]
            if isinstance(item.get("constraints"), dict):
                constraints = item["constraints"]
            if isinstance(item.get("catalog_products"), list):
                products = item["catalog_products"]
        break
    return approved_discounts, constraints, products


def _build_fake_creative_offers(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    approved_discounts, constraints, products = _extract_creative_context(messages)
    if not approved_discounts:
        return []

    max_discount: float | None = None
    no_discount_products: set[str] = set()
    if constraints is not None:
        raw_max = constraints.get("max_discount")
        if raw_max is not None:
            if not _is_finite_num(raw_max) or float(raw_max) < 0.0 or float(raw_max) > 1.0:
                return []
            max_discount = float(raw_max)
        raw_no_disc = constraints.get("no_discount_products")
        if raw_no_disc is not None:
            if not isinstance(raw_no_disc, list) or not all(isinstance(x, str) and x.strip() for x in raw_no_disc):
                return []
            no_discount_products = {x.strip() for x in raw_no_disc}

    products_by_id: dict[str, dict[str, Any]] | None = None
    if products is not None:
        products_by_id = {
            p["id"].strip(): p
            for p in products
            if isinstance(p, dict) and isinstance(p.get("id"), str) and p["id"].strip()
        }

    offers: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in approved_discounts:
        if not isinstance(entry, dict):
            continue
        raw_pid = entry.get("product_id")
        raw_disc = entry.get("discount")
        if not isinstance(raw_pid, str) or not raw_pid.strip():
            continue
        pid = raw_pid.strip()
        if pid in seen or not _is_finite_num(raw_disc):
            continue
        disc = float(raw_disc)
        if disc <= 1e-9 or disc > 1.0:
            continue
        if pid in no_discount_products:
            continue
        if max_discount is not None and disc > max_discount + 1e-9:
            continue
        if products_by_id is not None:
            prod = products_by_id.get(pid)
            if prod is None:
                continue
            opts = prod.get("discount_options")
            if not isinstance(opts, list) or not any(
                _is_finite_num(o) and abs(float(o) - disc) <= 1e-9 for o in opts
            ):
                continue
        seen.add(pid)
        offers.append({"product_id": pid, "discount": disc})
    return offers


def fake_completion(
    messages: list[dict[str, Any]],
    model: str = "fake/text-gen",
    validate_json: bool = False,
) -> dict[str, Any]:
    """Return deterministic assistant text from prompt hash."""
    blob = json.dumps(messages, sort_keys=True, ensure_ascii=False)
    h = hashlib.sha256(blob.encode()).hexdigest()
    seed = int(h[:8], 16)

    # Structured JSON responses for constraint / diagnosis / creative flows
    blob_lower = json.dumps(messages, ensure_ascii=False).lower()
    last = messages[-1].get("content", "") if messages else ""
    if _is_creative_request(messages):
        text = json.dumps(
            {
                "angles": list(_DEFAULT_CREATIVE_ANGLES),
                "offers": _build_fake_creative_offers(messages),
            },
            ensure_ascii=False,
        )
    elif "constraints" in blob_lower or "قيود" in blob_lower or "max_change_pct" in blob_lower:
        text = json.dumps(
            {
                "max_change_pct": 0.25,
                "min_budget_per_adset": 50,
                "excluded_ad_sets": [],
                "pinned": {},
                "no_discount_products": [],
            },
            ensure_ascii=False,
        )
    elif isinstance(last, str) and ("cause" in last.lower() or "تشخيص" in last):
        text = json.dumps(
            {
                "causes_ranked": [
                    {"cause_id": "reject_rate_up", "prob": 0.55, "evidence_ar": "ارتفاع معدل الرفض"},
                    {"cause_id": "stock_out", "prob": 0.25, "evidence_ar": "نفاد مقاسات"},
                ],
                "recommendation_ar": "راجع توزيع الميزانية بعد بيانات الأسبوع المسجلة في المحرك.",
            },
            ensure_ascii=False,
        )
    elif isinstance(last, str) and ("creative" in last.lower() or "زاوية" in last):
        text = json.dumps(
            {
                "angles": list(_DEFAULT_CREATIVE_ANGLES),
                "offers": _build_fake_creative_offers(messages),
            },
            ensure_ascii=False,
        )
    else:
        text = (
            f"[fake:{model}] تحليل مختصر بناءً على البيانات المتاحة فقط. "
            f"seed={seed % 10000}. لا تُستخدم أرقام ميزانية من النموذج."
        )

    tokens_in = max(1, len(blob) // 4)
    tokens_out = max(1, len(text) // 4)
    return {
        "content": text,
        "model": model,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "tokens_cached": 0,
        "cached": False,
    }
