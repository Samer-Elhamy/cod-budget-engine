"""Deterministic fake LLM provider (zero API keys)."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def fake_completion(
    messages: list[dict[str, Any]],
    model: str = "fake/text-gen",
    validate_json: bool = False,
) -> dict[str, Any]:
    """Return deterministic assistant text from prompt hash."""
    blob = json.dumps(messages, sort_keys=True, ensure_ascii=False)
    h = hashlib.sha256(blob.encode()).hexdigest()
    seed = int(h[:8], 16)

    # Structured JSON responses for constraint / diagnosis flows
    blob_lower = json.dumps(messages, ensure_ascii=False).lower()
    last = messages[-1].get("content", "") if messages else ""
    if "constraints" in blob_lower or "قيود" in blob_lower or "max_change_pct" in blob_lower:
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
    elif (
        "cause" in blob_lower
        or "تشخيص" in blob_lower
        or "diagnostician" in blob_lower
        or "causes_ranked" in blob_lower
    ):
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
                "angles": ["عرض COD بدون مقدم", "مقاسات متوفرة"],
                "offers": ["خصم 10% للطلب الأول"],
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