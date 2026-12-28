import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from gateway.client import CompletionRequest, Gateway
from gateway.config import GatewayConfig
from gateway.cache_keys import PromptCache, exact_cache_key, normalize_prompt
from gateway.replay import ReplayStore
from gateway.cascade import ordered_models
from gateway.batching import DedupePool


def test_exact_cache_key_stable():
    msgs = [{"role": "user", "content": "hello"}]
    a = exact_cache_key(msgs, "fake/text-gen", temperature=0.0)
    b = exact_cache_key(msgs, "fake/text-gen", temperature=0.0)
    assert a == b


def test_cache_and_replay_keys_are_tenant_scoped(tmp_path):
    msgs = [{"role": "user", "content": "private business data"}]
    assert exact_cache_key(msgs, "model", tenant_id="tenant-a") != exact_cache_key(
        msgs, "model", tenant_id="tenant-b"
    )
    store = ReplayStore(tmp_path)
    assert store.replay_id(msgs, "model", "tenant-a") != store.replay_id(
        msgs, "model", "tenant-b"
    )


def test_dedupe_does_not_coalesce_different_tenants():
    messages = [{"role": "user", "content": "same prompt"}]
    key_a = exact_cache_key(messages, "model", tenant_id="tenant-a")
    key_b = exact_cache_key(messages, "model", tenant_id="tenant-b")
    assert key_a != key_b

    pool = DedupePool()
    barrier = threading.Barrier(2)

    def run_for(tenant):
        def work():
            barrier.wait(timeout=5)
            return tenant
        key = key_a if tenant == "tenant-a" else key_b
        return pool.run_once(key, work)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(run_for, "tenant-a"),
            executor.submit(run_for, "tenant-b"),
        ]
        assert {future.result(timeout=8) for future in futures} == {"tenant-a", "tenant-b"}


def test_semantic_cache_does_not_cross_tenants():
    cache = PromptCache(semantic_threshold=0.0)
    messages = [{"role": "user", "content": "same prompt"}]
    norm_a = normalize_prompt(messages, "model", tenant_id="tenant-a")
    norm_b = normalize_prompt(messages, "model", tenant_id="tenant-b")
    cache.put("key-a", norm_a, {"content": "tenant A response"}, tenant_id="tenant-a")

    hit, _tokens = cache.get_semantic(norm_b, tenant_id="tenant-b")
    assert hit is None


def test_real_provider_order_excludes_implicit_fake_fallback():
    assert ordered_models(["fake/text-gen", "gpt-4o-mini"], fake_only=False) == ["gpt-4o-mini"]
    assert ordered_models(["gpt-4o-mini"], fake_only=True) == ["fake/text-gen"]


def test_fake_completion_warms_cache():
    os.environ["GATEWAY_FAKE_ONLY"] = "1"
    cfg = GatewayConfig.from_env()
    cfg.fake_only = True
    gw = Gateway(cfg)
    gw.cache._exact.clear()
    msgs = [{"role": "user", "content": "test cold warm"}]
    r1 = gw.complete(CompletionRequest(messages=msgs, tenant_id="t1", skip_voi=True))
    r2 = gw.complete(CompletionRequest(messages=msgs, tenant_id="t1", skip_voi=True))
    assert r1.content
    assert r2.cached is True


def test_voi_skip():
    cfg = GatewayConfig.from_env()
    cfg.fake_only = True
    gw = Gateway(cfg)
    res = gw.complete(
        CompletionRequest(
            messages=[{"role": "user", "content": "profit"}],
            state={"summary": {"profit_week": 100}},
            question="ما هو الربح",
        )
    )
    assert res.skipped is True


def test_replay_mode_deterministic(tmp_path):
    os.environ["GATEWAY_REPLAY_DIR"] = str(tmp_path)
    cfg = GatewayConfig.from_env()
    cfg.fake_only = True
    cfg.replay_mode = False
    cfg.replay_dir = str(tmp_path)
    gw = Gateway(cfg)
    msgs = [{"role": "user", "content": "replay test"}]
    first = gw.complete(CompletionRequest(messages=msgs, skip_voi=True))
    assert first.replay_id
    cfg2 = GatewayConfig.from_env()
    cfg2.fake_only = True
    cfg2.replay_mode = True
    cfg2.replay_dir = str(tmp_path)
    gw2 = Gateway(cfg2)
    second = gw2.complete(CompletionRequest(messages=msgs, skip_voi=True))
    assert second.content == first.content


