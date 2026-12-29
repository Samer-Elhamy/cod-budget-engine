"""Range and store-ID checks for translated planning constraints (standalone; not wired yet)."""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

_SCHEMA_PATH = Path(__file__).resolve().parent.parent / "contracts" / "constraints.schema.json"


@lru_cache(maxsize=1)
def load_constraint_schema() -> dict[str, Any]:
    """Load allowed ranges and properties directly from ``contracts/constraints.schema.json``."""
    with _SCHEMA_PATH.open(encoding="utf-8") as f:
        return json.load(f)


def _is_finite_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _violation(code: str, message_ar: str, **extra: Any) -> dict[str, Any]:
    item: dict[str, Any] = {"code": code, "message_ar": message_ar}
    item.update(extra)
    return item


def _extract_ids(state: dict[str, Any] | None, key: str) -> tuple[bool, set[str]]:
    if not isinstance(state, dict):
        return False, set()
    rows = state.get(key)
    if not isinstance(rows, list):
        return False, set()
    ids = {
        row["id"].strip()
        for row in rows
        if isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"].strip()
    }
    return bool(ids), ids


def _check_number_field(
    field: str,
    val: Any,
    spec: dict[str, Any],
    violations: list[dict[str, Any]],
) -> float | None:
    if not _is_finite_num(val):
        violations.append(
            _violation(
                "INVALID_TYPE",
                f"الحقل {field} يجب أن يكون رقمًا منتهيًا صالحًا.",
                field=field,
                value=val,
            )
        )
        return None
    fval = float(val)
    if "enum" in spec:
        allowed = [float(x) for x in spec["enum"]]
        if not any(abs(fval - opt) <= 1e-9 for opt in allowed):
            allowed_str = ", ".join(f"{opt:g}" for opt in allowed)
            violations.append(
                _violation(
                    "OUT_OF_RANGE",
                    f"القيمة {fval:g} للحقل {field} خارج القيم المسموحة: [{allowed_str}].",
                    field=field,
                    value=val,
                    allowed=allowed,
                )
            )
            return None
        return fval

    lo = spec.get("minimum")
    hi = spec.get("maximum")
    if lo is not None and fval < float(lo) - 1e-9:
        bounds = f"[{lo:g}, {hi:g}]" if hi is not None else f">= {lo:g}"
        violations.append(
            _violation(
                "OUT_OF_RANGE",
                f"القيمة {fval:g} للحقل {field} خارج النطاق المسموح ({bounds}).",
                field=field,
                value=val,
                allowed={"minimum": lo, **({"maximum": hi} if hi is not None else {})},
            )
        )
        return None
    if hi is not None and fval > float(hi) + 1e-9:
        bounds = f"[{lo:g}, {hi:g}]" if lo is not None else f"<= {hi:g}"
        violations.append(
            _violation(
                "OUT_OF_RANGE",
                f"القيمة {fval:g} للحقل {field} خارج النطاق المسموح ({bounds}).",
                field=field,
                value=val,
                allowed={**({"minimum": lo} if lo is not None else {}), "maximum": hi},
            )
        )
        return None
    return fval


def _check_id_list_field(
    field: str,
    val: Any,
    *,
    store_available: bool,
    known_ids: set[str],
    missing_code: str,
    missing_msg_ar: str,
    unknown_code: str,
    id_key: str,
    violations: list[dict[str, Any]],
) -> set[str]:
    if not isinstance(val, list):
        violations.append(
            _violation(
                "INVALID_TYPE",
                f"الحقل {field} يجب أن يكون قائمة من المعرّفات النصية.",
                field=field,
                value=val,
            )
        )
        return set()

    seen: set[str] = set()
    for item in val:
        if not isinstance(item, str) or not item.strip():
            violations.append(
                _violation(
                    "INVALID_TYPE",
                    f"جميع عناصر {field} يجب أن تكون نصوصًا غير فارغة.",
                    field=field,
                    value=item,
                )
            )
            continue
        cid = item.strip()
        if cid in seen:
            violations.append(
                _violation(
                    "DUPLICATE_ID",
                    f"المعرّف {cid} مكرر داخل {field}.",
                    field=field,
                    **{id_key: cid},
                )
            )
            continue
        seen.add(cid)
        if not store_available:
            violations.append(
                _violation(
                    missing_code,
                    missing_msg_ar,
                    field=field,
                    **{id_key: cid},
                )
            )
        elif cid not in known_ids:
            violations.append(
                _violation(
                    unknown_code,
                    f"المعرّف {cid} في {field} غير موجود في بيانات المتجر.",
                    field=field,
                    **{id_key: cid},
                )
            )
    return seen


