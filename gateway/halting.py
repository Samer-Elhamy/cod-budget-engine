"""Per-run and per-tenant budget caps."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class HaltingBudget:
    max_cost_usd_per_run: float
    max_tokens_per_run: int
    max_cost_usd_per_tenant: float
    run_cost: float = 0.0
    run_tokens: int = 0
    tenant_costs: dict[str, float] = field(default_factory=dict)

    def check(self, tenant_id: str, extra_cost: float, extra_tokens: int) -> None:
        if self.run_cost + extra_cost > self.max_cost_usd_per_run:
            raise RuntimeError("Gateway halting: per-run cost cap exceeded")
        if self.run_tokens + extra_tokens > self.max_tokens_per_run:
            raise RuntimeError("Gateway halting: per-run token cap exceeded")
        tid = tenant_id or "default"
        if self.tenant_costs.get(tid, 0.0) + extra_cost > self.max_cost_usd_per_tenant:
            raise RuntimeError("Gateway halting: per-tenant cost cap exceeded")

    def record(self, tenant_id: str, cost: float, tokens: int) -> None:
        self.run_cost += cost
        self.run_tokens += tokens
        tid = tenant_id or "default"
        self.tenant_costs[tid] = self.tenant_costs.get(tid, 0.0) + cost