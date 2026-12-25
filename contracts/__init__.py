"""JSON Schema contracts and validation helper."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

_CONTRACTS_DIR = Path(__file__).resolve().parent

SCHEMA_NAMES = frozenset(
    {"state", "decision", "constraints", "causes", "diagnosis"}
)


@lru_cache(maxsize=len(SCHEMA_NAMES))
def _load_schema(name: str) -> dict[str, Any]:
    if name not in SCHEMA_NAMES:
        raise KeyError(f"Unknown contract schema: {name!r}. Expected one of {sorted(SCHEMA_NAMES)}")
    path = _CONTRACTS_DIR / f"{name}.schema.json"
    with path.open(encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=len(SCHEMA_NAMES))
def _validator(name: str) -> Draft202012Validator:
    schema = _load_schema(name)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validate(name: str, obj: Any) -> None:
    """Validate *obj* against the named contract schema.

    Raises:
        KeyError: unknown schema name.
        jsonschema.ValidationError: object does not match schema.
    """
    _validator(name).validate(obj)


def is_valid(name: str, obj: Any) -> bool:
    try:
        validate(name, obj)
        return True
    except ValidationError:
        return False


def validation_errors(name: str, obj: Any) -> list[str]:
    v = _validator(name)
    return [e.message for e in sorted(v.iter_errors(obj), key=lambda e: e.path)]