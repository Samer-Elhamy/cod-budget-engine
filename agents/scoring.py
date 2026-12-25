"""Consensus scoring across agent outputs."""

from __future__ import annotations

from typing import Any


def consensus_from_causes(ranked: list[dict[str, Any]]) -> float:
    if not ranked:
        return 0.0
    top = ranked[0].get("prob", 0.0)
    if len(ranked) == 1:
        return float(top)
    second = ranked[1].get("prob", 0.0)
    margin = float(top) - float(second)
    return min(1.0, float(top) + margin * 0.5)