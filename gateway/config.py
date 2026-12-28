"""Gateway configuration from environment."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _bool(name: str, default: bool = True) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return float(raw)


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return int(raw)


DEFAULT_MODELS = (
    "gemini/gemini-2.0-flash,"
    "gpt-4o-mini,"
    "deepseek/deepseek-chat,"
    "ollama/qwen2.5"
)


@dataclass
class GatewayConfig:
    models: list[str] = field(default_factory=list)
    enable_cache: bool = True
    enable_semantic_cache: bool = True
    enable_cascade: bool = True
    enable_compression: bool = True
    enable_voi: bool = True
    enable_ledger: bool = True
    enable_cost_meter: bool = True
    enable_replay: bool = True
    enable_halting: bool = True
    enable_batching: bool = True
    replay_mode: bool = False
    fake_only: bool = False
    max_cost_usd_per_run: float = 1.0
    max_tokens_per_run: int = 50_000
    max_cost_usd_per_tenant: float = 10.0
    ledger_dir: str = "gateway/ledger"
    replay_dir: str = "tests/fixtures/vcr"
    semantic_cache_threshold: float = 0.92

    @classmethod
    def from_env(cls) -> GatewayConfig:
        models_raw = os.environ.get("GATEWAY_MODELS", DEFAULT_MODELS)
        models = [m.strip() for m in models_raw.split(",") if m.strip()]
        mode = os.environ.get("GATEWAY_MODE", "").strip().lower()
        replay = mode == "replay" or _bool("GATEWAY_REPLAY", False)
        has_real_key = any(
            os.environ.get(k)
            for k in (
                "OPENAI_API_KEY",
                "GEMINI_API_KEY",
                "GOOGLE_API_KEY",
                "DEEPSEEK_API_KEY",
                "ANTHROPIC_API_KEY",
            )
        )
        fake_override = _bool("GATEWAY_FAKE_ONLY", False)
        explicit_ollama = bool(os.environ.get("GATEWAY_MODELS")) and any(
            model.startswith("ollama/") for model in models
        )
        if mode == "real":
            if fake_override:
                raise RuntimeError("GATEWAY_MODE=real conflicts with GATEWAY_FAKE_ONLY=1")
            if not has_real_key and not explicit_ollama:
                raise RuntimeError(
                    "GATEWAY_MODE=real requires a provider API key or an explicitly configured Ollama model"
                )
            fake_only = False
        elif mode == "fake":
            fake_only = True
        else:
            fake_only = fake_override or not has_real_key

        if fake_only and not any(m.startswith("fake/") for m in models):
            models = ["fake/text-gen"] + [m for m in models if not m.startswith("fake/")]
        return cls(
            models=models,
            enable_cache=_bool("GATEWAY_ENABLE_CACHE", True),
            enable_semantic_cache=_bool("GATEWAY_ENABLE_SEMANTIC_CACHE", True),
            enable_cascade=_bool("GATEWAY_ENABLE_CASCADE", True),
            enable_compression=_bool("GATEWAY_ENABLE_COMPRESSION", True),
            enable_voi=_bool("GATEWAY_ENABLE_VOI", True),
            enable_ledger=_bool("GATEWAY_ENABLE_LEDGER", True),
            enable_cost_meter=_bool("GATEWAY_ENABLE_COST_METER", True),
            enable_replay=_bool("GATEWAY_ENABLE_REPLAY", True),
            enable_halting=_bool("GATEWAY_ENABLE_HALTING", True),
            enable_batching=_bool("GATEWAY_ENABLE_BATCHING", True),
            replay_mode=replay,
            fake_only=fake_only,
            max_cost_usd_per_run=_float("GATEWAY_MAX_COST_USD", 1.0),
            max_tokens_per_run=_int("GATEWAY_MAX_TOKENS", 50_000),
            max_cost_usd_per_tenant=_float("GATEWAY_MAX_TENANT_COST_USD", 10.0),
            ledger_dir=os.environ.get("GATEWAY_LEDGER_DIR", "gateway/ledger"),
            replay_dir=os.environ.get("GATEWAY_REPLAY_DIR", "tests/fixtures/vcr"),
            semantic_cache_threshold=_float("GATEWAY_SEMANTIC_THRESHOLD", 0.92),
        )
