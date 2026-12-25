"""Model cascade: cheap models first, stronger on validation failure."""

from __future__ import annotations

from typing import Any, Callable


def ordered_models(models: list[str], fake_only: bool) -> list[str]:
    if fake_only:
        fake = [m for m in models if m.startswith("fake/")]
        return fake or ["fake/text-gen"]
    rest = [m for m in models if not m.startswith("fake/")]
    fake = [m for m in models if m.startswith("fake/")]
    return fake + rest or ["fake/text-gen"]


def cascade_complete(
    models: list[str],
    complete_fn: Callable[[str], dict[str, Any]],
    validate_fn: Callable[[dict[str, Any]], bool],
) -> dict[str, Any]:
    last_err: Exception | None = None
    for model in models:
        try:
            result = complete_fn(model)
            if validate_fn(result):
                result["model_used"] = model
                return result
        except Exception as e:  # noqa: BLE001 — cascade tries next model
            last_err = e
            continue
    if last_err:
        raise last_err
    raise RuntimeError("Cascade exhausted with no valid response")