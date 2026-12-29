"""Known and sealed hidden causes for the simulator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_SIM_DIR = Path(__file__).resolve().parent


def load_known_causes() -> list[dict[str, Any]]:
    path = _SIM_DIR / "causes_known.json"
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def load_sealed_causes() -> list[dict[str, Any]]:
    path = _SIM_DIR / "causes_sealed.json"
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, list) else []


def load_all_causes() -> list[dict[str, Any]]:
    return load_known_causes() + load_sealed_causes()


def causes_by_id(causes: list[dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    items = causes if causes is not None else load_all_causes()
    return {c["id"]: c for c in items}


def cause_is_active(sp: dict[str, Any], week_idx: int) -> bool:
    """Whether a cause's ``sim_params`` window covers ``week_idx`` (inclusive)."""
    end = sp.get("end_week")
    return week_idx >= int(sp.get("start_week", 0)) and (end is None or week_idx <= int(end))


def apply_cause_modifiers(
    params: dict[str, float],
    active: list[dict[str, Any]],
    product_id: str,
    week_idx: int,
) -> dict[str, float]:
    out = dict(params)
    for cause in active:
        sp = cause.get("sim_params") or {}
        if sp.get("product_id") not in (None, product_id):
            continue
        start = int(sp.get("start_week", 0))
        end = sp.get("end_week")
        if week_idx < start:
            continue
        if end is not None and week_idx > int(end):
            continue
        for key in ("a", "b", "kappa", "lam", "r0", "rho", "kappa_r", "eps", "ctr_mult", "cvr_mult"):
            if key in sp:
                if key.endswith("_mult"):
                    base_key = key.replace("_mult", "")
                    if base_key == "ctr":
                        continue
                    if base_key == "cvr":
                        continue
                if key in ("ctr_mult", "cvr_mult"):
                    out[key] = out.get(key, 1.0) * float(sp[key])
                else:
                    out[key] = out.get(key, 0.0) + float(sp[key]) if sp.get("additive") else float(sp[key])
        if "a_mult" in sp:
            out["a"] = out.get("a", 1.0) * float(sp["a_mult"])
        if "b_mult" in sp:
            out["b"] = out.get("b", 1.0) * float(sp["b_mult"])
        if "refusal_add" in sp:
            out["r0"] = out.get("r0", 0.1) + float(sp["refusal_add"])
        if "kappa_r_mult" in sp:
            out["kappa_r"] = out.get("kappa_r", 1000.0) * float(sp["kappa_r_mult"])
    return out