"""Team orchestration helpers."""

from __future__ import annotations

from typing import Any, Literal

Mode = Literal["d0", "s", "s_plus"]

FIXED_PIPELINE = ("diagnostician", "analyst")
SELF_ORG = ("diagnostician", "analyst", "critic")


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