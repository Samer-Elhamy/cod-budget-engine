"""Oracle planner using simulator ground-truth parameters."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from core.reasons import reason_ar
from sim.config import default_true_params


def plan_oracle(state: dict[str, Any], budget_scale: float = 1.0) -> dict[str, Any]:
    """Greedy oracle: allocate budget proportional to marginal profit proxy from true params."""
    true = default_true_params()
    budget = float(state["budget_weekly"]) * budget_scale
    active = [g for g in state["ad_sets"] if g["status"] == "active"]
    scores = []
    for g in active:
        score = 0.0
        for pid in g.get("product_ids", []):
            par = true.get(pid, {})
            a = float(par.get("a", 70.0))
            kappa = float(par.get("kappa", 6000.0))
            lam = float(par.get("lam", 0.3))
            prev = float(g.get("spend_last_week", 0.0)) or budget / max(len(active), 1)
            sat = 1.0 - __import__("math").exp(-(prev / (1.0 - lam)) / kappa)
            score += a * sat
        scores.append((g, max(score, 1e-6)))
    total = sum(s for _, s in scores)
    allocations = []
    for g, s in scores:
        prev = float(g.get("spend_last_week", 0.0))
        b = budget * (s / total)
        chg = (b - prev) / prev if prev > 0 else 0.0
        allocations.append(
            {
                "ad_set_id": g["id"],
                "budget": round(b, 2),
                "prev_budget": prev,
                "change_pct": round(chg, 4),
                "reason_ar": reason_ar("oracle"),
                "reason_code": "oracle",
            }
        )
    return {
        "store_id": state["store_id"],
        "week_start": state["week_start"],
        "engine": "milp",
        "allocations": allocations,
        "discounts": [
            {"product_id": p["id"], "discount": 0.0, "reason_ar": reason_ar("no_discount")}
            for p in state["products"]
        ],
        "rotations": [],
        "expected": {
            "profit": 0.0,
            "cash_collected": 0.0,
            "refusal_rate": 0.0,
            "stockouts_avoided": 0.0,
            "spend": sum(a["budget"] for a in allocations),
        },
        "validator": {"passed": True, "violations": []},
        "fallback": {"aggregate_mode": False},
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }