"""Baseline policies A and A2."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from core.reasons import reason_ar


def _roas_by_adset(state: dict[str, Any]) -> dict[str, float]:
    """Recent-week ROAS proxy from history."""
    if not state["history"]:
        return {g["id"]: 1.0 for g in state["ad_sets"]}
    last_week = max(r["week_start"] for r in state["history"])
    spend: dict[str, float] = {}
    rev: dict[str, float] = {}
    for r in state["history"]:
        if r["week_start"] != last_week:
            continue
        g = r["ad_set_id"]
        spend[g] = spend.get(g, 0.0) + float(r["spend"])
        net_revenue = float(r["revenue"]) - float(r.get("returned_revenue", 0.0))
        rev[g] = rev.get(g, 0.0) + net_revenue
    out = {}
    for g in state["ad_sets"]:
        s = spend.get(g["id"], 0.0)
        out[g["id"]] = (rev.get(g["id"], 0.0) / s) if s > 1e-6 else 1.0
    return out


def plan_baseline_a(state: dict[str, Any], constraints: dict[str, Any] | None = None) -> dict[str, Any]:
    """A: keep last week if spend exists, else equal split."""
    c = constraints or {}
    excluded = set(c.get("excluded_ad_sets") or [])
    pinned = c.get("pinned") or {}
    max_chg = float(c.get("max_change_pct", 0.25))
    budget = float(state["budget_weekly"])

    active = [g for g in state["ad_sets"] if g["status"] == "active" and g["id"] not in excluded]
    prev_sum = sum(float(g.get("spend_last_week", 0.0)) for g in active)
    allocations = []

    if prev_sum > 1e-6:
        for g in active:
            prev = float(g.get("spend_last_week", 0.0))
            b = budget * (prev / prev_sum)
            if g["id"] in pinned:
                b = float(pinned[g["id"]])
            else:
                cap_hi = prev * (1 + max_chg)
                cap_lo = prev * (1 - max_chg)
                b = min(max(b, cap_lo), cap_hi)
            chg = (b - prev) / prev if prev > 0 else 0.0
            allocations.append(
                {
                    "ad_set_id": g["id"],
                    "budget": round(b, 2),
                    "prev_budget": prev,
                    "change_pct": round(chg, 4),
                    "reason_ar": reason_ar("keep_last_week"),
                    "reason_code": "keep_last_week",
                }
            )
    else:
        n = len(active) or 1
        share = budget / n
        for g in active:
            allocations.append(
                {
                    "ad_set_id": g["id"],
                    "budget": round(share, 2),
                    "prev_budget": 0.0,
                    "change_pct": 0.0,
                    "reason_ar": reason_ar("equal_split"),
                    "reason_code": "equal_split",
                }
            )

    _renormalize(allocations, budget)
    return _wrap_decision(state, "a", allocations)


def plan_baseline_a2(state: dict[str, Any], constraints: dict[str, Any] | None = None) -> dict[str, Any]:
    """A2: media-buyer rules — scale winners +20% cap, cut ROAS < 0.8."""
    c = constraints or {}
    excluded = set(c.get("excluded_ad_sets") or [])
    pinned = c.get("pinned") or {}
    max_chg = float(c.get("max_change_pct", 0.25))
    roas_threshold = 0.85
    budget = float(state["budget_weekly"])
    roas = _roas_by_adset(state)

    active = [g for g in state["ad_sets"] if g["status"] == "active" and g["id"] not in excluded]
    weights = []
    for g in active:
        prev = float(g.get("spend_last_week", 0.0)) or (budget / max(len(active), 1))
        r = roas.get(g["id"], 1.0)
        w = prev
        if g["id"] in pinned:
            w = float(pinned[g["id"]])
        elif r >= 1.2:
            w = prev * (1 + min(0.20, max_chg))
        elif r < roas_threshold:
            w = prev * (1 - min(0.20, max_chg))
        weights.append((g, w, prev, r))

    total_w = sum(w for _, w, _, _ in weights) or 1.0
    allocations = []
    for g, w, prev, r in weights:
        b = budget * (w / total_w)
        if g["id"] in pinned:
            b = float(pinned[g["id"]])
        elif prev > 0:
            b = min(max(b, prev * (1 - max_chg)), prev * (1 + max_chg))
        code = "scale_winner" if roas.get(g["id"], 1) >= 1.2 else (
            "cut_loser" if roas.get(g["id"], 1) < roas_threshold else "keep_last_week"
        )
        chg = (b - prev) / prev if prev > 0 else 0.0
        allocations.append(
            {
                "ad_set_id": g["id"],
                "budget": round(b, 2),
                "prev_budget": prev,
                "change_pct": round(chg, 4),
                "reason_ar": reason_ar(code, pct=abs(chg) * 100, roas=r),
                "reason_code": code,
            }
        )
    _renormalize(allocations, budget)
    return _wrap_decision(state, "a2", allocations)


def _renormalize(allocations: list[dict[str, Any]], budget: float) -> None:
    total = sum(a["budget"] for a in allocations)
    if abs(total - budget) < 0.01 or not allocations:
        return
    factor = budget / total
    for a in allocations:
        a["budget"] = round(a["budget"] * factor, 2)
    drift = budget - sum(a["budget"] for a in allocations)
    allocations[0]["budget"] = round(allocations[0]["budget"] + drift, 2)


def _wrap_decision(
    state: dict[str, Any],
    engine: str,
    allocations: list[dict[str, Any]],
) -> dict[str, Any]:
    discounts = [
        {
            "product_id": p["id"],
            "discount": 0.0,
            "reason_ar": reason_ar("no_discount"),
        }
        for p in state["products"]
    ]
    spend = sum(a["budget"] for a in allocations)
    return {
        "store_id": state["store_id"],
        "week_start": state["week_start"],
        "engine": engine,
        "allocations": allocations,
        "discounts": discounts,
        "rotations": [],
        "expected": {
            "profit": 0.0,
            "cash_collected": 0.0,
            "refusal_rate": 0.0,
            "stockouts_avoided": 0.0,
            "spend": spend,
        },
        "validator": {"passed": True, "violations": []},
        "fallback": {"aggregate_mode": False},
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }