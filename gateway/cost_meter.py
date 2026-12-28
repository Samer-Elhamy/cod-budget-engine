"""Full cost meter: tokens, embeddings, compression, USD."""

from __future__ import annotations

from dataclasses import dataclass, field


# USD per 1M tokens (approximate; tests use deterministic math)
PRICE_TABLE: dict[str, dict[str, float]] = {
    "fake/text-gen": {"in": 0.0, "out": 0.0, "cached": 0.0},
    "gpt-4o-mini": {"in": 0.15, "out": 0.60, "cached": 0.075},
    "gemini/gemini-2.0-flash": {"in": 0.10, "out": 0.40, "cached": 0.025},
    "deepseek/deepseek-chat": {"in": 0.14, "out": 0.28, "cached": 0.014},
    "ollama/qwen2.5": {"in": 0.0, "out": 0.0, "cached": 0.0},
    "embeddings": {"in": 0.02, "out": 0.0, "cached": 0.0},
    "compression": {"in": 0.05, "out": 0.0, "cached": 0.0},
}


def _price_for_model(model: str) -> dict[str, float]:
    if model in PRICE_TABLE:
        return PRICE_TABLE[model]
    for key, val in PRICE_TABLE.items():
        if key in model or model.endswith(key.split("/")[-1]):
            return val
    return {"in": 0.20, "out": 0.80, "cached": 0.10}


@dataclass
class CostMeter:
    tokens_in: int = 0
    tokens_out: int = 0
    tokens_cached: int = 0
    embedding_tokens: int = 0
    compression_tokens: int = 0
    cost_usd: float = 0.0
    breakdown: list[dict] = field(default_factory=list)

    def add_llm(
        self,
        model: str,
        tokens_in: int,
        tokens_out: int,
        tokens_cached: int = 0,
        cost_usd_override: float | None = None,
    ) -> float:
        self.tokens_in += tokens_in
        self.tokens_out += tokens_out
        self.tokens_cached += tokens_cached
        prices = _price_for_model(model)
        estimated_cost = (
            (tokens_in - tokens_cached) * prices["in"]
            + tokens_cached * prices["cached"]
            + tokens_out * prices["out"]
        ) / 1_000_000
        cost = (
            max(0.0, float(cost_usd_override))
            if cost_usd_override is not None
            else estimated_cost
        )
        self.cost_usd += cost
        self.breakdown.append(
            {
                "kind": "llm",
                "model": model,
                "tokens_in": tokens_in,
                "tokens_out": tokens_out,
                "tokens_cached": tokens_cached,
                "cost_usd": cost,
                "cost_source": "provider" if cost_usd_override is not None else "price_table_estimate",
            }
        )
        return cost

    def add_embeddings(self, tokens: int) -> float:
        """Record local pseudo-embedding work; no external API is billed."""
        self.embedding_tokens += tokens
        cost = 0.0
        self.breakdown.append({"kind": "embeddings", "tokens": tokens, "cost_usd": cost, "cost_source": "local"})
        return cost

    def add_compression(self, tokens: int) -> float:
        """Record local prompt compression; no external API is billed."""
        self.compression_tokens += tokens
        cost = 0.0
        self.breakdown.append({"kind": "compression", "tokens": tokens, "cost_usd": cost, "cost_source": "local"})
        return cost

    def add_cache_hit(self, tokens: int) -> None:
        """Record reused tokens without charging provider usage."""
        self.tokens_cached += tokens
        self.breakdown.append(
            {"kind": "cache_hit", "tokens_cached": tokens, "cost_usd": 0.0}
        )

    def snapshot_tokens(self) -> dict[str, int]:
        return {"in": self.tokens_in, "out": self.tokens_out, "cached": self.tokens_cached}

    def merge(self, other: CostMeter) -> None:
        self.tokens_in += other.tokens_in
        self.tokens_out += other.tokens_out
        self.tokens_cached += other.tokens_cached
        self.embedding_tokens += other.embedding_tokens
        self.compression_tokens += other.compression_tokens
        self.cost_usd += other.cost_usd
        self.breakdown.extend(other.breakdown)