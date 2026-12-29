"""Product-specific catalog, engine-discount, and constraint checks for creative outputs."""

from __future__ import annotations

import math
import re
from typing import Any

_DIGIT_TRANSLATION = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_PCT_RE = re.compile(r"(?<!\d)(\d+(?:\.\d+)?)\s*(?:%|٪|في\s+ال(?:مية|ميه|مائة|مايه)|ب?ال(?:مية|ميه|مائة|مايه))")
_DISCOUNT_KEYS = ("discount", "discount_rate", "discount_pct")


def _is_finite_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _normalize_text(text: str) -> str:
    return " ".join(text.translate(_DIGIT_TRANSLATION).strip().casefold().split())


def _violation(
    code: str,
    message_ar: str,
    *,
    index: int | None = None,
    offer: Any = None,
    **extra: Any,
) -> dict[str, Any]:
    item: dict[str, Any] = {"code": code, "message_ar": message_ar}
    if index is not None:
        item["index"] = index
    if offer is not None:
        item["offer"] = offer
    item.update(extra)
    return item


def _build_product_catalog(state: dict[str, Any] | None) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Return ``(by_id, by_name_norm)`` from existing ``state['products']``."""
    by_id: dict[str, dict[str, Any]] = {}
    by_name: dict[str, dict[str, Any]] = {}
    if not isinstance(state, dict):
        return by_id, by_name
    products = state.get("products")
    if not isinstance(products, list):
        return by_id, by_name
    for p in products:
        if not isinstance(p, dict):
            continue
        pid = p.get("id")
        if not isinstance(pid, str) or not pid.strip():
            continue
        pid_clean = pid.strip()
        by_id[pid_clean] = p
        name = p.get("name")
        if isinstance(name, str) and name.strip():
            by_name[_normalize_text(name)] = p
    return by_id, by_name


def _build_adset_catalog(state: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}
    if not isinstance(state, dict):
        return by_id
    ad_sets = state.get("ad_sets")
    if not isinstance(ad_sets, list):
        return by_id
    for g in ad_sets:
        if not isinstance(g, dict):
            continue
        gid = g.get("id")
        if isinstance(gid, str) and gid.strip():
            by_id[gid.strip()] = g
    return by_id


def _boundary_pattern(token: str) -> re.Pattern[str]:
    return re.compile(
        rf"(?<![A-Za-z0-9_\u0621-\u064a]){re.escape(token)}(?![A-Za-z0-9_\u0621-\u064a])",
        re.IGNORECASE,
    )


def _extract_constraints(
    constraints: dict[str, Any] | None,
) -> tuple[float | None, set[str], list[dict[str, Any]]]:
    """Parse ``max_discount`` and ``no_discount_products`` fail-closed."""
    if constraints is None:
        return None, set(), []
    if not isinstance(constraints, dict):
        return None, set(), [
            _violation(
                "INVALID_CONSTRAINTS_INPUT",
                "قيود العميل (constraints) يجب أن تكون كائن JSON صالحًا.",
                value=constraints,
            )
        ]

    violations: list[dict[str, Any]] = []
    max_discount: float | None = None
    if "max_discount" in constraints and constraints["max_discount"] is not None:
        raw_max = constraints["max_discount"]
        if not _is_finite_num(raw_max) or float(raw_max) < 0.0 or float(raw_max) > 1.0:
            violations.append(
                _violation(
                    "INVALID_CONSTRAINTS_INPUT",
                    "قيمة max_discount يجب أن تكون رقمًا منتهيًا بين 0 و1.",
                    field="max_discount",
                    value=raw_max,
                )
            )
        else:
            max_discount = float(raw_max)

    no_discount_products: set[str] = set()
    if "no_discount_products" in constraints and constraints["no_discount_products"] is not None:
        raw_no_disc = constraints["no_discount_products"]
        if not isinstance(raw_no_disc, list) or not all(
            isinstance(x, str) and x.strip() for x in raw_no_disc
        ):
            violations.append(
                _violation(
                    "INVALID_CONSTRAINTS_INPUT",
                    "قيمة no_discount_products يجب أن تكون قائمة معرّفات منتجات نصية غير فارغة.",
                    field="no_discount_products",
                    value=raw_no_disc,
                )
            )
        else:
            no_discount_products = {x.strip() for x in raw_no_disc}

    return max_discount, no_discount_products, violations


def _extract_approved_discounts(
    approved_discounts: list[dict[str, Any]] | None,
) -> tuple[dict[str, float], set[str], list[dict[str, Any]], bool]:
    """Return ``(selected_positive_by_pid, conflicted_pids, violations, provided)``."""
    if approved_discounts is None:
        return {}, set(), [], False
    if not isinstance(approved_discounts, list):
        return {}, set(), [
            _violation(
                "INVALID_APPROVED_DISCOUNTS",
                "قائمة الخصومات المعتمدة من المحرك (approved_discounts) يجب أن تكون مصفوفة.",
                value=approved_discounts,
            )
        ], True

    all_seen: dict[str, float] = {}
    selected: dict[str, float] = {}
    conflicted: set[str] = set()
    violations: list[dict[str, Any]] = []

    for idx, entry in enumerate(approved_discounts):
        if not isinstance(entry, dict):
            violations.append(
                _violation(
                    "INVALID_APPROVED_DISCOUNTS",
                    "كل عنصر في approved_discounts يجب أن يكون كائنًا يحتوي على product_id وdiscount.",
                    index=idx,
                    value=entry,
                )
            )
            continue
        raw_pid = entry.get("product_id")
        raw_disc = entry.get("discount")
        if not isinstance(raw_pid, str) or not raw_pid.strip():
            violations.append(
                _violation(
                    "INVALID_APPROVED_DISCOUNTS",
                    "عنصر الخصم المعتمد يفتقد product_id نصيًا غير فارغ.",
                    index=idx,
                    value=entry,
                )
            )
            continue
        pid = raw_pid.strip()
        if not _is_finite_num(raw_disc) or float(raw_disc) < 0.0 or float(raw_disc) > 1.0:
            violations.append(
                _violation(
                    "INVALID_APPROVED_DISCOUNTS",
                    f"قيمة الخصم المعتمدة للمنتج {pid} غير صالحة.",
                    index=idx,
                    product_id=pid,
                    value=raw_disc,
                )
            )
            conflicted.add(pid)
            selected.pop(pid, None)
            continue
        val = float(raw_disc)
        if pid in all_seen and abs(all_seen[pid] - val) > 1e-9:
            violations.append(
                _violation(
                    "CONFLICTING_APPROVED_DISCOUNTS",
                    f"توجد قيم خصم معتمدة متعارضة للمنتج {pid}.",
                    index=idx,
                    product_id=pid,
                    value=val,
                    expected=all_seen[pid],
                )
            )
            conflicted.add(pid)
            selected.pop(pid, None)
            continue
        all_seen[pid] = val
        if pid not in conflicted and val > 1e-9:
            selected[pid] = val

    return selected, conflicted, violations, True


def _check_discount_allowed(
    discount_value: float,
    product: dict[str, Any],
    *,
    index: int,
    offer: Any,
) -> dict[str, Any] | None:
    pid = str(product.get("id", ""))
    options = product.get("discount_options")
    if not isinstance(options, list) or not options:
        return _violation(
            "MISSING_DISCOUNT_OPTIONS",
            f"المنتج {pid} لا يحتوي على خيارات خصم معرّفة (discount_options) في الكتالوج.",
            index=index,
            offer=offer,
            product_id=pid,
        )
    allowed = [float(o) for o in options if _is_finite_num(o)]
    if not allowed:
        return _violation(
            "MISSING_DISCOUNT_OPTIONS",
            f"المنتج {pid} لا يحتوي على خيارات خصم رقمية صالحة في الكتالوج.",
            index=index,
            offer=offer,
            product_id=pid,
        )
    if any(abs(discount_value - opt) <= 1e-9 for opt in allowed):
        return None
    allowed_str = ", ".join(f"{opt * 100:g}%" for opt in allowed)
    return _violation(
        "DISCOUNT_NOT_IN_CATALOG",
        f"الخصم {discount_value * 100:g}% غير مسموح للمنتج {pid} في الكتالوج؛ القيم المسموحة: [{allowed_str}].",
        index=index,
        offer=offer,
        product_id=pid,
        value=discount_value,
        allowed=allowed,
    )


def _check_customer_constraints(
    discount_value: float,
    pid: str,
    max_discount: float | None,
    no_discount_products: set[str],
    *,
    index: int,
    offer: Any,
) -> list[dict[str, Any]]:
    violations: list[dict[str, Any]] = []
    if pid in no_discount_products and discount_value > 0:
        violations.append(
            _violation(
                "PRODUCT_DISCOUNT_FORBIDDEN",
                f"المنتج {pid} مستثنى من الخصومات حسب قيود العميل (no_discount_products).",
                index=index,
                offer=offer,
                product_id=pid,
                value=discount_value,
            )
        )
    if max_discount is not None and discount_value > max_discount + 1e-9:
        violations.append(
            _violation(
                "EXCEEDS_MAX_DISCOUNT",
                f"الخصم {discount_value * 100:g}% يتجاوز الحد الأقصى المسموح به ({max_discount * 100:g}%) في قيود العميل.",
                index=index,
                offer=offer,
                product_id=pid,
                value=discount_value,
                allowed={"maximum": max_discount},
            )
        )
    return violations


def _check_engine_discount(
    discount_value: float,
    pid: str,
    selected_discounts: dict[str, float],
    conflicted_pids: set[str],
    *,
    index: int,
    offer: Any,
) -> dict[str, Any] | None:
    if pid in conflicted_pids:
        return _violation(
            "CONFLICTING_APPROVED_DISCOUNTS",
            f"لا يمكن اعتماد عرض للمنتج {pid} بسبب تعارض أو عدم صلاحية الخصم المعتمد من المحرك.",
            index=index,
            offer=offer,
            product_id=pid,
            value=discount_value,
        )
    if pid not in selected_discounts:
        return _violation(
            "NO_DISCOUNT_SELECTED",
            f"لم يختَر المحرك خصمًا للمنتج {pid}؛ يجب إرجاع العروض فارغة لهذا المنتج.",
            index=index,
            offer=offer,
            product_id=pid,
            value=discount_value,
        )
    expected = selected_discounts[pid]
    if abs(discount_value - expected) > 1e-9:
        return _violation(
            "DISCOUNT_MISMATCH_ENGINE",
            f"الخصم {discount_value * 100:g}% لا يطابق الخصم الذي اختاره المحرك للمنتج {pid} ({expected * 100:g}%).",
            index=index,
            offer=offer,
            product_id=pid,
            value=discount_value,
            expected=expected,
        )
    return None


def _check_product_discount(
    discount_value: float,
    product: dict[str, Any],
    selected_discounts: dict[str, float],
    conflicted_pids: set[str],
    max_discount: float | None,
    no_discount_products: set[str],
    *,
    index: int,
    offer: Any,
) -> list[dict[str, Any]]:
    pid = str(product.get("id", ""))
    violations: list[dict[str, Any]] = []
    if discount_value <= 1e-9:
        violations.append(
            _violation(
                "NO_DISCOUNT_SELECTED",
                f"العرض للمنتج {pid} يجب أن يحمل خصمًا موجبًا مطابقًا لقرار المحرك؛ الأفكار العامة بدون خصم توضع في angles.",
                index=index,
                offer=offer,
                product_id=pid,
                value=discount_value,
            )
        )
        return violations

    cat_v = _check_discount_allowed(discount_value, product, index=index, offer=offer)
    if cat_v is not None:
        violations.append(cat_v)

    violations.extend(
        _check_customer_constraints(
            discount_value,
            pid,
            max_discount,
            no_discount_products,
            index=index,
            offer=offer,
        )
    )

    eng_v = _check_engine_discount(
        discount_value,
        pid,
        selected_discounts,
        conflicted_pids,
        index=index,
        offer=offer,
    )
    if eng_v is not None:
        violations.append(eng_v)
    return violations


def _validate_dict_offer(
    offer: dict[str, Any],
    index: int,
    products_by_id: dict[str, dict[str, Any]],
    products_by_name: dict[str, dict[str, Any]],
    adsets_by_id: dict[str, dict[str, Any]],
    selected_discounts: dict[str, float],
    conflicted_pids: set[str],
    max_discount: float | None,
    no_discount_products: set[str],
) -> list[dict[str, Any]]:
    violations: list[dict[str, Any]] = []
    raw_pid = offer.get("product_id")
    raw_pname = offer.get("product_name")
    raw_gid = offer.get("ad_set_id")

    product: dict[str, Any] | None = None
    if raw_pid is not None:
        if not isinstance(raw_pid, str) or not raw_pid.strip():
            violations.append(
                _violation(
                    "INVALID_OFFER_FORMAT",
                    "قيمة product_id في العرض يجب أن تكون نصًا غير فارغ.",
                    index=index,
                    offer=offer,
                )
            )
        else:
            pid_clean = raw_pid.strip()
            product = products_by_id.get(pid_clean)
            if product is None:
                violations.append(
                    _violation(
                        "UNKNOWN_PRODUCT_OFFER",
                        f"العرض يشير إلى منتج غير موجود في الكتالوج: {pid_clean}.",
                        index=index,
                        offer=offer,
                        product_id=pid_clean,
                    )
                )
    elif raw_pname is not None:
        if not isinstance(raw_pname, str) or not raw_pname.strip():
            violations.append(
                _violation(
                    "INVALID_OFFER_FORMAT",
                    "قيمة product_name في العرض يجب أن تكون نصًا غير فارغ.",
                    index=index,
                    offer=offer,
                )
            )
        else:
            pname_clean = raw_pname.strip()
            product = products_by_name.get(_normalize_text(pname_clean))
            if product is None:
                violations.append(
                    _violation(
                        "UNKNOWN_PRODUCT_OFFER",
                        f"العرض يشير إلى اسم منتج غير موجود في الكتالوج: {pname_clean}.",
                        index=index,
                        offer=offer,
                        product_name=pname_clean,
                    )
                )
    else:
        violations.append(
            _violation(
                "MISSING_CATALOG_REF",
                "العرض لا يحتوي على مرجع منتج من الكتالوج (product_id أو product_name).",
                index=index,
                offer=offer,
            )
        )

    if raw_gid is not None:
        if not isinstance(raw_gid, str) or not raw_gid.strip():
            violations.append(
                _violation(
                    "INVALID_OFFER_FORMAT",
                    "قيمة ad_set_id في العرض يجب أن تكون نصًا غير فارغ.",
                    index=index,
                    offer=offer,
                )
            )
        else:
            gid_clean = raw_gid.strip()
            adset = adsets_by_id.get(gid_clean)
            if adset is None:
                violations.append(
                    _violation(
                        "UNKNOWN_ADSET_OFFER",
                        f"العرض يشير إلى مجموعة إعلانات غير موجودة في المتجر: {gid_clean}.",
                        index=index,
                        offer=offer,
                        ad_set_id=gid_clean,
                    )
                )
            elif product is not None:
                adset_pids = adset.get("product_ids")
                pid = str(product.get("id", ""))
                if isinstance(adset_pids, list) and adset_pids and pid not in adset_pids:
                    violations.append(
                        _violation(
                            "OFFER_PRODUCT_ADSET_MISMATCH",
                            f"المنتج {pid} غير مرتبط بمجموعة الإعلانات {gid_clean} في الكتالوج.",
                            index=index,
                            offer=offer,
                            product_id=pid,
                            ad_set_id=gid_clean,
                        )
                    )

    present_disc_keys = [key for key in _DISCOUNT_KEYS if key in offer]
    if not present_disc_keys:
        violations.append(
            _violation(
                "MISSING_DISCOUNT_VALUE",
                "العرض لا يحتوي على قيمة خصم مطابقة لقرار المحرك؛ الأفكار الترويجية العامة بدون خصم توضع في angles.",
                index=index,
                offer=offer,
            )
        )
        return violations

    valid_vals: list[float] = []
    for key in present_disc_keys:
        val = offer[key]
        if not _is_finite_num(val):
            violations.append(
                _violation(
                    "INVALID_DISCOUNT_VALUE",
                    f"قيمة الخصم في الحقل {key} يجب أن تكون رقمًا صالحًا منتهيًا.",
                    index=index,
                    offer=offer,
                    field=key,
                    value=val,
                )
            )
        else:
            valid_vals.append(float(val))

    if len(valid_vals) > 1 and any(abs(v - valid_vals[0]) > 1e-9 for v in valid_vals[1:]):
        violations.append(
            _violation(
                "CONFLICTING_DISCOUNT_VALUES",
                "توجد قيم خصم متعارضة داخل نفس العرض.",
                index=index,
                offer=offer,
            )
        )
        return violations

    if valid_vals and product is not None:
        violations.extend(
            _check_product_discount(
                valid_vals[0],
                product,
                selected_discounts,
                conflicted_pids,
                max_discount,
                no_discount_products,
                index=index,
                offer=offer,
            )
        )

    return violations


def _validate_string_offer(
    offer: str,
    index: int,
    products_by_id: dict[str, dict[str, Any]],
    products_by_name: dict[str, dict[str, Any]],
    selected_discounts: dict[str, float],
    conflicted_pids: set[str],
    max_discount: float | None,
    no_discount_products: set[str],
) -> list[dict[str, Any]]:
    norm = _normalize_text(offer)
    if not norm:
        return [
            _violation(
                "INVALID_OFFER_FORMAT",
                "العرض النصي فارغ ولا يمكن التحقق منه مقابل الكتالوج.",
                index=index,
                offer=offer,
            )
        ]

    matched_products: dict[str, dict[str, Any]] = {}
    for pid, prod in products_by_id.items():
        if _boundary_pattern(_normalize_text(pid)).search(norm):
            matched_products[pid] = prod
    for pname_norm, prod in products_by_name.items():
        if _boundary_pattern(pname_norm).search(norm):
            matched_products[str(prod["id"])] = prod

    if not matched_products:
        return [
            _violation(
                "OFFER_NOT_IN_CATALOG",
                f"العرض «{offer}» لا يطابق أي منتج موجود في الكتالوج.",
                index=index,
                offer=offer,
            )
        ]

    pct_matches = _PCT_RE.findall(norm)
    if not pct_matches:
        return [
            _violation(
                "MISSING_DISCOUNT_VALUE",
                "العرض النصي لا يحدد نسبة خصم مطابقة لقرار المحرك؛ الأفكار الترويجية العامة بدون خصم توضع في angles.",
                index=index,
                offer=offer,
            )
        ]

    violations: list[dict[str, Any]] = []
    for pct_str in pct_matches:
        disc_frac = float(pct_str) / 100.0
        for prod in matched_products.values():
            violations.extend(
                _check_product_discount(
                    disc_frac,
                    prod,
                    selected_discounts,
                    conflicted_pids,
                    max_discount,
                    no_discount_products,
                    index=index,
                    offer=offer,
                )
            )
    return violations


def validate_creative_offers(
    offers: Any,
    state: dict[str, Any] | None,
    *,
    approved_discounts: list[dict[str, Any]] | None = None,
    constraints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate creative offers against catalog products, engine discounts, and constraints.

    Returns ``{passed, violations, valid_offers, rejected_offers, catalog_available,
    approved_discounts_available, discounts_selected}``, following the ``{passed, violations}``
    convention from ``core/validator.py``.

    Fails closed when ``approved_discounts`` is missing, invalid, or contains no positive
    engine-selected discount (empty ``offers`` is accepted in that case).
    """
    products_by_id, products_by_name = _build_product_catalog(state)
    adsets_by_id = _build_adset_catalog(state)
    catalog_available = bool(products_by_id)

    selected_discounts, conflicted_pids, disc_violations, approved_discounts_available = (
        _extract_approved_discounts(approved_discounts)
    )
    max_discount, no_discount_products, constraint_violations = _extract_constraints(constraints)

    def _result(
        violations: list[dict[str, Any]],
        valid_offers: list[Any],
        rejected_offers: list[Any],
    ) -> dict[str, Any]:
        return {
            "passed": len(violations) == 0,
            "violations": violations,
            "valid_offers": valid_offers,
            "rejected_offers": rejected_offers,
            "catalog_available": catalog_available,
            "approved_discounts_available": approved_discounts_available,
            "discounts_selected": bool(selected_discounts),
        }

    if not isinstance(offers, list):
        return _result(
            [
                *constraint_violations,
                *disc_violations,
                _violation(
                    "INVALID_OFFERS_INPUT",
                    "قائمة العروض (offers) يجب أن تكون مصفوفة.",
                    offer=offers,
                ),
            ],
            [],
            [],
        )

    violations: list[dict[str, Any]] = [*constraint_violations, *disc_violations]
    valid_offers: list[Any] = []
    rejected_offers: list[Any] = []

    if not offers:
        return _result(violations, valid_offers, rejected_offers)

    if constraint_violations:
        return _result(violations, [], list(offers))

    if not approved_discounts_available:
        for idx, offer in enumerate(offers):
            violations.append(
                _violation(
                    "APPROVED_DISCOUNTS_MISSING",
                    "الخصومات المعتمدة من المحرك غير متاحة للتحقق من العرض؛ يجب إرجاع قائمة offers فارغة.",
                    index=idx,
                    offer=offer,
                )
            )
            rejected_offers.append(offer)
        return _result(violations, valid_offers, rejected_offers)

    if not isinstance(approved_discounts, list):
        return _result(violations, [], list(offers))

    if not catalog_available:
        for idx, offer in enumerate(offers):
            violations.append(
                _violation(
                    "CATALOG_MISSING",
                    "كتالوج المنتجات غير متاح في state للتحقق من العرض.",
                    index=idx,
                    offer=offer,
                )
            )
            rejected_offers.append(offer)
        return _result(violations, valid_offers, rejected_offers)

    if not selected_discounts:
        for idx, offer in enumerate(offers):
            violations.append(
                _violation(
                    "NO_DISCOUNT_SELECTED",
                    "لا يوجد خصم موجب مختار من المحرك؛ يجب إرجاع قائمة offers فارغة ووضع الأفكار العامة في angles.",
                    index=idx,
                    offer=offer,
                )
            )
            rejected_offers.append(offer)
        return _result(violations, valid_offers, rejected_offers)

    for idx, offer in enumerate(offers):
        if isinstance(offer, dict):
            item_violations = _validate_dict_offer(
                offer,
                idx,
                products_by_id,
                products_by_name,
                adsets_by_id,
                selected_discounts,
                conflicted_pids,
                max_discount,
                no_discount_products,
            )
        elif isinstance(offer, str):
            item_violations = _validate_string_offer(
                offer,
                idx,
                products_by_id,
                products_by_name,
                selected_discounts,
                conflicted_pids,
                max_discount,
                no_discount_products,
            )
        else:
            item_violations = [
                _violation(
                    "INVALID_OFFER_FORMAT",
                    "صيغة العرض غير صالحة؛ يجب أن تكون نصًا أو كائنًا مرتبطًا بمنتج من الكتالوج.",
                    index=idx,
                    offer=offer,
                )
            ]

        if item_violations:
            violations.extend(item_violations)
            rejected_offers.append(offer)
        else:
            valid_offers.append(offer)

    return _result(violations, valid_offers, rejected_offers)


