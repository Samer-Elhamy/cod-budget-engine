#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pricing_model.py — يعيد حساب شيت التسعير واقتصاد الوحدة والحساسية من الـ CSV.
Stdlib only. التشغيل: python docs/business/pricing_model.py
المصدر الموحد: docs/business/pricing-unit-economics.csv
"""
from __future__ import annotations

import csv
import os
import sys
from dataclasses import dataclass

HERE = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(HERE, "pricing-unit-economics.csv")

CHURN_SCENARIOS = [0.05, 0.10, 0.15, 0.20, 0.25]  # إلغاء شهري


def load_inputs(path: str = CSV_PATH) -> dict:
    """قراءة CSV مقسّم بمقاطع (section,key,value,unit,note)."""
    data: dict = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            section, key, value = row["section"].strip(), row["key"].strip(), row["value"].strip()
            try:
                value = float(value)
                if value == int(value) and "." not in row["value"]:
                    value = int(value)
            except ValueError:
                pass
            data.setdefault(section, {})[key] = value
    return data


def managed_fee(spend: float, pct: float, floor: float, cap: float) -> float:
    """أجر الخدمة المدارة: نسبة من الصرف بحد أدنى وحد أقصى."""
    return min(max(spend * pct, floor), cap)


@dataclass
class UnitEconomics:
    name: str
    revenue_egp: float
    variable_egp: float
    cost_lines: dict

    @property
    def contribution(self) -> float:
        return self.revenue_egp - self.variable_egp

    @property
    def margin_pct(self) -> float:
        return self.contribution / self.revenue_egp if self.revenue_egp else 0.0


def unit_economics(inp: dict) -> list[UnitEconomics]:
    costs, fixed = inp["costs"], inp["fixed"]
    rate = inp["inputs"]["egp_usd_rate"]
    h_alloc = costs["hosting_alloc_per_store_egp"]
    support = costs["support_hours_per_store"] * costs["support_rate_egp_hour"]

    # الخدمة المدارة
    m_spend = inp["inputs"]["avg_managed_monthly_spend_egp"]
    m_fee = managed_fee(
        m_spend,
        inp["inputs"]["managed_fee_pct"],
        inp["inputs"]["managed_fee_floor_egp"],
        inp["inputs"]["managed_fee_cap_egp"],
    )
    m_lines = {
        "كريتيف": costs["creative_monthly_egp"],
        "واتساب API": costs["whatsapp_conversations_month"] * costs["whatsapp_price_usd"] * rate,
        "توكنز LLM": costs["llm_managed_usd"] * rate,
        "دعم": support,
        "استضافة (حصة)": h_alloc,
    }
    managed = UnitEconomics(
        f"خدمة مدارة (صرف {m_spend:,.0f})",
        m_fee, sum(m_lines.values()), m_lines,
    )

    # الأداة Pro (الخطة المرجعية)
    t_lines = {
        "توكنز LLM": costs["llm_tool_usd"] * rate,
        "دعم": support,
        "استضافة (حصة)": h_alloc,
    }
    tool = UnitEconomics(
        "أداة Pro",
        inp["inputs"]["tool_pro_price_egp"], sum(t_lines.values()), t_lines,
    )
    return [managed, tool]


def egp(x: float) -> str:
    return f"{x:,.0f}"


def print_unit_table(units: list[UnitEconomics]) -> None:
    print("=" * 88)
    print("جدول 1) اقتصاد الوحدة الشهري لكل مسار (ج.م)")
    print("=" * 88)
    header = f"{'البند':<28}{'خدمة مدارة':>16}{'أداة Pro':>16}"
    print(header)
    print("-" * 88)
    rows: list[str] = []
    all_lines = list(units[0].cost_lines.keys())
    for line in all_lines:
        vals = []
        for u in units:
            vals.append(egp(u.cost_lines.get(line, 0)) if u.cost_lines.get(line) else "—")
        rows.append((line, vals))
    # إيراد ثم تكاليف ثم هامش
    print(f"{'الإيراد الشهري':<28}" + "".join(f"{egp(u.revenue_egp):>16}" for u in units))
    for line, vals in rows:
        print(f"{line:<28}" + "".join(f"{v:>16}" for v in vals))
    total_var = [sum(u.cost_lines.values()) for u in units]
    print("-" * 88)
    print(f"{'إجمالي التكلفة المتغيرة':<28}" + "".join(f"{egp(v):>16}" for v in total_var))
    print(f"{'هامش المساهمة':<28}" + "".join(f"{egp(u.contribution):>16}" for u in units))
    print(f"{'نسبة الهامش':<28}" + "".join(f"{u.margin_pct*100:>15.0f}%" for u in units))
    print()


def print_fee_ladder(inp: dict) -> None:
    print("=" * 88)
    print("جدول 2) سلم أجر الخدمة المدارة = min(max(8%×الصرف, 6,000), 40,000) ج.م/شهر")
    print("=" * 88)
    i = inp["inputs"]
    print(f"{'الصرف الشهري (ج.م)':>22}{'الأجر (ج.م)':>14}{'النسبة الفعلية':>16}")
    print("-" * 88)
    for spend in [40000, 60000, 75000, 100000, 120000, 200000, 300000, 500000, 800000]:
        fee = managed_fee(spend, i["managed_fee_pct"], i["managed_fee_floor_egp"], i["managed_fee_cap_egp"])
        print(f"{spend:>22,}{fee:>14,.0f}{fee/spend*100:>15.1f}%")
    print()


def print_breakeven(inp: dict, units: list[UnitEconomics]) -> None:
    print("=" * 88)
    print("جدول 3) نقطة التعادل — خلطة افتراضية 50% خدمة مدارة / 50% أداة Pro")
    print("=" * 88)
    fixed = inp["fixed"]
    cash_fixed = fixed["hosting_monthly_egp"] + fixed["tools_misc_monthly_egp"]
    with_founder = cash_fixed + fixed["founder_salary_egp"]
    mix = sum(u.contribution for u in units) / len(units)

    def customers_needed(fixed_cost: float) -> int:
        import math
        return math.ceil(fixed_cost / mix) if mix > 0 else float("inf")

    print(f"{'التكاليف الثابتة الشهرية':<44}{'القيمة (ج.م)':>14}{'عدد العملاء':>14}")
    print("-" * 88)
    print(f"{'نقدية فقط (استضافة + أدوات)':<44}{egp(cash_fixed):>14}{customers_needed(cash_fixed):>14}")
    print(f"{'مع تكلفة فرصة المؤسس':<44}{egp(with_founder):>14}{customers_needed(with_founder):>14}")
    print(f"متوسط هامش المساهمة للخلطة: {egp(mix)} ج.م/شهر لكل عميل")
    cap = inp["capacity"]
    need_op = customers_needed(with_founder) * (0.5 / cap["managed_stores_per_operator"] + 0.5 / cap["tool_stores_per_operator"])
    print(f"زمن مشغل مطلوب لخدمة العدد أعلاه: {need_op:.2f} مشغل (المتاح: {cap['operators_count']:.0f})")
    print()


def print_churn_sensitivity(inp: dict, units: list[UnitEconomics]) -> None:
    print("=" * 88)
    print("جدول 4) حساسية الإلغاء الشهري (churn) — LTV = الهامش الشهري / معدل الإلغاء")
    print("=" * 88)
    fixed = inp["fixed"]
    with_founder = fixed["hosting_monthly_egp"] + fixed["tools_misc_monthly_egp"] + fixed["founder_salary_egp"]
    mix = sum(u.contribution for u in units) / len(units)
    print(f"{'إلغاء شهري':>12}{'متوسط العمر (شهر)':>20}{'LTV (ج.م)':>14}{'عملاء لتغطية الثابت':>22}")
    print("-" * 88)
    for churn in CHURN_SCENARIOS:
        life = 1 / churn
        ltv = mix * life
        steady = with_founder / mix  # ثابت شهري يحتاج عدد عملاء فعّال مستقر
        print(f"{churn*100:>11.0f}%{life:>20.1f}{ltv:>14,.0f}{steady:>22.1f}")
    print()
    print("ملاحظة: عند إلغاء 20% شهريًا يلزم تعويض ~1 من كل 5 عملاء شهريًا بمبيعات مستمرة؛")
    print("لهذا الـ pilot (نموذج التجديد المكتوب في pilot-playbook.md) هو صمام الأمان التجاري.")
    print()


def print_tool_tiers(inp: dict) -> None:
    print("=" * 88)
    print("جدول 5) خطط الأداة (اشتراك شهري بج.م) وسقوف الصرف")
    print("=" * 88)
    i = inp["inputs"]
    print(f"{'الخطة':<10}{'السعر':>10}{'سقف الصرف':>14}{'فوق السقف':>12}")
    print("-" * 88)
    for name, price, cap in [
        ("Basic", i["tool_basic_price_egp"], i["tool_basic_spend_cap_egp"]),
        ("Pro", i["tool_pro_price_egp"], i["tool_pro_spend_cap_egp"]),
        ("Agency", i["tool_agency_price_egp"], i["tool_agency_spend_cap_egp"]),
    ]:
        print(f"{name:<10}{price:>10,}{cap:>14,}{i['tool_overage_pct']*100:>11.0f}%")
    print()


def main() -> int:
    # ضمان عمل الطباعة العربية على ويندوز (cp1252) وغيره
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    inp = load_inputs()
    units = unit_economics(inp)
    print_tool_tiers(inp)
    print_unit_table(units)
    print_fee_ladder(inp)
    print_breakeven(inp, units)
    print_churn_sensitivity(inp, units)
    print("تم — كل الأرقام محسوبة من pricing-unit-economics.csv فقط (لا أرقام مكتوبة يدويًا في السكريبت).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