def validate_constraints(
    constraints: Any,
    state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate translated planning constraints against schema ranges and store IDs.

    Returns ``{passed, violations}`` following ``core/validator.py`` conventions.
    """
    violations: list[dict[str, Any]] = []
    if not isinstance(constraints, dict):
        return {
            "passed": False,
            "violations": [
                _violation(
                    "INVALID_CONSTRAINTS_INPUT",
                    "القيود المترجمة يجب أن تكون كائن JSON.",
                    value=constraints,
                )
            ],
        }

    schema = load_constraint_schema()
    props: dict[str, dict[str, Any]] = schema.get("properties", {})

    for key in constraints:
        if key not in props:
            allowed_keys = sorted(props.keys())
            violations.append(
                _violation(
                    "UNKNOWN_CONSTRAINT_FIELD",
                    f"حقل قيد غير معروف: {key}. الحقول المسموحة: {', '.join(allowed_keys)}.",
                    field=key,
                    allowed=allowed_keys,
                )
            )

    adsets_available, known_adsets = _extract_ids(state, "ad_sets")
    products_available, known_products = _extract_ids(state, "products")

    numeric_vals: dict[str, float] = {}
    for field in ("max_change_pct", "min_budget_per_adset", "max_budget_per_adset", "cash_floor", "max_discount"):
        if field not in constraints:
            continue
        parsed = _check_number_field(field, constraints[field], props[field], violations)
        if parsed is not None:
            numeric_vals[field] = parsed

    min_b = numeric_vals.get("min_budget_per_adset")
    max_b = numeric_vals.get("max_budget_per_adset")
    if min_b is not None and max_b is not None and min_b > max_b + 1e-9:
        violations.append(
            _violation(
                "MIN_EXCEEDS_MAX_BUDGET",
                f"الحد الأدنى للميزانية ({min_b:g}) أكبر من الحد الأقصى ({max_b:g}).",
                field="min_budget_per_adset",
                value=min_b,
                allowed={"maximum": max_b},
            )
        )

    excluded_ids: set[str] = set()
    if "excluded_ad_sets" in constraints:
        excluded_ids = _check_id_list_field(
            "excluded_ad_sets",
            constraints["excluded_ad_sets"],
            store_available=adsets_available,
            known_ids=known_adsets,
            missing_code="STORE_ADSETS_MISSING",
            missing_msg_ar="قائمة مجموعات الإعلانات (ad_sets) غير متاحة في المتجر للتحقق من المعرّفات.",
            unknown_code="UNKNOWN_ADSET_ID",
            id_key="ad_set_id",
            violations=violations,
        )

    if "no_discount_products" in constraints:
        _check_id_list_field(
            "no_discount_products",
            constraints["no_discount_products"],
            store_available=products_available,
            known_ids=known_products,
            missing_code="STORE_PRODUCTS_MISSING",
            missing_msg_ar="قائمة المنتجات (products) غير متاحة في المتجر للتحقق من المعرّفات.",
            unknown_code="UNKNOWN_PRODUCT_ID",
            id_key="product_id",
            violations=violations,
        )

    if "pinned" in constraints:
        pinned = constraints["pinned"]
        if not isinstance(pinned, dict):
            violations.append(
                _violation(
                    "INVALID_TYPE",
                    "الحقل pinned يجب أن يكون كائنًا يربط ad_set_id بالميزانية المثبتة.",
                    field="pinned",
                    value=pinned,
                )
            )
        else:
            pin_value_spec = props["pinned"]["additionalProperties"]
            for raw_gid, raw_budget in pinned.items():
                if not isinstance(raw_gid, str) or not raw_gid.strip():
                    violations.append(
                        _violation(
                            "INVALID_TYPE",
                            "مفتاح ad_set_id داخل pinned يجب أن يكون نصًا غير فارغ.",
                            field="pinned",
                            value=raw_gid,
                        )
                    )
                    continue
                gid = raw_gid.strip()
                if not adsets_available:
                    violations.append(
                        _violation(
                            "STORE_ADSETS_MISSING",
                            "قائمة مجموعات الإعلانات (ad_sets) غير متاحة في المتجر للتحقق من المعرّفات المثبتة.",
                            field="pinned",
                            ad_set_id=gid,
                        )
                    )
                elif gid not in known_adsets:
                    violations.append(
                        _violation(
                            "UNKNOWN_ADSET_ID",
                            f"مجموعة الإعلانات المثبتة {gid} غير موجودة في بيانات المتجر.",
                            field="pinned",
                            ad_set_id=gid,
                        )
                    )
                p_val = _check_number_field(f"pinned.{gid}", raw_budget, pin_value_spec, violations)
                if p_val is None:
                    continue
                if gid in excluded_ids and p_val > 0:
                    violations.append(
                        _violation(
                            "PIN_EXCLUDED_CONFLICT",
                            f"تعارض: مجموعة الإعلانات {gid} مستبعدة وفي الوقت نفسه مثبتة بميزانية ({p_val:g}).",
                            field=f"pinned.{gid}",
                            ad_set_id=gid,
                            value=p_val,
                        )
                    )
                if min_b is not None and 0 < p_val < min_b - 1e-9:
                    violations.append(
                        _violation(
                            "PIN_BELOW_MIN_BUDGET",
                            f"الميزانية المثبتة ({p_val:g}) للمجموعة {gid} أقل من الحد الأدنى ({min_b:g}).",
                            field=f"pinned.{gid}",
                            ad_set_id=gid,
                            value=p_val,
                            allowed={"minimum": min_b},
                        )
                    )
                if max_b is not None and p_val > max_b + 1e-9:
                    violations.append(
                        _violation(
                            "PIN_ABOVE_MAX_BUDGET",
                            f"الميزانية المثبتة ({p_val:g}) للمجموعة {gid} تتجاوز الحد الأقصى ({max_b:g}).",
                            field=f"pinned.{gid}",
                            ad_set_id=gid,
                            value=p_val,
                            allowed={"maximum": max_b},
                        )
                    )

    return {"passed": len(violations) == 0, "violations": violations}


__all__ = ["load_constraint_schema", "validate_constraints"]