def test_provider_failure_is_not_replaced_with_fake(monkeypatch):
    def fail(**_kwargs):
        raise OSError("provider unavailable")

    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(completion=fail))
    cfg = GatewayConfig(
        models=["gpt-4o-mini"],
        fake_only=False,
        enable_cache=False,
        enable_semantic_cache=False,
        enable_cascade=False,
        enable_compression=False,
        enable_voi=False,
        enable_ledger=False,
        enable_replay=False,
        enable_halting=False,
        enable_batching=False,
    )
    gw = Gateway(cfg)

    with pytest.raises(RuntimeError, match="LLM provider call failed"):
        gw.complete(
            CompletionRequest(
                messages=[{"role": "user", "content": "test provider failure"}],
                skip_voi=True,
            )
        )


def test_result_cost_is_per_request_not_cumulative(monkeypatch):
    def complete(**_kwargs):
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))],
            usage=SimpleNamespace(prompt_tokens=100, completion_tokens=50),
        )

    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(completion=complete))
    cfg = GatewayConfig(
        models=["gpt-4o-mini"],
        fake_only=False,
        enable_cache=False,
        enable_semantic_cache=False,
        enable_cascade=False,
        enable_compression=False,
        enable_voi=False,
        enable_ledger=False,
        enable_replay=False,
        enable_halting=False,
        enable_batching=False,
    )
    gw = Gateway(cfg)
    req = CompletionRequest(
        messages=[{"role": "user", "content": "cost test"}],
        skip_voi=True,
    )

    first = gw.complete(req)
    second = gw.complete(req)
    expected = (100 * 0.15 + 50 * 0.60) / 1_000_000
    assert first.cost_usd == pytest.approx(expected)
    assert second.cost_usd == pytest.approx(expected)


def test_halting_cost_cap():
    from gateway.client import reset_gateway

    reset_gateway()
    cfg = GatewayConfig.from_env()
    cfg.fake_only = True
    cfg.enable_cache = False
    cfg.max_tokens_per_run = 1
    gw = Gateway(cfg)
    with pytest.raises(RuntimeError, match="token cap"):
        gw.complete(
            CompletionRequest(
                messages=[{"role": "user", "content": "x" * 100}],
                skip_voi=True,
            )
        )


def test_exact_cache_key_preserves_case_sensitive_prompt_content():
    upper = [{"role": "user", "content": "Reference ID: ABC-123"}]
    lower = [{"role": "user", "content": "Reference ID: abc-123"}]
    assert exact_cache_key(upper, "model", tenant_id="t1") != exact_cache_key(
        lower, "model", tenant_id="t1"
    )


def test_replay_identity_includes_temperature():
    store = ReplayStore("tests/fixtures/vcr")
    messages = [{"role": "user", "content": "explain the budget"}]
    assert store.replay_id(messages, "model", "tenant-a", temperature=0.1) != (
        store.replay_id(messages, "model", "tenant-a", temperature=0.9)
    )
    assert store.replay_id(messages, "model", "tenant-a", temperature=0.1) != (
        store.replay_id(messages, "model", "tenant-b", temperature=0.1)
    )


def test_replay_mode_keeps_legacy_default_tenant_fixtures(tmp_path):
    messages = [{"role": "user", "content": "legacy deterministic prompt"}]
    store = ReplayStore(tmp_path)
    legacy_id = store.legacy_replay_id(messages, "fake/text-gen")
    store.save(
        legacy_id,
        {"content": "legacy fixture response", "model": "fake/text-gen", "tokens_cached": 12},
    )
    cfg = GatewayConfig(
        models=["fake/text-gen"],
        fake_only=True,
        replay_mode=True,
        replay_dir=str(tmp_path),
        enable_cache=False,
        enable_semantic_cache=False,
        enable_cascade=False,
        enable_compression=False,
        enable_voi=False,
        enable_ledger=False,
        enable_cost_meter=False,
        enable_replay=True,
        enable_halting=False,
        enable_batching=False,
    )
    result = Gateway(cfg).complete(
        CompletionRequest(messages=messages, tenant_id=None, temperature=0.2, skip_voi=True)
    )
    assert result.content == "legacy fixture response"
    assert result.replay_id == legacy_id
    assert result.mechanisms["replay"] is True


def test_halting_budgets_are_scoped_per_run_and_per_tenant():
    from gateway.halting import HaltingBudget

    budget = HaltingBudget(
        max_cost_usd_per_run=1.0,
        max_tokens_per_run=100,
        max_cost_usd_per_tenant=10.0,
    )
    budget.record("tenant-a", 0.8, 80, run_id="run-a")

    # Another run and tenant must not inherit the first run's global usage.
    budget.check("tenant-b", 0.1, 20, run_id="run-b")
    budget.check("tenant-a", 0.1, 10, run_id="run-b")

    with pytest.raises(RuntimeError, match="per-run cost cap"):
        budget.check("tenant-a", 0.3, 1, run_id="run-a")
    with pytest.raises(RuntimeError, match="per-run token cap"):
        budget.check("tenant-a", 0.1, 30, run_id="run-a")
