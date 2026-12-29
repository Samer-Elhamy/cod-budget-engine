"""D0 rule-based diagnosis (zero LLM tokens).

D0 detects observable metric symptoms. It does not claim to identify the
underlying simulator/root cause.
"""

from __future__ import annotations

from typing import Any

from agents.tools.or_tools import metrics_summary
from agents.trigger import evaluate_profit_change

D0_LABEL_LEVEL = "symptom"

CAUSE_EVIDENCE_EN = {
    "reject_rate_up": "The delivery refusal rate is elevated compared with the baseline.",
    "profit_drop": "Weekly profit has declined compared with the previous week.",
    "low_roas": "Return on ad spend is below the target threshold.",
    "cash_pressure": "The available cash position indicates cash-flow pressure.",
    "unknown": "The available metrics do not show a strong signal. Review the source data.",
}


def _rule_reject(summary: dict[str, Any]) -> tuple[str, float, str] | None:
    rr = summary.get("reject_rate")
    if rr is not None and 0.0 <= float(rr) <= 1.0 and float(rr) > 0.35:
        return ("reject_rate_up", min(0.95, 0.5 + float(rr)), "معدل رفض مرتفع مقارنة بالمتوسط")
    return None


def _rule_profit_drop(summary: dict[str, Any]) -> tuple[str, float, str] | None:
    status = evaluate_profit_change(summary)
    if status != "drop":
        return None
    pw = float(summary["profit_week"])
    pp = float(summary["profit_prev"])
    if pp > 0:
        drop = (pp - pw) / pp
        prob = min(0.9, 0.4 + drop)
        if pw < 0:
            ev = f"مؤشر هبوط ربح وتحوّل إلى خسارة أسبوعية (من {pp:.2f} إلى {pw:.2f})"
        else:
            ev = f"مؤشر انخفاض ربح أسبوعي بنسبة {drop:.0%} (من {pp:.2f} إلى {pw:.2f})"
    elif pp == 0:
        prob = 0.8
        ev = f"مؤشر تحوّل من التعادل إلى خسارة أسبوعية (من {pp:.2f} إلى {pw:.2f})"
    else:
        rel = (pp - pw) / abs(pp)
        prob = min(0.9, 0.4 + rel)
        ev = f"مؤشر تفاقم الخسارة الأسبوعية (من {pp:.2f} إلى {pw:.2f})"
    return ("profit_drop", prob, ev)


def _rule_spend(summary: dict[str, Any]) -> tuple[str, float, str] | None:
    roas = summary.get("roas")
    if roas is not None and float(roas) < 1.2:
        return ("low_roas", 0.6, "عائد إعلاني ضعيف (ROAS)")
    return None


def _rule_cash(summary: dict[str, Any]) -> tuple[str, float, str] | None:
    cash = summary.get("cash_collected")
    if cash is not None and float(cash) < 0:
        return ("cash_pressure", 0.55, "ضغط كاش سلبي")
    return None


def diagnose(question: str, state: dict[str, Any]) -> dict[str, Any]:
    summary = metrics_summary(state)
    profit_status = evaluate_profit_change(summary)
    hits: list[dict[str, Any]] = []
    for fn in (_rule_reject, _rule_profit_drop, _rule_spend, _rule_cash):
        result = fn(summary)
        if result:
            symptom_id, probability, evidence_ar = result
            hits.append(
                {
                    "cause_id": symptom_id,
                    "label_level": D0_LABEL_LEVEL,
                    "prob": round(probability, 3),
                    "evidence_ar": evidence_ar,
                    "evidence_en": CAUSE_EVIDENCE_EN.get(symptom_id, CAUSE_EVIDENCE_EN["unknown"]),
                }
            )
    hits.sort(key=lambda item: (-item["prob"], item["cause_id"]))
    if not hits:
        if profit_status == "insufficient_evidence":
            ev_ar = "أدلة غير كافية لمقارنة الربح الأسبوعي (قيمة مفقودة أو غير صالحة)؛ راجع البيانات."
            ev_en = "Insufficient evidence to compare weekly profit (missing or invalid value). Review the source data."
        else:
            ev_ar = "لا إشارة قوية في القواعد؛ راجع البيانات"
            ev_en = CAUSE_EVIDENCE_EN["unknown"]
        hits = [
            {
                "cause_id": "unknown",
                "label_level": D0_LABEL_LEVEL,
                "prob": 0.4,
                "evidence_ar": ev_ar,
                "evidence_en": ev_en,
            }
        ]
    rec = "راجع مؤشرات الأسبوع وطبّق خطة المحرك بعد التحقق من القيود."
    rec_en = "Review the weekly metrics and apply the engine plan only after validating all constraints."
    if hits[0]["cause_id"] == "reject_rate_up":
        rec = "خفّض الصرف على المجموعات ذات الرفض المرتفع وراجع الكريتيف والمقاسات."
        rec_en = "Reduce spend on ad sets with high refusal rates, then review the creative and available sizes."
    return {
        "causes_ranked": hits[:5],
        "diagnosis_level": D0_LABEL_LEVEL,
        "recommendation_ar": rec,
        "recommendation_en": rec_en,
        "numbers_from_code": summary,
    }
