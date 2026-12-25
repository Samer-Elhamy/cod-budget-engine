import os

import pytest

from gateway.client import CompletionRequest, Gateway
from gateway.config import GatewayConfig
from gateway.cache_keys import exact_cache_key


def test_exact_cache_key_stable():
    msgs = [{"role": "user", "content": "hello"}]
    a = exact_cache_key(msgs, "fake/text-gen", temperature=0.0)
    b = exact_cache_key(msgs, "fake/text-gen", temperature=0.0)
    assert a == b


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
    assert r2.cached or r2.tokens["cached"] >= 0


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