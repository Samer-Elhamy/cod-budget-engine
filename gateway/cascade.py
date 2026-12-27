"""Model cascade: real providers first; fake mode must be explicit."""

from __future__ import annotations

from typing import Any, Callable


def ordered_models(models: list[str], fake_only: bool) -> list[str]:
    fake = [m for m in models if m.startswith("fake/")]
    if fake_only:
        return fake or ["fake/text-gen"]
    return [m for m in models if not m.startswith("fake/")]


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
        except Exception as e:  # noqa: BLE001 — try the next configured real provider
            last_err = e
            continue
    if last_err:
        raise last_err
    raise RuntimeError("Cascade exhausted with no valid response")
