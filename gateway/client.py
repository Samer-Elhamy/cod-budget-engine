"""Main gateway client wiring all nine mechanisms."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable

from gateway import batching, cascade, compression, voi_gate
from gateway.cache_keys import PromptCache, exact_cache_key, normalize_prompt
from gateway.config import GatewayConfig
from gateway.cost_meter import CostMeter
from gateway.fake_provider import fake_completion
from gateway.halting import HaltingBudget
from gateway.ledger import Ledger
from gateway.replay import ReplayStore

_GLOBAL_CACHE = PromptCache()
_GLOBAL_DEDUPE = batching.DedupePool()
_GLOBAL_INSTANCE: Gateway | None = None


@dataclass
class CompletionRequest:
    messages: list[dict[str, Any]]
    tenant_id: str | None = None
    run_id: str | None = None
    model: str | None = None
    temperature: float = 0.2
    validate_response: Callable[[dict[str, Any]], bool] | None = None
    state: dict[str, Any] | None = None
    question: str | None = None
    skip_voi: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class CompletionResult:
    content: str
    model: str
    tokens: dict[str, int]
    cost_usd: float
    cached: bool
    replay_id: str
    skipped: bool = False
    mechanisms: dict[str, bool] = field(default_factory=dict)


class Gateway:
    def __init__(self, config: GatewayConfig | None = None) -> None:
        self.config = config or GatewayConfig.from_env()
        self.cache = _GLOBAL_CACHE
        self.meter = CostMeter()
        self.ledger = Ledger(self.config.ledger_dir) if self.config.enable_ledger else None
        self.replay = ReplayStore(self.config.replay_dir)
        self.halting = HaltingBudget(
            self.config.max_cost_usd_per_run,
            self.config.max_tokens_per_run,
            self.config.max_cost_usd_per_tenant,
        )
        self.cache.semantic_threshold = self.config.semantic_cache_threshold

    def _validate_default(self, result: dict[str, Any]) -> bool:
        content = result.get("content", "")
        if not content:
            return False
        return True

    def _call_litellm(self, model: str, messages: list[dict[str, Any]], temperature: float) -> dict[str, Any]:
        if model.startswith("fake/"):
            return fake_completion(messages, model=model)
        try:
            import litellm

            resp = litellm.completion(
                model=model,
                messages=messages,
                temperature=temperature,
            )
            choice = resp.choices[0].message.content or ""
            usage = getattr(resp, "usage", None)
            ti = getattr(usage, "prompt_tokens", 0) or 0
            to = getattr(usage, "completion_tokens", 0) or 0
            return {
                "content": choice,
                "model": model,
                "tokens_in": ti,
                "tokens_out": to,
                "tokens_cached": 0,
                "cached": False,
            }
        except Exception as exc:
            raise RuntimeError(f"LLM provider call failed for model {model}: {exc}") from exc

    def complete(self, req: CompletionRequest) -> CompletionResult:
        cfg = self.config
        mechanisms: dict[str, bool] = {}
        tenant = req.tenant_id
        run_id = req.run_id or self.replay.new_run_id()
        request_cost_usd = 0.0

        if cfg.enable_voi and not req.skip_voi:
            conf = voi_gate.estimate_d0_confidence(req.state)
            if voi_gate.should_skip_llm(req.question or "", req.state, conf):
                mechanisms["voi_skip"] = True
                return CompletionResult(
                    content="",
                    model="none",
                    tokens={"in": 0, "out": 0, "cached": 0},
                    cost_usd=0.0,
                    cached=False,
                    replay_id="",
                    skipped=True,
                    mechanisms=mechanisms,
                )

        messages = req.messages
        if cfg.enable_compression:
            messages, comp_tokens = compression.compress_messages(messages)
            if comp_tokens:
                request_cost_usd += self.meter.add_compression(comp_tokens)
                mechanisms["compression"] = True

        available_models = cascade.ordered_models(cfg.models, cfg.fake_only)
        if cfg.fake_only:
            model = "fake/text-gen"
        elif req.model:
            model = req.model
        elif available_models:
            model = available_models[0]
        else:
            raise RuntimeError("No provider model is configured for this gateway mode")
        norm = normalize_prompt(messages, model, tenant_id=tenant, temperature=req.temperature)
        exact_key = exact_cache_key(messages, model, tenant_id=tenant, temperature=req.temperature)
        replay_id = self.replay.replay_id(
            messages, model, tenant_id=tenant, temperature=req.temperature
        )

        if cfg.replay_mode:
            recorded = self.replay.load(replay_id)
            # Preserve pre-v2 default-tenant fixtures, but never fall back across
            # tenant boundaries or across non-default sampling temperatures.
            if not recorded and abs(req.temperature - 0.2) < 1e-12:
                legacy_id = self.replay.legacy_replay_id(
                    messages, model, tenant_id=tenant
                )
                recorded = self.replay.load(legacy_id)
                if recorded:
                    replay_id = legacy_id
            if recorded:
                mechanisms["replay"] = True
                self.meter.add_cache_hit(recorded.get("tokens_cached", 0))
                return CompletionResult(
                    content=recorded["content"],
                    model=recorded.get("model", model),
                    tokens={"in": 0, "out": 0, "cached": recorded.get("tokens_cached", 0)},
                    cost_usd=request_cost_usd,
                    cached=True,
                    replay_id=replay_id,
                    mechanisms=mechanisms,
                )
            raise RuntimeError(f"No replay fixture found for request {replay_id}")

        def _do_call() -> CompletionResult:
            nonlocal model, request_cost_usd
            validate_fn = req.validate_response or self._validate_default

            if cfg.enable_cache:
                hit = self.cache.get_exact(exact_key)
                if hit:
                    mechanisms["cache_exact"] = True
                    cached_tokens = hit.get("tokens_in", 0) + hit.get("tokens_out", 0)
                    self.meter.add_cache_hit(cached_tokens)
                    return CompletionResult(
                        content=hit["content"],
                        model=model,
                        tokens={"in": 0, "out": 0, "cached": hit.get("tokens_in", 0) + hit.get("tokens_out", 0)},
                        cost_usd=request_cost_usd,
                        cached=True,
                        replay_id=replay_id,
                        mechanisms=mechanisms,
                    )
                if cfg.enable_semantic_cache:
                    sem_hit, emb_tokens = self.cache.get_semantic(norm, tenant_id=tenant)
                    request_cost_usd += self.meter.add_embeddings(emb_tokens)
                    if sem_hit:
                        mechanisms["cache_semantic"] = True
                        cached_tok = sem_hit.get("tokens_in", 0) + sem_hit.get("tokens_out", 0)
                        self.meter.add_cache_hit(cached_tok)
                        return CompletionResult(
                            content=sem_hit["content"],
                            model=model,
                            tokens={"in": 0, "out": 0, "cached": cached_tok},
                            cost_usd=request_cost_usd,
                            cached=True,
                            replay_id=replay_id,
                            mechanisms=mechanisms,
                        )

            models = cascade.ordered_models(cfg.models, cfg.fake_only)
            if req.model and not cfg.fake_only:
                models = [req.model] + [m for m in models if m != req.model]

            def call_one(m: str) -> dict[str, Any]:
                if cfg.enable_halting:
                    self.halting.check(tenant or "default", 0.0001, 100, run_id=run_id)
                return self._call_litellm(m, messages, req.temperature)

            if cfg.enable_cascade and len(models) > 1:
                mechanisms["cascade"] = True
                raw = cascade.cascade_complete(models, call_one, validate_fn)
                model = raw.get("model_used", model)
            else:
                raw = call_one(model)

            if cfg.enable_cost_meter:
                mechanisms["cost_meter"] = True
                request_cost_usd += self.meter.add_llm(
                    model,
                    raw.get("tokens_in", 0),
                    raw.get("tokens_out", 0),
                    raw.get("tokens_cached", 0),
                )

            if cfg.enable_halting:
                tok = raw.get("tokens_in", 0) + raw.get("tokens_out", 0)
                self.halting.record(tenant or "default", request_cost_usd, tok, run_id=run_id)

            payload = {
                "content": raw["content"],
                "model": model,
                "tokens_in": raw.get("tokens_in", 0),
                "tokens_out": raw.get("tokens_out", 0),
            }
            if cfg.enable_cache:
                self.cache.put(exact_key, norm, payload, tenant_id=tenant)

            if cfg.enable_replay and not cfg.replay_mode:
                self.replay.save(
                    replay_id,
                    {
                        **payload,
                        "tokens_cached": raw.get("tokens_in", 0) + raw.get("tokens_out", 0),
                    },
                )
                mechanisms["record"] = True

            if self.ledger and cfg.enable_ledger:
                self.ledger.append(
                    tenant or "default",
                    {
                        "replay_id": replay_id,
                        "model": model,
                        "tokens": payload,
                        "cost_usd": request_cost_usd,
                    },
                )
                mechanisms["ledger"] = True

            return CompletionResult(
                content=raw["content"],
                model=model,
                tokens={
                    "in": raw.get("tokens_in", 0),
                    "out": raw.get("tokens_out", 0),
                    "cached": raw.get("tokens_cached", 0),
                },
                cost_usd=request_cost_usd,
                cached=bool(raw.get("cached")),
                replay_id=replay_id,
                mechanisms=mechanisms,
            )

        if cfg.enable_batching:
            mechanisms["batching"] = True
            return _GLOBAL_DEDUPE.run_once(exact_key, _do_call)
        return _do_call()


def get_gateway() -> Gateway:
    global _GLOBAL_INSTANCE
    if _GLOBAL_INSTANCE is None:
        _GLOBAL_INSTANCE = Gateway()
    return _GLOBAL_INSTANCE


def reset_gateway() -> None:
    """Reset process-global gateway (tests)."""
    global _GLOBAL_INSTANCE
    _GLOBAL_INSTANCE = None
    _GLOBAL_CACHE._exact.clear()
    _GLOBAL_CACHE._semantic.clear()
    _GLOBAL_DEDUPE._inflight.clear()


def complete(
    messages: list[dict[str, Any]],
    tenant_id: str | None = None,
    **kwargs: Any,
) -> CompletionResult:
    return get_gateway().complete(CompletionRequest(messages=messages, tenant_id=tenant_id, **kwargs))


def parse_json_content(content: str) -> dict[str, Any] | list[Any] | None:
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        start = content.find("{")
        end = content.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(content[start : end + 1])
            except json.JSONDecodeError:
                return None
        return None