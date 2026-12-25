"""Build retrieval documents from demo StoreWeekState and sim known causes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from core.reasons import REASON_TEMPLATES, reason_ar

from kb.models import KbDocument

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SEED = REPO_ROOT / "sim" / "seed_demo.json"
DEFAULT_CAUSES = REPO_ROOT / "sim" / "causes_known.json"

CORE_STOCK_LOW = 5
HIGH_REFUSAL_RATE = 0.35
HIGH_REFUSAL_COUNT = 3


def _load_json(path: Path) -> dict[str, Any] | list[Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _product_maps(state: dict[str, Any]) -> tuple[dict[str, dict], dict[str, dict]]:
    products = {p["id"]: p for p in state.get("products", [])}
    ad_sets = {a["id"]: a for a in state.get("ad_sets", [])}
    return products, ad_sets


def _refusal_rate(row: dict[str, Any]) -> float:
    orders = int(row.get("orders") or 0)
    if orders <= 0:
        return 0.0
    return int(row.get("refused") or 0) / orders


def _stockout_flags(product: dict[str, Any]) -> list[str]:
    sizes = product.get("sizes") or {}
    core = product.get("core_sizes") or []
    flags: list[str] = []
    for sz in core:
        qty = int(sizes.get(sz, 0))
        if qty <= CORE_STOCK_LOW:
            flags.append(f"core_size_low:{sz}={qty}")
    return flags


def _size_sales_skew(row: dict[str, Any], product: dict[str, Any]) -> list[str]:
    """Heuristic: heavy sales on non-core sizes when core inventory is tight."""
    notes: list[str] = []
    sales = row.get("size_sales") or {}
    core = set(product.get("core_sizes") or [])
    sizes = product.get("sizes") or {}
    for sz, sold in sales.items():
        sold_i = int(sold)
        if sold_i <= 0:
            continue
        if sz not in core and any(int(sizes.get(c, 0)) <= CORE_STOCK_LOW for c in core):
            notes.append(f"non_core_demand:{sz}={sold_i}")
    non_core_units = sum(int(v) for k, v in sales.items() if k not in core)
    core_units = sum(int(v) for k, v in sales.items() if k in core)
    if non_core_units > core_units and non_core_units >= 2:
        notes.append("stockout_pressure:size_mix_skewed")
    return notes


def _allocation_reason_for_row(
    row: dict[str, Any],
    product: dict[str, Any],
    stock_flags: list[str],
) -> tuple[str, str]:
    spend = float(row.get("spend") or 0)
    revenue = float(row.get("revenue") or 0)
    rr = _refusal_rate(row)
    roas = (revenue / spend) if spend > 0 else 0.0

    if stock_flags or any("stockout" in n for n in _size_sales_skew(row, product)):
        return "inventory_guard", reason_ar("inventory_guard")
    if spend > 0 and roas < 1.0 and rr >= HIGH_REFUSAL_RATE:
        return "cut_loser", reason_ar("cut_loser", pct=15.0, roas=roas)
    if spend > 0 and roas >= 2.5 and rr < 0.2:
        return "scale_winner", reason_ar("scale_winner", pct=10.0, roas=roas)
    if spend > 0 and roas >= 1.5:
        return "keep_last_week", reason_ar("keep_last_week")
    return "milp_optimal", reason_ar("milp_optimal")


def load_documents_from_state(
    state: dict[str, Any],
    *,
    source: str = "seed_demo",
) -> list[KbDocument]:
    products, ad_sets = _product_maps(state)
    store_id = str(state.get("store_id", "unknown"))
    docs: list[KbDocument] = []

    for row in state.get("history") or []:
        pid = str(row["product_id"])
        aid = str(row["ad_set_id"])
        week = str(row["week_start"])
        product = products.get(pid, {})
        ad = ad_sets.get(aid, {})
        pname = product.get("name", pid)
        aname = ad.get("name", aid)
        rr = _refusal_rate(row)
        stock_flags = _stockout_flags(product)
        skew = _size_sales_skew(row, product)
        reason_code, reason_text = _allocation_reason_for_row(row, product, stock_flags + skew)

        size_sales_s = ", ".join(f"{k}:{v}" for k, v in sorted((row.get("size_sales") or {}).items()))
        body = (
            f"store={store_id} week={week} product={pid} ({pname}) ad_set={aid} ({aname})\n"
            f"spend={row.get('spend')} impressions={row.get('impressions')} clicks={row.get('clicks')}\n"
            f"orders={row.get('orders')} delivered={row.get('delivered')} refused={row.get('refused')} "
            f"returned={row.get('returned')} revenue={row.get('revenue')}\n"
            f"refusal_rate={rr:.2f} size_sales={size_sales_s}\n"
            f"allocation_reason_code={reason_code}\n"
            f"allocation_reason_ar={reason_text}"
        )
        docs.append(
            KbDocument(
                doc_id=f"{source}:outcome:{week}:{pid}:{aid}",
                kind="weekly_product_outcome",
                title=f"أسبوع {week} — {pname} / {aname}",
                text=body,
                metadata={
                    "store_id": store_id,
                    "week_start": week,
                    "product_id": pid,
                    "ad_set_id": aid,
                    "refusal_rate": rr,
                    "reason_code": reason_code,
                    "source": source,
                },
            )
        )

        if int(row.get("refused") or 0) >= HIGH_REFUSAL_COUNT or rr >= HIGH_REFUSAL_RATE:
            docs.append(
                KbDocument(
                    doc_id=f"{source}:refusal:{week}:{pid}",
                    kind="refusal_case",
                    title=f"رفض COD مرتفع — {pname} ({week})",
                    text=(
                        f"رفض استلام COD: refused={row.get('refused')} من orders={row.get('orders')} "
                        f"(refusal_rate={rr:.0%}) للمنتج {pname} أسبوع {week}. "
                        f"قد يرتبط بتأخير شحن أو مزاج السوق. "
                        f"تكلفة الرفض المرجعية={product.get('refusal_cost')} EGP."
                    ),
                    metadata={
                        "week_start": week,
                        "product_id": pid,
                        "refusal_rate": rr,
                        "source": source,
                    },
                )
            )

        if stock_flags or skew:
            docs.append(
                KbDocument(
                    doc_id=f"{source}:stockout:{week}:{pid}",
                    kind="stockout_case",
                    title=f"ضغط مخزون مقاسات — {pname} ({week})",
                    text=(
                        f"نفاد/ضغط مقاسات أساسية للمنتج {pname} أسبوع {week}. "
                        f"core_sizes={product.get('core_sizes')} inventory={product.get('sizes')}. "
                        f"signals={', '.join(stock_flags + skew)}. "
                        f"محاكي size_stockout_penalty يخفض الطلب الفعّال عند نقص المقاس. "
                        f"related_known_cause=size_stockout_pressure"
                    ),
                    metadata={
                        "week_start": week,
                        "product_id": pid,
                        "signals": stock_flags + skew,
                        "source": source,
                    },
                )
            )

        docs.append(
            KbDocument(
                doc_id=f"{source}:alloc:{week}:{pid}:{aid}",
                kind="allocation_reason",
                title=f"سبب توزيع ميزانية — {aname} ({week})",
                text=(
                    f"code={reason_code}\n{reason_text}\n"
                    f"context: product={pname} spend={row.get('spend')} revenue={row.get('revenue')} "
                    f"refusal_rate={rr:.2f}"
                ),
                metadata={
                    "week_start": week,
                    "product_id": pid,
                    "ad_set_id": aid,
                    "reason_code": reason_code,
                    "source": source,
                },
            )
        )

    return docs


def load_known_cause_documents(
    causes_path: Path | None = None,
) -> list[KbDocument]:
    path = causes_path or DEFAULT_CAUSES
    raw = _load_json(path)
    if not isinstance(raw, list):
        return []
    docs: list[KbDocument] = []
    for cause in raw:
        cid = str(cause.get("id", "unknown"))
        params = cause.get("sim_params") or {}
        param_s = ", ".join(f"{k}={v}" for k, v in sorted(params.items()))
        docs.append(
            KbDocument(
                doc_id=f"sim_cause:{cid}",
                kind="known_cause",
                title=f"سبب محاكي معروف — {cid}",
                text=(
                    f"id={cid} family={cause.get('family')} sealed={cause.get('sealed')}\n"
                    f"description={cause.get('description')}\n"
                    f"sim_params: {param_s}\n"
                    f"keywords: refusal stockout creative fatigue attribution tracking price"
                ),
                metadata={"cause_id": cid, "family": cause.get("family")},
            )
        )
    return docs


def load_reason_template_documents() -> list[KbDocument]:
    docs: list[KbDocument] = []
    for code, tpl in REASON_TEMPLATES.items():
        docs.append(
            KbDocument(
                doc_id=f"reason_template:{code}",
                kind="allocation_reason_template",
                title=f"قالب سبب توزيع — {code}",
                text=f"code={code}\n{tpl}",
                metadata={"reason_code": code},
            )
        )
    return docs


def load_documents(
    seed_path: Path | None = None,
    causes_path: Path | None = None,
) -> list[KbDocument]:
    seed = seed_path or DEFAULT_SEED
    state = _load_json(seed)
    if not isinstance(state, dict):
        return []
    out = load_documents_from_state(state, source=seed.stem)
    out.extend(load_known_cause_documents(causes_path))
    out.extend(load_reason_template_documents())
    return out


def load_default_documents() -> list[KbDocument]:
    return load_documents()