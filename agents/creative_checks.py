"""Catalog checks for creative agent outputs (standalone; not wired into runtime yet)."""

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


def _validate_dict_offer(
    offer: dict[str, Any],
    index: int,
    products_by_id: dict[str, dict[str, Any]],
    products_by_name: dict[str, dict[str, Any]],
    adsets_by_id: dict[str, dict[str, Any]],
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

    for key in _DISCOUNT_KEYS:
        if key not in offer:
            continue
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
        elif product is not None:
            disc_v = _check_discount_allowed(float(val), product, index=index, offer=offer)
            if disc_v is not None:
                violations.append(disc_v)

    return violations


def _validate_string_offer(
    offer: str,
    index: int,
    products_by_id: dict[str, dict[str, Any]],
    products_by_name: dict[str, dict[str, Any]],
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

    violations: list[dict[str, Any]] = []
    pct_matches = _PCT_RE.findall(norm)
    for pct_str in pct_matches:
        disc_frac = float(pct_str) / 100.0
        for prod in matched_products.values():
            disc_v = _check_discount_allowed(disc_frac, prod, index=index, offer=offer)
            if disc_v is not None:
                violations.append(disc_v)
    return violations


def validate_creative_offers(offers: Any, state: dict[str, Any] | None) -> dict[str, Any]:
    """Validate every creative offer against the existing ``state`` product/ad-set catalog.

    Returns ``{passed, violations, valid_offers, rejected_offers, catalog_available}``,
    following the ``{passed, violations}`` convention from ``core/validator.py``.
    """
    products_by_id, products_by_name = _build_product_catalog(state)
    adsets_by_id = _build_adset_catalog(state)
    catalog_available = bool(products_by_id)

    if not isinstance(offers, list):
        return {
            "passed": False,
            "violations": [
                _violation(
                    "INVALID_OFFERS_INPUT",
                    "قائمة العروض (offers) يجب أن تكون مصفوفة.",
                    offer=offers,
                )
            ],
            "valid_offers": [],
            "rejected_offers": [],
            "catalog_available": catalog_available,
        }

    violations: list[dict[str, Any]] = []
    valid_offers: list[Any] = []
    rejected_offers: list[Any] = []

    if not offers:
        return {
            "passed": True,
            "violations": violations,
            "valid_offers": valid_offers,
            "rejected_offers": rejected_offers,
            "catalog_available": catalog_available,
        }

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
        return {
            "passed": False,
            "violations": violations,
            "valid_offers": valid_offers,
            "rejected_offers": rejected_offers,
            "catalog_available": False,
        }

    for idx, offer in enumerate(offers):
        if isinstance(offer, dict):
            item_violations = _validate_dict_offer(offer, idx, products_by_id, products_by_name, adsets_by_id)
        elif isinstance(offer, str):
            item_violations = _validate_string_offer(offer, idx, products_by_id, products_by_name)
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

    return {
        "passed": len(violations) == 0,
        "violations": violations,
        "valid_offers": valid_offers,
        "rejected_offers": rejected_offers,
        "catalog_available": catalog_available,
    }


def validate_creative_output(creative_output: Any, state: dict[str, Any] | None) -> dict[str, Any]:
    """Validate a creative agent response dict containing an ``offers`` list."""
    products_by_id, _ = _build_product_catalog(state)
    catalog_available = bool(products_by_id)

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
        }
    return validate_creative_offers(creative_output["offers"], state)


__all__ = ["validate_creative_offers", "validate_creative_output"]
