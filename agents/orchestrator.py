"""Team orchestration helpers."""

from __future__ import annotations

from typing import Any, Literal

Mode = Literal["d0", "s", "s_plus"]
EscalationLevel = Literal["L0", "L1", "L2", "L3"]

FIXED_PIPELINE = ("diagnostician", "analyst")
SELF_ORG = ("diagnostician", "analyst", "critic")

LEVEL_PIPELINES: dict[EscalationLevel, tuple[str, ...]] = {
    "L0": (),
    "L1": ("diagnostician",),
    "L2": ("diagnostician", "analyst"),
    "L3": ("diagnostician", "analyst", "critic"),
}


def route_mode(mode: str) -> Mode:
    if mode in ("d0", "s", "s_plus"):
        return mode  # type: ignore[return-value]
    return "d0"


def pipeline_for_mode(mode: Mode) -> tuple[str, ...]:
    if mode == "s_plus":
        return SELF_ORG
    if mode == "s":
        return FIXED_PIPELINE
    return ()


def pipeline_for_level(level: EscalationLevel) -> tuple[str, ...]:
    """Return agent role sequence for a conditional escalation level."""
    return LEVEL_PIPELINES.get(level, ())