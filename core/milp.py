"""Weekly budget MILP via HiGHS.

maximize   sum_p V_p,d(z_p) - sum_g x_g
subject to z_p = sum_g M_gp x_g          (attribution, mixed ad sets)
           sum_g x_g = budget            (also <= cash - cash floor)
           lo_g <= x_g <= hi_g           (pins, max change, min/max budget)
           one discount level d per product p

``V_p,d(z) = sellable orders(z, d) * margin(z, d)`` so demand, discount,
refusal, returns and size-level stock are all inside the objective. Each curve
is piecewise linear with SOS2 adjacency enforced by segment binaries.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

import highspy

from core.estimate import estimate_products, estimates_dict
from core.reasons import reason_ar
from core.validator import validate_decision

DISCOUNT_LEVELS = [0.0, 0.1, 0.2, 0.3]
N_SEGMENTS = 6
# Share of demand lost when any core size is out (same value as SimConfig).
CORE_STOCKOUT_PENALTY = 0.35
# Tie-breakers only: prefer last week's budgets and the smaller discount.
STABILITY_WEIGHT = 1e-4
DISCOUNT_TIEBREAK = 1e-3


def _bounded_probability(value: Any) -> float:
    try:
        probability = float(value)
    except (TypeError, ValueError):
        return 0.0
    return min(max(probability, 0.0), 1.0) if math.isfinite(probability) else 0.0


def _weekly_response(par: dict[str, float], meta: dict[str, Any], x: float, d: float = 0.0) -> tuple[float, float, float]:
    """Steady-state (demand, refusal rate, margin per shipped order) at weekly spend ``x``."""
    lam = min(max(float(par.get("lam", 0.3)), 0.0), 0.95)
    kappa = max(float(par.get("kappa", 6000.0)), 1e-6)
    eps = float(par.get("eps", 1.3))
    g = min((1.0 - d) ** (-eps), 2.5) if d > 0 else 1.0
    sat = 1.0 - math.exp(-(x / (1.0 - lam)) / kappa)
    orders = (float(par.get("b", 8.0)) + float(par.get("a", 65.0)) * sat) * g
    kappa_r = max(float(par.get("kappa_r", 5000.0)), 1e-6)
    r = float(par.get("r0", 0.14)) + float(par.get("rho", 0.10)) * (1.0 - math.exp(-x / kappa_r))
    r = min(max(r, 0.0), 1.0)
    q = _bounded_probability(par.get("q", 0.0))
    kept = (1.0 - r) * (1.0 - q)
    margin = (
        kept * (meta["price"] * (1.0 - d) * (1.0 - meta["cod_fee_rate"]) - meta["unit_cost"])
        - meta["ship_cost"]
        - r * meta.get("refusal_cost", 0.0)
    )
    return orders, r, margin


def sellable_orders(demand: float, meta: dict[str, Any]) -> float:
    """Expected orders that stock can fill. Core sizes cannot be substituted."""
    sizes = meta["sizes"]
    weights = meta.get("size_weights") or {}
    total_w = sum(weights.values())
    if total_w <= 0:
        core = set(meta.get("core_sizes") or [])
        if any(sizes.get(size, 0) <= 0 for size in core):
            demand *= 1.0 - CORE_STOCKOUT_PENALTY
        return min(demand, float(sum(sizes.values())))
    core = set(meta.get("core_sizes") or [])
    if any(sizes.get(s, 0) <= 0 for s in core):
        demand *= 1.0 - CORE_STOCKOUT_PENALTY
    core_sales = sum(
        min(float(sizes.get(s, 0)), demand * w / total_w) for s, w in weights.items() if s in core
    )
    other_share = sum(w for s, w in weights.items() if s not in core) / total_w
    other_stock = float(sum(v for s, v in sizes.items() if s not in core))
    return core_sales + min(other_stock, demand * other_share)


def _allowed_discounts(pid: str, meta: dict[str, Any], c: dict[str, Any]) -> list[float]:
    max_disc = c.get("max_discount")
    options = meta.get("discount_options")
    out = [0.0]
    if pid in set(c.get("no_discount_products") or []):
        return out
    for d in DISCOUNT_LEVELS[1:]:
        if options is not None and d not in options:
            continue
        if max_disc is not None and d > float(max_disc) + 1e-9:
            continue
        out.append(d)
    return out


def classify_status(model_status: Any, primal_status: int) -> str:
    """Map a HiGHS outcome to optimal / feasible / infeasible / failed."""
    status = highspy.HighsModelStatus
    if model_status == status.kOptimal:
        return "optimal"
    if model_status == status.kInfeasible:
        return "infeasible"
    limits = (status.kTimeLimit, status.kIterationLimit, status.kSolutionLimit)
    if model_status in limits and primal_status == int(highspy.kSolutionStatusFeasible):
        return "feasible"
    return "failed"


class _Model:
    """Small column/row builder around HiGHS."""

    def __init__(self) -> None:
        self.lower: list[float] = []
        self.upper: list[float] = []
        self.cost: list[float] = []
        self.integers: list[int] = []
        self.rows: list[tuple[list[tuple[int, float]], float, float]] = []

    def col(self, lo: float, hi: float, cost: float = 0.0, integer: bool = False) -> int:
        self.lower.append(lo)
        self.upper.append(hi)
        self.cost.append(cost)
        if integer:
            self.integers.append(len(self.cost) - 1)
        return len(self.cost) - 1

    def row(self, coeffs: list[tuple[int, float]], lo: float, hi: float) -> None:
        self.rows.append((coeffs, lo, hi))

    def solve(self) -> tuple[str, list[float]]:
        h = highspy.Highs()
        for name, value in (
            ("output_flag", False),
            ("time_limit", 30.0),
            ("mip_rel_gap", 1e-7),
            ("mip_abs_gap", 1e-6),
            ("random_seed", 0),
        ):
            h.setOptionValue(name, value)
        n = len(self.cost)
        h.addVars(n, self.lower, self.upper)
        h.changeColsCost(n, list(range(n)), self.cost)
        if self.integers:
            h.changeColsIntegrality(
                len(self.integers), self.integers, [highspy.HighsVarType.kInteger] * len(self.integers)
            )
        for coeffs, lo, hi in self.rows:
            h.addRow(lo, hi, len(coeffs), [i for i, _ in coeffs], [v for _, v in coeffs])
        h.changeObjectiveSense(highspy.ObjSense.kMaximize)
        if h.run() == highspy.HighsStatus.kError:
            return "failed", []
        status = classify_status(h.getModelStatus(), int(h.getInfo().primal_solution_status))
        values = list(h.getSolution().col_value) if status in ("optimal", "feasible") else []
        if values and len(values) != n:
            return "failed", []
        return status, values


def plan_milp(
    state: dict[str, Any],
    constraints: dict[str, Any] | None = None,
    estimates: dict[str, dict[str, float]] | None = None,
) -> dict[str, Any]:
    c = dict(constraints or {})
    max_chg = float(c.get("max_change_pct", 0.25))
    excluded = set(c.get("excluded_ad_sets") or [])
    pinned = c.get("pinned") or {}
    cash_floor = float(c.get("cash_floor", 0.0))
    min_b = c.get("min_budget_per_adset")
    max_b = c.get("max_budget_per_adset")

    budget = float(state["budget_weekly"])
    coverage = float(state["attribution"].get("coverage", 1.0))
    aggregate_mode = coverage < 0.70
    notes: list[str] = ["إسناد أقل من 70%"] if aggregate_mode else []

    def refuse(reason: str) -> dict[str, Any]:
        return _empty_milp_decision(state, aggregate_mode, reason)

    cash_available = float(state["cash_available"])
    if cash_available + 1e-9 < cash_floor:
        return refuse("الكاش المتاح أقل من Cash Floor؛ تم حجب الخطة.")
    if max(0.0, cash_available - cash_floor) + 1e-9 < budget:
        return refuse("الميزانية الأسبوعية تتجاوز الكاش المتاح بعد Cash Floor؛ لا يمكن إصدار توزيع آمن.")

    active = [g for g in state["ad_sets"] if g["status"] == "active" and g["id"] not in excluded]
    if not active:
        return refuse("لا توجد مجموعات إعلانية نشطة.")

    active_ids = {g["id"] for g in active}
    unknown_pins = sorted(set(pinned) - active_ids)
    if unknown_pins:
        return refuse(f"لا يمكن تثبيت ميزانية لمجموعة غير نشطة أو غير موجودة: {', '.join(unknown_pins)}.")

    matrix = state["attribution"]["matrix"]
    products = {p["id"]: p for p in state["products"]}
    for g in active:
        if sum(matrix.get(g["id"], {}).values()) > 1.0 + 1e-6:
            return refuse(f"حصص الإسناد للمجموعة {g['id']} تتجاوز 100%؛ سيتم احتساب الصرف مرتين.")

    if estimates is None:
        posteriors = estimate_products(state)
        est = estimates_dict(posteriors)
        weak = sorted(pid for pid, p in posteriors.items() if p.method != "map" and p.method != "pymc")
        if weak:
            notes.append(f"تقدير ضعيف (افتراضات مسبقة أو بديل) للمنتجات: {', '.join(weak)}")
    else:
        est = estimates

    # Budget bounds in piasters, so rounding can never break a limit.
    n_g = len(active)
    budget_c = round(budget * 100)
    prev = {g["id"]: float(g.get("spend_last_week", budget / n_g)) for g in active}
    bounds: list[tuple[int, int]] = []
    change_bounds: list[tuple[int, int]] = []
    for g in active:
        pv = prev[g["id"]]
        lo = max(0.0, pv * (1 - max_chg))
        hi = pv * (1 + max_chg) if pv > 0 else budget
        lo_c, hi_c = math.ceil(lo * 100 - 1e-6), math.floor(hi * 100 + 1e-6)
        change_bounds.append((lo_c, hi_c))
        if g["id"] in pinned:
            pin_c = round(float(pinned[g["id"]]) * 100)
            if pin_c < lo_c or pin_c > hi_c:
                return refuse(
                    f"الميزانية المثبتة للمجموعة {g['id']} تتجاوز حد التغيير المسموح."
                )
            pin_amount = pin_c / 100
            if min_b is not None and 0 < pin_amount < float(min_b):
                return refuse(f"الميزانية المثبتة للمجموعة {g['id']} أقل من الحد الأدنى.")
            if max_b is not None and pin_amount > float(max_b):
                return refuse(f"الميزانية المثبتة للمجموعة {g['id']} أعلى من الحد الأقصى.")
            lo_c = hi_c = pin_c
        else:
            if min_b is not None:
                lo_c = max(lo_c, math.ceil(float(min_b) * 100 - 1e-6))
            if max_b is not None:
                hi_c = min(hi_c, math.floor(float(max_b) * 100 + 1e-6))
        hi_c = min(hi_c, budget_c)
        if lo_c > hi_c:
            return refuse(f"قيود الميزانية للمجموعة {g['id']} متعارضة؛ لا يوجد توزيع ممكن.")
        bounds.append((lo_c, hi_c))
    if not sum(b[0] for b in bounds) <= budget_c <= sum(b[1] for b in bounds):
        return refuse("لا يمكن توزيع الميزانية بالكامل داخل حدود التغيير والحد الأدنى/الأقصى.")

    model = _Model()
    x_cols = [model.col(lo / 100, hi / 100, -1.0) for lo, hi in bounds]
    for col, g in zip(x_cols, active):
        dev = model.col(0.0, highspy.kHighsInf, -STABILITY_WEIGHT)
        model.row([(dev, 1.0), (col, -1.0)], -prev[g["id"]], highspy.kHighsInf)
        model.row([(dev, 1.0), (col, 1.0)], prev[g["id"]], highspy.kHighsInf)
    model.row([(i, 1.0) for i in x_cols], budget, budget)

    disc_cols: dict[str, list[tuple[float, int]]] = {}
    for pid, meta in products.items():
        if pid not in est:
            continue
        shares = [float(matrix.get(g["id"], {}).get(pid, 0.0)) for g in active]
        z_lo = sum(sh * lo / 100 for sh, (lo, _) in zip(shares, bounds))
        z_hi = max(z_lo, min(budget, sum(sh * hi / 100 for sh, (_, hi) in zip(shares, bounds))))
        zs = [z_lo + (z_hi - z_lo) * k / N_SEGMENTS for k in range(N_SEGMENTS + 1)]

        ys: list[tuple[float, int]] = []
        lambdas: list[list[int]] = []
        for d in _allowed_discounts(pid, meta, c):
            y = model.col(0.0, 1.0, -DISCOUNT_TIEBREAK * d, integer=True)
            ys.append((d, y))
            curve = []
            for z in zs:
                demand, _, margin = _weekly_response(est[pid], meta, z, d)
                curve.append(model.col(0.0, 1.0, sellable_orders(demand, meta) * margin))
            lambdas.append(curve)
            model.row([*((col, 1.0) for col in curve), (y, -1.0)], 0.0, 0.0)
        disc_cols[pid] = ys
        model.row([(y, 1.0) for _, y in ys], 1.0, 1.0)

        # z_p = sum_g M_gp x_g
        link = [(curve[k], zs[k]) for curve in lambdas for k in range(len(zs)) if zs[k] != 0.0]
        link += [(col, -sh) for col, sh in zip(x_cols, shares) if sh > 0]
        if link:
            model.row(link, 0.0, 0.0)

        # SOS2: only the two breakpoints of the chosen segment may be non-zero.
        seg = [model.col(0.0, 1.0, integer=True) for _ in range(N_SEGMENTS)]
        model.row([(s, 1.0) for s in seg], 1.0, 1.0)
        for k in range(len(zs)):
            adjacent = [(seg[j], -1.0) for j in (k - 1, k) if 0 <= j < N_SEGMENTS]
            model.row([*((curve[k], 1.0) for curve in lambdas), *adjacent], -highspy.kHighsInf, 0.0)

    status, values = model.solve()
    if status == "infeasible":
        return refuse("القيود متعارضة (MILP infeasible)؛ تم حجب التوزيع.")
    if status == "failed":
        return refuse("تعذر الوصول إلى حل MILP صالح؛ تم حجب التوزيع.")
    if status == "feasible":
        notes.append("حل ممكن لكن لم تثبت أمثليته خلال المهلة")

    # Round to piasters and place the residual where there is room.
    cents = [min(max(round(values[col] * 100), lo), hi) for col, (lo, hi) in zip(x_cols, bounds)]
    residual = budget_c - sum(cents)
    for i, (lo, hi) in enumerate(bounds):
        step = min(max(residual, lo - cents[i]), hi - cents[i])
        cents[i] += step
        residual -= step
    if residual != 0:
        return refuse("تعذر تقريب التوزيع دون كسر القيود.")

    allocations = []
    for g, b_c, (lo, hi), (chg_lo, chg_hi) in zip(active, cents, bounds, change_bounds):
        b = b_c / 100
        pv = prev[g["id"]]
        chg = (b - pv) / pv if pv > 0 else 0.0
        if g["id"] in pinned:
            code = "pinned"
        elif pv > 0 and b_c in (chg_lo, chg_hi):
            code = "milp_capped"
        elif b_c in (lo, hi) and (min_b is not None or max_b is not None):
            code = "milp_budget_bound"
        else:
            code = "milp_optimal"
        allocations.append(
            {
                "ad_set_id": g["id"],
                "budget": b,
                "prev_budget": pv,
                "change_pct": round(chg, 4),
                "reason_ar": reason_ar(code, cap=max_chg * 100),
                "reason_code": code,
            }
        )

    discounts = []
    for pid in products:
        chosen = next((d for d, y in disc_cols.get(pid, []) if values[y] > 0.5), 0.0)
        reason = reason_ar("profit_discount", disc=chosen * 100) if chosen else reason_ar("no_discount")
        discounts.append({"product_id": pid, "discount": chosen, "reason_ar": reason})

    # Report from the exact curves, not from the linear approximation.
    spend = sum(a["budget"] for a in allocations)
    chosen_disc = {d["product_id"]: d["discount"] for d in discounts}
    planned_x = product_spend_from_allocation(state, {a["ad_set_id"]: a["budget"] for a in allocations})
    exp_profit, exp_cash, exp_orders, exp_refused = -spend, 0.0, 0.0, 0.0
    for pid, meta in products.items():
        if pid not in est:
            continue
        d = chosen_disc.get(pid, 0.0)
        demand, r, margin = _weekly_response(est[pid], meta, planned_x.get(pid, 0.0), d)
        orders = sellable_orders(demand, meta)
        kept = orders * (1.0 - r) * (1.0 - _bounded_probability(est[pid].get("q", 0.0)))
        exp_profit += orders * margin
        exp_cash += kept * meta["price"] * (1.0 - d) * (1.0 - meta["cod_fee_rate"])
        exp_orders += orders
        exp_refused += orders * r

    rotations = _rotations(state, active, budget)

    decision = {
        "store_id": state["store_id"],
        "week_start": state["week_start"],
        "engine": "milp",
        "allocations": allocations,
        "discounts": discounts,
        "rotations": rotations,
        "expected": {
            "profit": float(exp_profit),
            "cash_collected": float(exp_cash),
            "refusal_rate": float(exp_refused / exp_orders) if exp_orders > 0 else 0.14,
            "stockouts_avoided": 0.0,
            "spend": spend,
        },
        "validator": {"passed": True, "violations": []},
        "fallback": _fallback_payload(aggregate_mode, "؛ ".join(notes) or None),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    decision["validator"] = validate_decision(state, decision, constraints)
    return decision


def _rotations(state: dict[str, Any], active: list[dict[str, Any]], budget: float) -> list[dict[str, Any]]:
    """Learning-phase rotation hint (behaviour unchanged, see review notes)."""
    cpa_proxy = budget / max(len(active), 1) / max(
        sum(int(r.get("orders", 0)) for r in state["history"][-len(active) * 4 :]) or 1, 1
    )
    x_learn = 50.0 * max(cpa_proxy, 50.0)
    if len(active) <= max(1, int(budget // x_learn)):
        return []
    return [
        {
            "ad_set_id": active[-1]["id"],
            "product_ids": [active[-1]["product_ids"][0]] if active[-1]["product_ids"] else [],
            "reason_ar": reason_ar("rotation"),
        }
    ]


def _fallback_payload(aggregate_mode: bool, reason: str | None) -> dict[str, Any]:
    out: dict[str, Any] = {"aggregate_mode": aggregate_mode}
    if reason:
        out["reason"] = reason
    return out


def _empty_milp_decision(state: dict[str, Any], aggregate: bool, reason: str | None) -> dict[str, Any]:
    return {
        "store_id": state["store_id"],
        "week_start": state["week_start"],
        "engine": "milp",
        "allocations": [],
        "discounts": [],
        "rotations": [],
        "expected": {
            "profit": 0.0,
            "cash_collected": 0.0,
            "refusal_rate": 0.0,
            "stockouts_avoided": 0.0,
            "spend": 0.0,
        },
        "validator": {
            "passed": False,
            "violations": [{"code": "NO_SAFE_PLAN", "message_ar": reason or "لا توجد خطة آمنة."}],
        },
        "fallback": _fallback_payload(aggregate, reason),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def product_spend_from_allocation(
    state: dict[str, Any], allocation: dict[str, float]
) -> dict[str, float]:
    matrix = state["attribution"]["matrix"]
    out: dict[str, float] = {}
    for g_id, amt in allocation.items():
        row = matrix.get(g_id, {})
        for pid, sh in row.items():
            out[pid] = out.get(pid, 0.0) + amt * sh
    return out
