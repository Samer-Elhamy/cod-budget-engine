"""Benchmark gateway savings: cold vs warm cache."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("GATEWAY_FAKE_ONLY", "1")

from gateway.client import CompletionRequest, Gateway  # noqa: E402
from gateway.config import GatewayConfig  # noqa: E402


def _sample_messages() -> list[dict]:
    return [
        {"role": "system", "content": "أنت محلل إعلانات COD. الأرقام من الأدوات فقط."},
        {"role": "user", "content": "لماذا انخفض الربح هذا الأسبوع؟ تشخيص cause"},
    ]


def run_bench() -> dict:
    cfg = GatewayConfig.from_env()
    cfg.fake_only = True
    sample = _sample_messages()

    cold_gw = Gateway(cfg)
    cold_gw.cache._exact.clear()
    cold_gw.cache._semantic.clear()
    r_cold = cold_gw.complete(CompletionRequest(messages=sample, tenant_id="bench", skip_voi=True))
    cost_cold = r_cold.cost_usd
    tok_cold = r_cold.tokens["in"] + r_cold.tokens["out"]

    warm_gw = Gateway(cfg)
    warm_gw.complete(CompletionRequest(messages=sample, tenant_id="bench", skip_voi=True))
    r_warm = warm_gw.complete(CompletionRequest(messages=sample, tenant_id="bench", skip_voi=True))
    cost_warm = r_warm.cost_usd
    tok_warm = r_warm.tokens["in"] + r_warm.tokens["out"]
    savings_pct = 100.0 * (1 - (cost_warm / cost_cold)) if cost_cold else 0.0

    results = {
        "cold": {"cost_usd": cost_cold, "tokens": tok_cold, "cached": r_cold.cached},
        "warm": {"cost_usd": cost_warm, "tokens": tok_warm, "cached": r_warm.cached},
        "savings_pct_cost": round(savings_pct, 2),
        "warm_cache_hit": r_warm.cached,
    }
    out = Path(__file__).resolve().parent / "bench_results.json"
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


if __name__ == "__main__":
    print(json.dumps(run_bench(), indent=2))