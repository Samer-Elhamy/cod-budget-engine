"""D0 rule-based diagnosis (zero LLM tokens)."""

from __future__ import annotations

from typing import Any

from agents.tools.or_tools import metrics_summary
from agents.trigger import evaluate_profit_change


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
        r = fn(summary)
        if r:
            cid, prob, ev = r
            hits.append({"cause_id": cid, "prob": round(prob, 3), "evidence_ar": ev})
    hits.sort(key=lambda x: -x["prob"])
    if not hits:
        if profit_status == "insufficient_evidence":
            ev = "أدلة غير كافية لمقارنة الربح الأسبوعي (قيمة مفقودة أو غير صالحة)؛ راجع البيانات."
        else:
            ev = "لا إشارة قوية في القواعد؛ راجع البيانات"
        hits = [{"cause_id": "unknown", "prob": 0.4, "evidence_ar": ev}]
    rec = "راجع مؤشرات الأسبوع وطبّق خطة المحرك بعد التحقق من القيود."
    if hits[0]["cause_id"] == "reject_rate_up":
        rec = "خفّض الصرف على المجموعات ذات الرفض المرتفع وراجع الكريتيف والمقاسات."
    return {
        "causes_ranked": hits[:5],
        "recommendation_ar": rec,
        "numbers_from_code": summary,
    }