"""Agent team halting on consensus / token budget."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class TeamHalting:
    max_tokens: int = 8_000
    min_consensus: float = 0.75
    tokens_used: int = 0
    confidence: float = 0.0

    def record_tokens(self, tin: int, tout: int) -> None:
        self.tokens_used += tin + tout

    def should_stop(self) -> bool:
        if self.tokens_used >= self.max_tokens:
            return True
        return self.confidence >= self.min_consensus