def validate_creative_output(
    creative_output: Any,
    state: dict[str, Any] | None,
    *,
    approved_discounts: list[dict[str, Any]] | None = None,
    constraints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate a creative agent response dict containing an ``offers`` list."""
    products_by_id, _ = _build_product_catalog(state)
    catalog_available = bool(products_by_id)
    selected_discounts, _, _, approved_discounts_available = _extract_approved_discounts(approved_discounts)

    if not isinstance(creative_output, dict):
        return {
            "passed": False,
            "violations": [
                _violation(
                    "INVALID_CREATIVE_OUTPUT",
                    "مخرجات الكريتيف يجب أن تكون كائن JSON يحتوي على قائمة offers.",
                )
            ],
            "valid_offers": [],
            "rejected_offers": [],
            "catalog_available": catalog_available,
            "approved_discounts_available": approved_discounts_available,
            "discounts_selected": bool(selected_discounts),
        }
    if "offers" not in creative_output:
        return {
            "passed": False,
            "violations": [
                _violation(
                    "MISSING_OFFERS_FIELD",
                    "مخرجات الكريتيف لا تحتوي على الحقل المطلوب offers.",
                )
            ],
            "valid_offers": [],
            "rejected_offers": [],
            "catalog_available": catalog_available,
            "approved_discounts_available": approved_discounts_available,
            "discounts_selected": bool(selected_discounts),
        }
    return validate_creative_offers(
        creative_output["offers"],
        state,
        approved_discounts=approved_discounts,
        constraints=constraints,
    )


__all__ = ["validate_creative_offers", "validate_creative_output"]
