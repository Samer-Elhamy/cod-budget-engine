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

from gateway.client import CompletionRequest, Gateway, reset_gateway  # noqa: E402
from gateway.config import GatewayConfig  # noqa: E402

# Diagnosis-like prompts (aligned with agents/eval_diagnosis fixtures)
DIAG_PROMPTS: list[dict] = [
    {
        "question": "لماذا انخفض الربح هذا الأسبوع؟ تشخيص cause",
        "state": {
            "summary": {
                "profit_week": 800,
                "profit_prev": 1500,
                "reject_rate": 0.42,
                "roas": 1.8,
            }
        },
    },
    {
        "question": "ليه الربح وقع؟ تشخيص",
        "state": {
            "summary": {
                "profit_week": 600,
                "profit_prev": 2000,
                "reject_rate": 0.22,
                "roas": 1.05,
            }
        },
    },
    {
        "question": "ما سبب ضعف الأداء؟ cause analysis",
        "state": {
            "summary": {
                "profit_week": 1200,
                "profit_prev": 2100,
                "reject_rate": 0.28,
                "roas": 1.15,
            }
        },
    },
    {
        "question": "تشخيص انخفاض الربح",
        "state": {
            "summary": {
                "profit_week": 900,
                "profit_prev": 1100,
                "reject_rate": 0.18,
                "roas": 1.1,
            }
        },
    },
    {
        "question": "لماذا الكاش تحت الضغط؟ تشخيص cause",
        "state": {
            "summary": {
                "profit_week": 1500,
                "profit_prev": 1600,
                "reject_rate": 0.2,
                "roas": 2.0,
                "cash_collected": -500,
            }
        },
    },
]


def _single_call_bench(cfg: GatewayConfig) -> dict:
    cold_gw = Gateway(cfg)
    cold_gw.cache._exact.clear()
    cold_gw.cache._semantic.clear()
    sample = [
        {"role": "system", "content": "أنت محلل إعلانات COD. الأرقام من الأدوات فقط."},
        {"role": "user", "content": DIAG_PROMPTS[0]["question"]},
    ]
    r_cold = cold_gw.complete(CompletionRequest(messages=sample, tenant_id="bench", skip_voi=True))
    cost_cold = r_cold.cost_usd
    tok_cold = r_cold.tokens["in"] + r_cold.tokens["out"]
    warm_gw = Gateway(cfg)
    warm_gw.complete(CompletionRequest(messages=sample, tenant_id="bench", skip_voi=True))
    r_warm = warm_gw.complete(CompletionRequest(messages=sample, tenant_id="bench", skip_voi=True))
    cost_warm = r_warm.cost_usd
    tok_warm = r_warm.tokens["in"] + r_warm.tokens["out"]
    savings_pct = 100.0 * (1 - (cost_warm / cost_cold)) if cost_cold else 0.0
    return {
        "cold": {"cost_usd": cost_cold, "tokens": tok_cold, "cached": r_cold.cached},
        "warm": {"cost_usd": cost_warm, "tokens": tok_warm, "cached": r_warm.cached},
        "savings_pct_cost": round(savings_pct, 2),
        "warm_cache_hit": r_warm.cached,
        "representative": False,
        "note": "Single raw completion; primary benchmark uses full s-mode team below.",
    }


def _diagnosis_team_bench(cfg: GatewayConfig) -> dict:
    from agents import ask_team

    reset_gateway()
    cold_cost = 0.0
    cold_tok = 0
    cold_calls = 0
    for item in DIAG_PROMPTS:
        d = ask_team(
            item["question"],
            item["state"],
            mode="s",
            tenant_id="bench",
        )
        cold_cost += float(d.get("cost_usd", 0.0))
        cold_tok += d["tokens"]["in"] + d["tokens"]["out"]
        cold_calls += len(d.get("agent_trace", []))

    warm_cost = 0.0
    warm_tok = 0
    warm_cached = 0
    warm_calls = 0
    all_cached = True
    for item in DIAG_PROMPTS:
        d = ask_team(
            item["question"],
            item["state"],
            mode="s",
            tenant_id="bench",
        )
        warm_cost += float(d.get("cost_usd", 0.0))
        warm_tok += d["tokens"]["in"] + d["tokens"]["out"]
        warm_cached += d["tokens"].get("cached", 0)
        warm_calls += len(d.get("agent_trace", []))
        for t in d.get("agent_trace", []):
            if not t.get("cached"):
                all_cached = False

    savings_pct = 100.0 * (1 - (warm_cost / cold_cost)) if cold_cost else 0.0
    return {
        "scenario": "s_mode_diagnosis_prompt_set",
        "n_prompts": len(DIAG_PROMPTS),
        "cold": {
            "cost_usd": round(cold_cost, 12),
            "tokens": cold_tok,
            "llm_calls": cold_calls,
        },
        "warm": {
            "cost_usd": round(warm_cost, 12),
            "tokens": warm_tok,
            "tokens_cached": warm_cached,
            "llm_calls": warm_calls,
            "all_steps_cached": all_cached,
        },
        "savings_pct_cost": round(savings_pct, 2),
        "representative": True,
    }


def run_bench() -> dict:
    cfg = GatewayConfig.from_env()
    cfg.fake_only = True

    results = {
        "provider": "fake/replay (GATEWAY_FAKE_ONLY)",
        "primary": _diagnosis_team_bench(cfg),
        "single_call_reference": _single_call_bench(cfg),
    }
    out = Path(__file__).resolve().parent / "bench_results.json"
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


if __name__ == "__main__":
    print(json.dumps(run_bench(), indent=2))