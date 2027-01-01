"""Arabic allocation reasons (template-only, no LLM)."""

from __future__ import annotations

REASON_TEMPLATES: dict[str, str] = {
    "equal_split": "توزيع متساوٍ على مجموعات الإعلانات النشطة.",
    "keep_last_week": "الإبقاء على صرف الأسبوع الماضي دون تغيير جوهري.",
    "scale_winner": "زيادة الصرف {pct:.0f}% على مجموعة أداء قوي (ROAS≈{roas:.2f}).",
    "cut_loser": "تخفيض الصرف {pct:.0f}% بسبب ROAS منخفض ({roas:.2f}).",
    "milp_optimal": "حل MILP يعظّم الربح المتوقع مع احترام قيود الكاش والمخزون.",
    "milp_capped": "الميزانية محدودة بتغيير أقصى {cap:.0f}% لتجنب learning phase.",
    "cash_floor": "تخفيض الصرف للاحتفاظ بحد أدنى للكاش ({floor:.0f} جنيه).",
    "inventory_guard": "تقليل الطلب المتوقع بسبب مخزون مقاسات محدود.",
    "aggregate_fallback": "إسناد منخفض — نموذج تجميعي على مستوى الحساب.",
    "rotation": "تدوير منتجات داخل المجموعة لأن G_max صغير.",
    "pinned": "ميزانية مثبتة حسب طلب العميل.",
    "excluded": "مجموعة مستبعدة من التوزيع.",
    "stale_discount": "خصم {disc:.0f}% لتصريف مخزون راكد (قيمة {stale:.0f}).",
    "profit_discount": "خصم {disc:.0f}% لأنه يرفع الربح المتوقع بعد الرفض والمخزون.",
    "milp_budget_bound": "الميزانية عند الحد الأدنى أو الأقصى المحدد للمجموعة.",
    "no_discount": "بدون خصم — الطلب كافٍ دون خصم.",
    "oracle": "مرجع أوراكل (معاملات حقيقية) — للتقييم فقط.",
}


def reason_ar(code: str, **kwargs: float | str) -> str:
    tpl = REASON_TEMPLATES.get(code, REASON_TEMPLATES["equal_split"])
    return tpl.format(**kwargs) if kwargs else tpl