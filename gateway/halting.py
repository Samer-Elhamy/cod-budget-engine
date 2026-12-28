"""Per-run and per-tenant LLM budget caps."""

from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass, field


@dataclass
class HaltingBudget:
    max_cost_usd_per_run: float
    max_tokens_per_run: int
    max_cost_usd_per_tenant: float
    run_costs: OrderedDict[str, float] = field(default_factory=OrderedDict)
    run_tokens: dict[str, int] = field(default_factory=dict)
    tenant_costs: dict[str, float] = field(default_factory=dict)
    max_tracked_runs: int = 2_048
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def _trim_runs(self) -> None:
        while len(self.run_costs) > self.max_tracked_runs:
            oldest_run_id, _ = self.run_costs.popitem(last=False)
            self.run_tokens.pop(oldest_run_id, None)

    def check(
        self,
        tenant_id: str,
        extra_cost: float,
        extra_tokens: int,
        *,
        run_id: str,
    ) -> None:
        if not run_id:
            raise ValueError("run_id is required for Gateway halting checks.")
        tid = tenant_id or "default"
        with self._lock:
            run_cost = self.run_costs.get(run_id, 0.0)
            run_tokens = self.run_tokens.get(run_id, 0)
            if run_cost + extra_cost > self.max_cost_usd_per_run:
                raise RuntimeError("Gateway halting: per-run cost cap exceeded")
            if run_tokens + extra_tokens > self.max_tokens_per_run:
                raise RuntimeError("Gateway halting: per-run token cap exceeded")
            if self.tenant_costs.get(tid, 0.0) + extra_cost > self.max_cost_usd_per_tenant:
                raise RuntimeError("Gateway halting: per-tenant cost cap exceeded")

    def record(
        self,
        tenant_id: str,
        cost: float,
        tokens: int,
        *,
        run_id: str,
    ) -> None:
        if not run_id:
            raise ValueError("run_id is required for Gateway usage records.")
        tid = tenant_id or "default"
        with self._lock:
            self.run_costs[run_id] = self.run_costs.get(run_id, 0.0) + cost
            self.run_costs.move_to_end(run_id)
            self.run_tokens[run_id] = self.run_tokens.get(run_id, 0) + tokens
            self.tenant_costs[tid] = self.tenant_costs.get(tid, 0.0) + cost
            self._trim_runs()
