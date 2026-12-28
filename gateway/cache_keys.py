"""Exact and semantic cache keys for LLM prompts."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

_WS = re.compile(r"\s+")


def _tenant_key(tenant_id: str | None) -> str:
    return tenant_id or "default"


def normalize_prompt(
    messages: list[dict[str, Any]],
    model: str,
    tenant_id: str | None = None,
    **kwargs: Any,
) -> str:
    """Normalize for semantic matching; this deliberately ignores casing."""
    payload = {
        "tenant_id": _tenant_key(tenant_id),
        "messages": messages,
        "model": model,
        "temperature": kwargs.get("temperature"),
        "response_format": kwargs.get("response_format"),
    }
    serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return _WS.sub(" ", serialized.strip().lower())


def exact_cache_key(
    messages: list[dict[str, Any]],
    model: str,
    tenant_id: str | None = None,
    **kwargs: Any,
) -> str:
    """Exact cache key preserves case and every request parameter.

    Lower-casing here can merge prompts whose meaning differs, especially code,
    IDs, case-sensitive labels, and mixed Arabic/English user input.
    """
    payload = {
        "tenant_id": _tenant_key(tenant_id),
        "messages": messages,
        "model": model,
        "temperature": kwargs.get("temperature"),
        "response_format": kwargs.get("response_format"),
    }
    serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def cheap_embedding(text: str, dim: int = 32) -> list[float]:
    """Deterministic cheap pseudo-embedding (no network)."""
    vec = [0.0] * dim
    for i, ch in enumerate(text.encode("utf-8")):
        vec[i % dim] += (ch % 97) / 97.0
    norm = sum(v * v for v in vec) ** 0.5 or 1.0
    return [v / norm for v in vec]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


class PromptCache:
    def __init__(self, semantic_threshold: float = 0.92) -> None:
        self._exact: dict[str, dict[str, Any]] = {}
        self._semantic: list[tuple[str, list[float], str, dict[str, Any]]] = []
        self.semantic_threshold = semantic_threshold
        self.semantic_lookup_tokens = 0

    def get_exact(self, key: str) -> dict[str, Any] | None:
        return self._exact.get(key)

    def get_semantic(
        self,
        norm_text: str,
        tenant_id: str | None = None,
    ) -> tuple[dict[str, Any] | None, int]:
        emb = cheap_embedding(norm_text)
        lookup_tokens = max(1, len(norm_text) // 4)
        self.semantic_lookup_tokens += lookup_tokens
        tenant = _tenant_key(tenant_id)
        best_score = 0.0
        best: dict[str, Any] | None = None
        for stored_tenant, stored_emb, _key, value in self._semantic:
            if stored_tenant != tenant:
                continue
            score = cosine_similarity(emb, stored_emb)
            if score > best_score:
                best_score = score
                best = value
        if best_score >= self.semantic_threshold:
            return best, lookup_tokens
        return None, lookup_tokens

    def put(
        self,
        exact_key: str,
        norm_text: str,
        value: dict[str, Any],
        tenant_id: str | None = None,
    ) -> None:
        self._exact[exact_key] = value
        emb = cheap_embedding(norm_text)
        self._semantic.append((_tenant_key(tenant_id), emb, exact_key, value))
        if len(self._semantic) > 500:
            self._semantic.pop(0)
