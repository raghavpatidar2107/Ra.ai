#!/usr/bin/env python3
"""Ra.ai async 10-provider failover router with self-healing model fallback."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import ra_common
from ra_common import (
    HANDOFF_DEFAULT,
    REPO_ROOT,
    HttpResponse,
    RaConfigError,
    RaProviderError,
    RaTimeoutError,
    RetryPolicy,
    detect_host_ram_gib,
    estimate_tokens,
    get_logger,
    http_request_async,
    load_env_with_defaults,
    read_handoff_async,
    read_json_async,
    read_text_async,
    retry_async,
    write_handoff_async,
    write_json_atomic_async,
)

LOGGER = get_logger("ra.router")
RETRYABLE_STATUSES: frozenset[int] = frozenset({408, 429, 500, 502, 503, 504})
AUTH_STATUSES: frozenset[int] = frozenset({401, 403})
QUOTA_STATUSES: frozenset[int] = frozenset({402, 429})
RETIRED_MODEL_STATUSES: frozenset[int] = frozenset({404, 410})

DEFAULT_MAX_PROVIDERS = 5
DEFAULT_MAX_TOKENS = 4096
DEFAULT_TIMEOUT = 35.0
MAX_PARALLEL_HELPERS = 4
MIN_REASONING_PARALLEL_TOKENS = 256
THINKING_MODES: tuple[str, ...] = ("auto", "off", "low", "medium", "high")
DEFAULT_THINKING_MODE = "auto"
REASONING_PARAM_KEYS: frozenset[str] = frozenset(
    {"chat_template_kwargs", "reasoning", "reasoning_effort"}
)
COOLDOWN_AUTH_SECS = 1800.0
COOLDOWN_QUOTA_SECS = 300.0
COOLDOWN_TRANSIENT_SECS = 120.0
COOLDOWN_RETIRED_MODEL_SECS = 86400.0
DEFAULT_HEALTH_PATH = REPO_ROOT / ".ra" / "provider_health.json"
DEFAULT_CACHE_PATH = REPO_ROOT / ".ra" / "router_cache.json"
DEFAULT_METRICS_PATH = REPO_ROOT / ".ra" / "metrics.json"
DEFAULT_CACHE_TTL_SECS = 3600.0
MAX_CACHE_ENTRIES = 64


def _resolve_thinking_mode(
    mode: str,
    *,
    is_parallel: bool = False,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> str:
    """Resolve thinking mode; auto -> off for parallel tasks or max_tokens <= 512."""
    clean = (mode or DEFAULT_THINKING_MODE).strip().lower()
    if clean not in {"auto", "off", "low", "medium", "high", "default"}:
        raise RaConfigError(
            f"Invalid thinking mode '{mode}': expected one of {', '.join(THINKING_MODES)}"
        )
    if clean == "auto":
        return "off" if (is_parallel or max_tokens <= 512) else "default"
    return clean


def _build_reasoning_params(provider: str, model: str, mode: str) -> dict[str, Any]:
    """Map unified thinking mode to provider-specific request payload parameters."""
    clean_mode = (mode or "default").strip().lower()
    if clean_mode == "default":
        return {}
    prov = provider.strip().lower()
    mod = model.strip().lower()
    if prov == "nvidia":
        if clean_mode == "off":
            return {"chat_template_kwargs": {"enable_thinking": False}}
        if clean_mode == "low":
            return {"chat_template_kwargs": {"enable_thinking": True, "low_effort": True}}
        if clean_mode in {"medium", "high"}:
            return {"chat_template_kwargs": {"enable_thinking": True}}
        return {}
    effort = "none" if clean_mode == "off" else clean_mode
    if effort not in {"none", "low", "medium", "high"}:
        return {}
    if prov == "openrouter":
        return {"reasoning": {"effort": effort}}
    if prov in {"groq", "cerebras", "google", "ollama"}:
        forbids_disable = any(tok in mod for tok in ("gemini-3", "gemini-4", "gpt-oss"))
        if effort == "none" and forbids_disable:
            effort = "low"
        return {"reasoning_effort": effort}
    return {}

SKIP_DISCOVERY_SUBSTRINGS: tuple[str, ...] = (
    "embed",
    "guard",
    "detector",
    "rerank",
    "clip",
    "translate",
    "calibration",
    "decider",
)


@dataclass(frozen=True, slots=True)
class ProviderSpec:
    """Metadata and defaults for an OpenAI-compatible provider."""

    name: str
    env_key: str
    endpoint: str
    default_model: str
    fallback_models: tuple[str, ...]
    signup_url: str
    models_endpoint: str = ""
    requires_free_suffix: bool = False
    extra_env_key: str = ""
    local_only: bool = False
    notes: str = ""


def select_ollama_model_for_ram(ram_gib: float) -> str:
    """Auto-select a local Ollama model based on detected host RAM."""
    if ram_gib <= 8.0:
        return "lfm3:1.7b"
    if ram_gib <= 16.0:
        return "gpt-oss:20b"
    return "qwen3-coder:30b"


PROVIDERS: dict[str, ProviderSpec] = {
    "cerebras": ProviderSpec(
        name="cerebras",
        env_key="CEREBRAS_API_KEY",
        endpoint="https://api.cerebras.ai/v1/chat/completions",
        default_model="gpt-oss-120b",
        fallback_models=("qwen-3.8-27b",),
        signup_url="https://cloud.cerebras.ai/",
        notes="Up to 1M tokens/day free tier on gpt-oss-120b at ultra-high throughput.",
    ),
    "nvidia": ProviderSpec(
        name="nvidia",
        env_key="NVIDIA_API_KEY",
        endpoint="https://integrate.api.nvidia.com/v1/chat/completions",
        models_endpoint="https://integrate.api.nvidia.com/v1/models",
        default_model="nvidia/nemotron-3.5-lightning-30b-a3b",
        fallback_models=(
            "nvidia/nemotron-3.5-super-vl-120b-a12b",
            "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
            "qwen/qwen4-35b-a3b",
        ),
        signup_url="https://build.nvidia.com/settings/api-keys",
        notes="40 RPM developer free tier; live-verified active NVIDIA NIM slugs.",
    ),
    "google": ProviderSpec(
        name="google",
        env_key="GEMINI_API_KEY",
        endpoint="https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        default_model="gemini-3.8-flash",
        fallback_models=("gemini-3.5-flash-lite", "gemma-4-31b-it"),
        signup_url="https://aistudio.google.com/apikey",
        notes="Frontier multimodal reasoning with generous per-project free tier.",
    ),
    "groq": ProviderSpec(
        name="groq",
        env_key="GROQ_API_KEY",
        endpoint="https://api.groq.com/openai/v1/chat/completions",
        default_model="openai/gpt-oss-120b",
        fallback_models=("qwen/qwen3.8-27b", "openai/gpt-oss-20b"),
        signup_url="https://console.groq.com/keys",
        notes="10 RPM / 100 RPD / 200K TPD free tier.",
    ),
    "mistral": ProviderSpec(
        name="mistral",
        env_key="MISTRAL_API_KEY",
        endpoint="https://api.mistral.ai/v1/chat/completions",
        default_model="mistral-small-latest",
        fallback_models=("mistral-medium-latest",),
        signup_url="https://console.mistral.ai/api-keys",
        notes="Free API tier on La Plateforme.",
    ),
    "openrouter": ProviderSpec(
        name="openrouter",
        env_key="OPENROUTER_API_KEY",
        endpoint="https://openrouter.ai/api/v1/chat/completions",
        models_endpoint="https://openrouter.ai/api/v1/models",
        default_model="openrouter/free",
        fallback_models=(
            "google/gemma-4-31b-it:free",
            "nvidia/nemotron-3.5-lightning:free",
            "nvidia/nemotron-3.5-super-vl:free",
        ),
        signup_url="https://openrouter.ai/keys",
        requires_free_suffix=True,
        notes="20 RPM / 50 RPD; openrouter/free or ':free' suffix strictly enforced.",
    ),
    "sambanova": ProviderSpec(
        name="sambanova",
        env_key="SAMBANOVA_API_KEY",
        endpoint="https://api.sambanova.ai/v1/chat/completions",
        default_model="gpt-oss-120b",
        fallback_models=("Meta-Llama-3.3-70B-Instruct", "gemma-4-31B-it"),
        signup_url="https://cloud.sambanova.ai/apis",
        notes="20 RPM / 20 RPD / 200K TPD free tier.",
    ),
    "cloudflare": ProviderSpec(
        name="cloudflare",
        env_key="CLOUDFLARE_API_TOKEN",
        endpoint="https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1/chat/completions",
        default_model="@cf/deepseek-ai/deepseek-v4.1-flash-1214",
        fallback_models=(
            "@cf/openai/gpt-oss-120b",
            "@cf/meta/llama-4-scout-17b-16e-instruct",
        ),
        signup_url="https://dash.cloudflare.com/",
        extra_env_key="CLOUDFLARE_ACCOUNT_ID",
        notes="10,000 Neurons/day free Workers AI quota.",
    ),
    "zai": ProviderSpec(
        name="zai",
        env_key="ZAI_API_KEY",
        endpoint="https://api.z.ai/api/paas/v4/chat/completions",
        default_model="glm-4.5-flash",
        fallback_models=("glm-4-flash",),
        signup_url="https://open.bigmodel.cn/",
        notes="Optional OpenAI-compatible backup slot.",
    ),
    "ollama": ProviderSpec(
        name="ollama",
        env_key="OLLAMA_HOST",
        endpoint="http://127.0.0.1:11434/v1/chat/completions",
        default_model="gpt-oss:20b",
        fallback_models=("lfm3:1.7b", "qwen3-coder:30b"),
        signup_url="https://ollama.com/download",
        local_only=True,
        notes="Local offline fallback; auto-skipped when unreachable.",
    ),
}


def catalog_provider_names(*, include_local: bool = True) -> list[str]:
    """Return provider names in catalog order (cloud first, local Ollama last)."""
    names = [p.name for p in PROVIDERS.values() if not p.local_only]
    if include_local and "ollama" in PROVIDERS:
        names.append("ollama")
    return names


DEFAULT_ORDER: tuple[str, ...] = tuple(catalog_provider_names(include_local=True))


def _is_allowed_free_model(model: str) -> bool:
    return model == "openrouter/free" or model.endswith(":free")


def _endpoint_for(spec: ProviderSpec, env: dict[str, str]) -> str:
    if spec.name == "cloudflare":
        account_id = env.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
        if not account_id:
            raise RaConfigError("CLOUDFLARE_ACCOUNT_ID is required for cloudflare provider")
        return spec.endpoint.format(account_id=account_id)
    if spec.name == "ollama":
        host = env.get("OLLAMA_HOST", "").strip() or "http://127.0.0.1:11434"
        return host.rstrip("/") + "/v1/chat/completions"
    return spec.endpoint


def _model_for(spec: ProviderSpec, env: dict[str, str], override: str | None) -> str:
    if override:
        model = override.strip()
    else:
        env_model = env.get(f"RA_MODEL_{spec.name.upper()}", "").strip()
        if env_model:
            model = env_model
        elif spec.name == "ollama":
            model = select_ollama_model_for_ram(detect_host_ram_gib())
        else:
            model = spec.default_model
    if spec.requires_free_suffix and not _is_allowed_free_model(model):
        raise RaConfigError(
            f"OpenRouter model '{model}' rejected: 'openrouter/free' or ':free' suffix required"
        )
    return model


def _is_provider_configured(spec: ProviderSpec, env: dict[str, str]) -> bool:
    if spec.local_only:
        return bool(env.get(spec.env_key, "").strip())
    if not env.get(spec.env_key, "").strip():
        return False
    return not (spec.extra_env_key and not env.get(spec.extra_env_key, "").strip())


def _parse_retry_after(headers: dict[str, str]) -> float | None:
    raw = headers.get("retry-after", "").strip()
    if not raw:
        return None
    try:
        val = float(raw)
    except ValueError:
        return None
    return max(0.0, min(val, 3600.0))


def classify_failure(exc: BaseException) -> tuple[str, float]:
    """Classify a provider/model error into (category, cooldown_seconds)."""
    if isinstance(exc, RaProviderError):
        if exc.status_code in RETIRED_MODEL_STATUSES or exc.category == "model_retired":
            return "model_retired", COOLDOWN_RETIRED_MODEL_SECS
        if exc.status_code in AUTH_STATUSES or exc.category == "auth_error":
            return "auth_error", COOLDOWN_AUTH_SECS
        if exc.status_code in QUOTA_STATUSES or exc.category == "quota_exhausted":
            delay = exc.retry_after if exc.retry_after is not None else COOLDOWN_QUOTA_SECS
            return "quota_exhausted", delay
        return exc.category or "transient", COOLDOWN_TRANSIENT_SECS
    if isinstance(exc, RaTimeoutError):
        return "timeout", COOLDOWN_TRANSIENT_SECS
    return "transient", COOLDOWN_TRANSIENT_SECS


async def load_health_async(health_path: Path = DEFAULT_HEALTH_PATH) -> dict[str, Any]:
    """Load persistent provider and model cooldown health map."""
    if not health_path.is_file():
        return {}
    try:
        data = await read_json_async(health_path)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


async def record_cooldown_async(
    health_key: str,
    *,
    category: str,
    cooldown_seconds: float,
    reason: str,
    health_path: Path = DEFAULT_HEALTH_PATH,
    now_ts: float | None = None,
) -> dict[str, Any]:
    """Atomically record a provider or provider:model cooldown into provider_health.json."""
    now = now_ts if now_ts is not None else time.time()
    health = await load_health_async(health_path)
    health[health_key] = {
        "category": category,
        "cooldown_until": round(now + max(0.0, cooldown_seconds), 2),
        "reason": ra_common.redact_secrets(reason)[:160],
    }
    await write_json_atomic_async(health_path, health)
    return health


async def clear_provider_health_async(
    health_key: str | None = None,
    *,
    health_path: Path = DEFAULT_HEALTH_PATH,
) -> None:
    """Clear cooldown state for one key or reset the entire health file."""
    if health_key is None:
        await write_json_atomic_async(health_path, {})
        return
    health = await load_health_async(health_path)
    if health_key in health:
        health.pop(health_key, None)
        await write_json_atomic_async(health_path, health)


def _cooldown_remaining(health: dict[str, Any], key: str, now_ts: float) -> float:
    entry = health.get(key)
    if not isinstance(entry, dict):
        return 0.0
    until = float(entry.get("cooldown_until", 0.0) or 0.0)
    return max(0.0, until - now_ts)


def discover_custom_providers(env: dict[str, str]) -> dict[str, ProviderSpec]:
    """Discover custom OpenAI-compatible providers from <PREFIX>_API_KEY + BASE_URL + MODEL."""
    builtin_env_keys = {p.env_key for p in PROVIDERS.values() if not p.local_only}
    custom: dict[str, ProviderSpec] = {}
    for key, raw_val in sorted(env.items()):
        if not raw_val or not str(raw_val).strip():
            continue
        upper = key.strip().upper()
        if upper in builtin_env_keys or upper.startswith("RA_"):
            continue
        prefix = ""
        for suffix in ("_API_KEY", "_API_TOKEN"):
            if upper.endswith(suffix):
                prefix = upper[: -len(suffix)]
                break
        if not prefix:
            continue
        base_url = str(env.get(f"{prefix}_BASE_URL", "")).strip()
        model_id = str(env.get(f"{prefix}_MODEL", "")).strip()
        if not base_url or not model_id:
            continue
        prov_id = prefix.lower()
        if prov_id in PROVIDERS:
            continue
        endpoint = base_url if base_url.endswith("/chat/completions") else (
            base_url.rstrip("/") + "/chat/completions"
        )
        custom[prov_id] = ProviderSpec(
            name=prov_id,
            env_key=key,
            endpoint=endpoint,
            default_model=model_id,
            fallback_models=(),
            signup_url=base_url,
            notes="Custom provider auto-discovered from environment.",
        )
    return custom


def get_all_providers(env: dict[str, str]) -> dict[str, ProviderSpec]:
    """Return built-in providers plus any complete custom providers from env."""
    custom = discover_custom_providers(env)
    return {**PROVIDERS, **custom} if custom else PROVIDERS


def _load_provider_config(
    env: dict[str, str],
    config_data: dict[str, Any] | None = None,
) -> tuple[list[str], int]:
    all_providers = get_all_providers(env)
    cfg = config_data or {}
    order_raw = env.get("RA_PROVIDER_ORDER", "").strip()
    if order_raw:
        order = [p.strip().lower() for p in order_raw.split(",") if p.strip()]
    elif isinstance(cfg.get("provider_order"), list) and cfg["provider_order"]:
        order = [str(p).strip().lower() for p in cfg["provider_order"] if str(p).strip()]
    else:
        order = list(all_providers.keys())

    max_raw = env.get("RA_MAX_PROVIDERS", "").strip()
    if max_raw.isdigit() and int(max_raw) > 0:
        max_providers = int(max_raw)
    elif isinstance(cfg.get("max_providers"), int) and cfg["max_providers"] > 0:
        max_providers = int(cfg["max_providers"])
    else:
        max_providers = DEFAULT_MAX_PROVIDERS

    dedup: list[str] = []
    for name in order:
        if name in all_providers and name not in dedup:
            dedup.append(name)
    for name in all_providers:
        if name not in dedup:
            dedup.append(name)
    return dedup, max_providers


def resolve_candidate_providers(
    env: dict[str, str],
    *,
    requested: str | None = None,
    config_data: dict[str, Any] | None = None,
    health: dict[str, Any] | None = None,
    now_ts: float | None = None,
) -> list[str]:
    """Return ordered active providers capped at RA_MAX_PROVIDERS, skipping cooled-down keys."""
    all_providers = get_all_providers(env)
    if requested:
        req = requested.strip().lower()
        if req not in all_providers:
            raise RaConfigError(f"Unknown provider '{req}'")
        return [req]

    order, max_providers = _load_provider_config(env, config_data)
    configured = [
        name
        for name in order
        if _is_provider_configured(all_providers[name], env) and not all_providers[name].local_only
    ][:max_providers]

    if not health or not configured:
        return configured

    now = now_ts if now_ts is not None else time.time()
    healthy = [n for n in configured if _cooldown_remaining(health, n, now) <= 0.0]
    cooling = sorted(
        (n for n in configured if _cooldown_remaining(health, n, now) > 0.0),
        key=lambda n: _cooldown_remaining(health, n, now),
    )
    return [*healthy, *cooling]


def candidate_models_for_provider(
    spec: ProviderSpec,
    env: dict[str, str],
    *,
    model_override: str | None = None,
    health: dict[str, Any] | None = None,
    now_ts: float | None = None,
) -> list[str]:
    """Return ordered models for a provider, skipping 24h-retired provider:model entries."""
    primary = _model_for(spec, env, model_override)
    if model_override:
        return [primary]
    raw_list: list[str] = [primary]
    for fb in spec.fallback_models:
        if fb not in raw_list:
            raw_list.append(fb)
    if not health:
        return raw_list
    now = now_ts if now_ts is not None else time.time()
    healthy = [
        m for m in raw_list if _cooldown_remaining(health, f"{spec.name}:{m}", now) <= 0.0
    ]
    return healthy


async def discover_live_models_async(
    spec: ProviderSpec,
    *,
    env: dict[str, str],
    exclude: set[str],
    timeout: float = 8.0,
) -> list[str]:
    """Fetch live /models list for self-healing discovery when pinned slugs are retired."""
    if not spec.models_endpoint:
        return []
    headers: dict[str, str] = {}
    api_key = env.get(spec.env_key, "").strip()
    if api_key and not spec.local_only:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        resp = await http_request_async(
            spec.models_endpoint,
            method="GET",
            headers=headers,
            timeout=timeout,
        )
        if resp.status != 200:
            return []
        payload = json.loads(resp.body)
    except (RaProviderError, RaTimeoutError, json.JSONDecodeError, OSError):
        return []
    items = payload.get("data", []) if isinstance(payload, dict) else []
    discovered: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        mid = str(item.get("id", "")).strip()
        if not mid or mid in exclude:
            continue
        low = mid.lower()
        if any(skip in low for skip in SKIP_DISCOVERY_SUBSTRINGS):
            continue
        if spec.requires_free_suffix and not _is_allowed_free_model(mid):
            continue
        discovered.append(mid)
        if len(discovered) >= 3:
            break
    return discovered


def extract_completion_text(payload: dict[str, Any]) -> tuple[str, bool]:
    """Extract assistant content (fallback reasoning_content) and truncation flag."""
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        return "", False
    first = choices[0]
    if not isinstance(first, dict):
        return "", False
    truncated = first.get("finish_reason") == "length"
    message = first.get("message")
    if not isinstance(message, dict):
        return "", truncated
    content = message.get("content")
    if isinstance(content, str) and content.strip():
        return content.strip(), truncated
    reasoning = message.get("reasoning_content")
    if isinstance(reasoning, str) and reasoning.strip():
        return reasoning.strip(), truncated
    return "", truncated


def _is_retryable_exc(exc: BaseException) -> bool:
    if isinstance(exc, RaTimeoutError):
        return True
    return isinstance(exc, RaProviderError) and exc.retryable


async def call_provider_async(
    spec: ProviderSpec,
    *,
    prompt: str,
    env: dict[str, str],
    system: str = "",
    model_override: str | None = None,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    timeout: float = DEFAULT_TIMEOUT,
    policy: RetryPolicy | None = None,
    thinking: str = DEFAULT_THINKING_MODE,
    is_parallel: bool = False,
) -> dict[str, Any]:
    """Send one chat completion request with retry on transient errors (0 retries on 404/410)."""
    model = _model_for(spec, env, model_override)
    endpoint = _endpoint_for(spec, env)
    api_key = env.get(spec.env_key, "").strip()
    if not spec.local_only and not api_key:
        raise RaConfigError(f"Missing API key env var {spec.env_key} for {spec.name}")

    messages: list[dict[str, str]] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    headers: dict[str, str] = {"Content-Type": "application/json"}
    if not spec.local_only:
        headers["Authorization"] = f"Bearer {api_key}"

    resolved_thinking = _resolve_thinking_mode(
        thinking,
        is_parallel=is_parallel,
        max_tokens=max_tokens,
    )
    reasoning_params = _build_reasoning_params(spec.name, model, resolved_thinking)
    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        **reasoning_params,
    }
    stripped_reasoning = False

    async def _attempt() -> HttpResponse:
        nonlocal stripped_reasoning
        resp = await http_request_async(
            endpoint,
            method="POST",
            headers=headers,
            json_body=body,
            timeout=timeout,
        )
        if resp.status == 400 and reasoning_params and not stripped_reasoning:
            stripped_reasoning = True
            for rkey in REASONING_PARAM_KEYS:
                body.pop(rkey, None)
            LOGGER.warning(
                "HTTP 400 with reasoning params on %s:%s; retrying once without them",
                spec.name,
                model,
            )
            resp = await http_request_async(
                endpoint,
                method="POST",
                headers=headers,
                json_body=body,
                timeout=timeout,
            )
        if resp.status in RETIRED_MODEL_STATUSES:
            raise RaProviderError(
                f"{spec.name} model '{model}' retired/missing (HTTP {resp.status})",
                status_code=resp.status,
                retryable=False,
                category="model_retired",
            )
        if resp.status in AUTH_STATUSES:
            raise RaProviderError(
                f"{spec.name} HTTP {resp.status}",
                status_code=resp.status,
                retryable=False,
                category="auth_error",
            )
        if resp.status in QUOTA_STATUSES:
            retry_after = _parse_retry_after(resp.headers)
            raise RaProviderError(
                f"{spec.name} HTTP {resp.status}",
                status_code=resp.status,
                retryable=resp.status == 429,
                category="quota_exhausted",
                retry_after=retry_after,
            )
        if resp.status in RETRYABLE_STATUSES:
            raise RaProviderError(
                f"{spec.name} HTTP {resp.status}",
                status_code=resp.status,
                retryable=True,
                category="transient",
            )
        if "DEGRADED" in resp.body.upper() and resp.status >= 400:
            raise RaProviderError(
                f"{spec.name} DEGRADED ({resp.status})",
                status_code=resp.status,
                retryable=True,
                category="transient",
            )
        return resp

    resp = await retry_async(
        _attempt,
        policy=policy or RetryPolicy(attempts=2, base_delay=0.2, max_delay=1.0),
        retry_if=_is_retryable_exc,
    )
    if resp.status != 200:
        raise RaProviderError(
            f"{spec.name} returned HTTP {resp.status}",
            status_code=resp.status,
            retryable=False,
            category="transient",
        )
    try:
        payload = json.loads(resp.body)
    except json.JSONDecodeError as exc:
        raise RaProviderError(f"{spec.name} returned invalid JSON", retryable=False) from exc
    if not isinstance(payload, dict):
        raise RaProviderError(f"{spec.name} returned non-object JSON", retryable=False)

    text, truncated = extract_completion_text(payload)
    if not text:
        raise RaProviderError(f"{spec.name} returned empty content", retryable=False)

    return {
        "provider": spec.name,
        "model": str(payload.get("model") or model),
        "text": text,
        "truncated": truncated,
    }


async def _try_provider_models_async(
    spec: ProviderSpec,
    *,
    prompt: str,
    env: dict[str, str],
    system: str,
    model_override: str | None,
    max_tokens: int,
    timeout: float,
    health: dict[str, Any],
    health_path: Path,
    thinking: str = DEFAULT_THINKING_MODE,
    is_parallel: bool = False,
) -> tuple[dict[str, Any] | None, list[str], str, float]:
    """Try healthy models, then live /models discovery if all pinned slugs retired."""
    models = candidate_models_for_provider(spec, env, model_override=model_override, health=health)
    tried: set[str] = set()
    errors: list[str] = []
    all_retired = bool(models)
    last_cat = "transient"
    last_cd = COOLDOWN_TRANSIENT_SECS

    idx = 0
    discovery_done = bool(model_override)
    while True:
        if idx >= len(models):
            if all_retired and not discovery_done and spec.models_endpoint:
                discovery_done = True
                discovered = await discover_live_models_async(
                    spec, env=env, exclude=tried, timeout=min(timeout, 8.0)
                )
                if discovered:
                    models.extend(discovered)
                    all_retired = False
                    continue
            break

        m = models[idx]
        idx += 1
        tried.add(m)
        try:
            res = await call_provider_async(
                spec,
                prompt=prompt,
                env=env,
                system=system,
                model_override=m,
                max_tokens=max_tokens,
                timeout=timeout,
                thinking=thinking,
                is_parallel=is_parallel,
            )
            if spec.name in health:
                await clear_provider_health_async(spec.name, health_path=health_path)
            return res, errors, "", 0.0
        except (RaProviderError, RaTimeoutError, RaConfigError) as exc:
            category, cooldown_s = classify_failure(exc)
            last_cat, last_cd = category, cooldown_s
            errors.append(ra_common.redact_secrets(f"{spec.name}:{m} ({category}): {exc}"))
            if category == "model_retired":
                await record_cooldown_async(
                    f"{spec.name}:{m}",
                    category="model_retired",
                    cooldown_seconds=COOLDOWN_RETIRED_MODEL_SECS,
                    reason=str(exc),
                    health_path=health_path,
                )
                continue
            all_retired = False
            if category in {"auth_error", "quota_exhausted"}:
                break

    return None, errors, last_cat, last_cd


def _cache_key(
    prompt: str,
    system: str,
    provider: str | None,
    model: str | None,
    max_tokens: int,
    thinking: str,
) -> str:
    """Compute a deterministic SHA-256 key for a router request."""
    raw = json.dumps(
        {
            "prompt": prompt,
            "system": system,
            "provider": provider or "",
            "model": model or "",
            "max_tokens": max_tokens,
            "thinking": thinking,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _has_secret(text: str) -> bool:
    return bool(ra_common.SECRET_PAT.search(text))


async def load_cache_async(cache_path: Path = DEFAULT_CACHE_PATH) -> dict[str, Any]:
    """Load persisted router response cache, returning empty dict on missing/corrupt data."""
    if not cache_path.is_file():
        return {}
    try:
        data = await read_json_async(cache_path)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


async def save_cache_entry_async(
    key: str,
    result: dict[str, Any],
    *,
    cache_path: Path = DEFAULT_CACHE_PATH,
    ttl_seconds: float = DEFAULT_CACHE_TTL_SECS,
) -> bool:
    """Persist a non-secret response in the local cache with TTL pruning and bounded size."""
    text = str(result.get("text") or "")
    if not text or _has_secret(text):
        return False
    now = time.time()
    cache = await load_cache_async(cache_path)
    pruned: dict[str, Any] = {}
    for k, entry in cache.items():
        if isinstance(entry, dict) and float(entry.get("expires_at", 0.0)) > now:
            pruned[k] = entry
    pruned[key] = {
        "provider": str(result.get("provider") or ""),
        "model": str(result.get("model") or ""),
        "text": text,
        "truncated": bool(result.get("truncated", False)),
        "cached_at": now,
        "expires_at": now + max(1.0, float(ttl_seconds)),
    }
    if len(pruned) > MAX_CACHE_ENTRIES:
        ordered = sorted(
            pruned.items(),
            key=lambda item: float(item[1].get("cached_at", 0.0)),
            reverse=True,
        )[:MAX_CACHE_ENTRIES]
        pruned = dict(ordered)
    await write_json_atomic_async(cache_path, pruned)
    return True


async def load_metrics_async(metrics_path: Path = DEFAULT_METRICS_PATH) -> dict[str, int]:
    """Load lightweight router efficiency telemetry."""
    defaults = {"cache_hits": 0, "cache_misses": 0, "failovers": 0, "est_tokens_saved": 0}
    if not metrics_path.is_file():
        return defaults
    try:
        data = await read_json_async(metrics_path)
    except (OSError, json.JSONDecodeError):
        return defaults
    if not isinstance(data, dict):
        return defaults
    return {k: int(data.get(k, 0)) for k in defaults}


async def record_metrics_async(
    *,
    cache_hit: bool = False,
    failover: bool = False,
    tokens_saved: int = 0,
    metrics_path: Path = DEFAULT_METRICS_PATH,
) -> dict[str, int]:
    """Update local router efficiency counters atomically."""
    metrics = await load_metrics_async(metrics_path)
    if cache_hit:
        metrics["cache_hits"] += 1
        metrics["est_tokens_saved"] += max(0, int(tokens_saved))
    else:
        metrics["cache_misses"] += 1
    if failover:
        metrics["failovers"] += 1
    await write_json_atomic_async(metrics_path, metrics)
    return metrics


async def route_prompt_async(
    prompt: str,
    *,
    env: dict[str, str] | None = None,
    system: str = "",
    provider: str | None = None,
    model: str | None = None,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    timeout: float = DEFAULT_TIMEOUT,
    config_data: dict[str, Any] | None = None,
    health_path: Path = DEFAULT_HEALTH_PATH,
    thinking: str = DEFAULT_THINKING_MODE,
    is_parallel: bool = False,
    use_cache: bool = True,
    cache_path: Path | None = None,
    metrics_path: Path | None = None,
) -> dict[str, Any]:
    """Try active providers in configured order with caching, model fallback, and self-healing."""
    eff_cache = (
        cache_path
        if cache_path is not None
        else (
            health_path.parent / "router_cache.json"
            if health_path != DEFAULT_HEALTH_PATH
            else DEFAULT_CACHE_PATH
        )
    )
    eff_metrics = (
        metrics_path
        if metrics_path is not None
        else (
            health_path.parent / "metrics.json"
            if health_path != DEFAULT_HEALTH_PATH
            else DEFAULT_METRICS_PATH
        )
    )
    safe_cache = use_cache and not _has_secret(prompt) and not _has_secret(system)
    key = (
        _cache_key(prompt, system, provider, model, max_tokens, thinking)
        if safe_cache
        else ""
    )
    if safe_cache:
        cache = await load_cache_async(eff_cache)
        entry = cache.get(key)
        if isinstance(entry, dict) and float(entry.get("expires_at", 0.0)) > time.time():
            text = str(entry.get("text") or "")
            saved = estimate_tokens(prompt + system + text)
            await record_metrics_async(
                cache_hit=True, tokens_saved=saved, metrics_path=eff_metrics
            )
            return {
                "provider": str(entry.get("provider") or ""),
                "model": str(entry.get("model") or ""),
                "text": text,
                "truncated": bool(entry.get("truncated", False)),
                "cached": True,
            }

    effective_env = env if env is not None else load_env_with_defaults()
    health = await load_health_async(health_path)
    candidates = resolve_candidate_providers(
        effective_env,
        requested=provider,
        config_data=config_data,
        health=health,
    )
    if not candidates:
        raise RaProviderError("No configured providers available. Run scripts/ra_setup.py.")

    all_providers = get_all_providers(effective_env)
    all_errors: list[str] = []
    for failed_providers, name in enumerate(candidates):
        spec = all_providers[name]
        res, errs, last_cat, last_cd = await _try_provider_models_async(
            spec,
            prompt=prompt,
            env=effective_env,
            system=system,
            model_override=model,
            max_tokens=max_tokens,
            timeout=timeout,
            health=health,
            health_path=health_path,
            thinking=thinking,
            is_parallel=is_parallel,
        )
        if res is not None:
            res_out = dict(res)
            res_out["cached"] = False
            if safe_cache:
                await save_cache_entry_async(key, res_out, cache_path=eff_cache)
            await record_metrics_async(
                cache_hit=False,
                failover=failed_providers > 0,
                metrics_path=eff_metrics,
            )
            return res_out
        all_errors.extend(errs)
        await record_cooldown_async(
            name,
            category=last_cat,
            cooldown_seconds=last_cd,
            reason="; ".join(errs) or "all models exhausted",
            health_path=health_path,
        )
        LOGGER.warning("provider failover: %s (%s)", name, last_cat)

    raise RaProviderError("All providers failed: " + "; ".join(all_errors))


async def run_parallel_tasks_async(
    tasks: list[dict[str, Any]],
    *,
    max_workers: int = MAX_PARALLEL_HELPERS,
    env: dict[str, str] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    health_path: Path = DEFAULT_HEALTH_PATH,
    thinking: str = DEFAULT_THINKING_MODE,
    use_cache: bool = True,
    cache_path: Path | None = None,
    metrics_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Run bounded (1..4) independent subtasks concurrently and return compact summaries."""
    if not tasks:
        return []
    bounded = max(1, min(int(max_workers), MAX_PARALLEL_HELPERS))
    if len(tasks) > MAX_PARALLEL_HELPERS:
        LOGGER.warning(
            "parallel helper count %d exceeds cap %d; running bounded batches",
            len(tasks),
            MAX_PARALLEL_HELPERS,
        )
    eff_cache = (
        cache_path
        if cache_path is not None
        else (
            health_path.parent / "router_cache.json"
            if health_path != DEFAULT_HEALTH_PATH
            else DEFAULT_CACHE_PATH
        )
    )
    eff_metrics = (
        metrics_path
        if metrics_path is not None
        else (
            health_path.parent / "metrics.json"
            if health_path != DEFAULT_HEALTH_PATH
            else DEFAULT_METRICS_PATH
        )
    )
    sem = asyncio.Semaphore(bounded)
    effective_env = env if env is not None else load_env_with_defaults()

    async def _worker(idx: int, task: dict[str, Any]) -> dict[str, Any]:
        task_id = str(task.get("id") or f"task-{idx + 1}")
        prompt = str(task.get("prompt") or "").strip()
        system = str(task.get("system") or "")
        if not prompt:
            return {"id": task_id, "ok": False, "summary": "empty prompt"}
        task_thinking = str(task.get("thinking") or thinking)
        task_max_tokens = int(task.get("max_tokens", 1024))
        resolved_thinking = _resolve_thinking_mode(
            task_thinking,
            is_parallel=True,
            max_tokens=task_max_tokens,
        )
        if resolved_thinking != "off" and task_max_tokens < MIN_REASONING_PARALLEL_TOKENS:
            task_max_tokens = MIN_REASONING_PARALLEL_TOKENS
        async with sem:
            try:
                res = await route_prompt_async(
                    prompt,
                    env=effective_env,
                    system=system,
                    max_tokens=task_max_tokens,
                    timeout=timeout,
                    health_path=health_path,
                    thinking=resolved_thinking,
                    is_parallel=True,
                    use_cache=use_cache,
                    cache_path=eff_cache,
                    metrics_path=eff_metrics,
                )
                return {
                    "id": task_id,
                    "ok": True,
                    "provider": res["provider"],
                    "model": res["model"],
                    "summary": str(res["text"])[:400],
                }
            except (RaProviderError, RaTimeoutError, RaConfigError) as exc:
                return {
                    "id": task_id,
                    "ok": False,
                    "summary": ra_common.redact_secrets(str(exc))[:200],
                }

    return list(await asyncio.gather(*(_worker(i, t) for i, t in enumerate(tasks))))


async def probe_provider_async(
    provider_name: str,
    *,
    env: dict[str, str] | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Probe a provider's default and fallback models and return the first healthy one."""
    name = provider_name.strip().lower()
    if name not in PROVIDERS:
        raise RaConfigError(f"Unknown provider '{name}'")
    spec = PROVIDERS[name]
    effective_env = env if env is not None else load_env_with_defaults()
    candidates: list[str] = [spec.default_model, *spec.fallback_models]
    if spec.name == "ollama":
        ram_model = select_ollama_model_for_ram(detect_host_ram_gib())
        candidates = [ram_model, *(m for m in candidates if m != ram_model)]

    errors: list[str] = []
    loop = asyncio.get_running_loop()
    for candidate_model in candidates:
        started = loop.time()
        try:
            res = await call_provider_async(
                spec,
                prompt="Reply with OK",
                env=effective_env,
                model_override=candidate_model,
                max_tokens=512,
                timeout=timeout,
                policy=RetryPolicy(attempts=1, base_delay=0.0, max_delay=0.0, jitter=0.0),
            )
            latency_ms = int((loop.time() - started) * 1000)
            return {
                "provider": name,
                "ok": True,
                "model": res["model"],
                "latency_ms": latency_ms,
                "sample": res["text"][:40],
            }
        except (RaProviderError, RaTimeoutError, RaConfigError) as exc:
            errors.append(f"{candidate_model}: {ra_common.redact_secrets(str(exc))}")

    return {"provider": name, "ok": False, "model": "", "latency_ms": -1, "errors": errors}


def chunk_lines(text: str, lines_per_chunk: int) -> list[str]:
    """Split text into non-empty chunks of at most lines_per_chunk lines."""
    if lines_per_chunk <= 0:
        return [text]
    lines = text.splitlines()
    if not lines:
        return []
    return [
        "\n".join(lines[i : i + lines_per_chunk])
        for i in range(0, len(lines), lines_per_chunk)
    ]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ra.ai async multi-provider LLM router")
    parser.add_argument("--prompt", default="", help="Prompt text to send")
    parser.add_argument("--system", default="", help="Optional system instruction")
    parser.add_argument("--file", default="", help="Read prompt content from a file")
    parser.add_argument("--chunk-lines", type=int, default=0, help="Split file/prompt into chunks")
    parser.add_argument("--provider", default="", help="Force a specific provider")
    parser.add_argument("--model", default="", help="Override model ID")
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    parser.add_argument(
        "--thinking",
        choices=THINKING_MODES,
        default=DEFAULT_THINKING_MODE,
        help="Adaptive thinking/reasoning mode (auto|off|low|medium|high)",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")
    parser.add_argument("--list-providers", action="store_true", help="List all 10 providers")
    parser.add_argument("--probe", default="", help="Probe a provider for fastest working model")
    parser.add_argument("--reset-health", action="store_true", help="Clear provider cooldown state")
    parser.add_argument("--parallel-tasks", default="", help="JSON file of bounded parallel tasks")
    parser.add_argument("--max-workers", type=int, default=MAX_PARALLEL_HELPERS)
    parser.add_argument("--no-cache", action="store_true", help="Bypass local response cache")
    parser.add_argument("--stats", action="store_true", help="Print local efficiency telemetry")
    parser.add_argument(
        "--handoff",
        action="store_true",
        help="Write compact last_router_result summary to .ra/handoff.json",
    )
    return parser


async def _load_config_json() -> dict[str, Any]:
    cfg_path = REPO_ROOT / ".ra" / "config.json"
    if not cfg_path.is_file():
        return {}
    try:
        data = await read_json_async(cfg_path)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


async def _async_main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    env = load_env_with_defaults()
    cfg = await _load_config_json()

    if args.reset_health:
        await clear_provider_health_async()
        print("Cleared provider cooldown health state.")
        return 0

    if args.stats:
        metrics = await load_metrics_async()
        cache = await load_cache_async()
        payload = {**metrics, "cache_entries": len(cache)}
        print(json.dumps(payload, indent=2))
        return 0

    if args.list_providers:
        health = await load_health_async()
        now = time.time()
        rows = []
        for name in catalog_provider_names(include_local=True):
            p = PROVIDERS[name]
            rem = int(_cooldown_remaining(health, name, now))
            rows.append(
                {
                    "name": p.name,
                    "env_key": p.env_key,
                    "default_model": (
                        select_ollama_model_for_ram(detect_host_ram_gib())
                        if p.name == "ollama"
                        else p.default_model
                    ),
                    "configured": _is_provider_configured(p, env),
                    "local_only": p.local_only,
                    "cooldown_s": rem,
                    "signup_url": p.signup_url,
                }
            )
        if args.as_json:
            print(json.dumps(rows, indent=2))
        else:
            for row in rows:
                state = "active" if row["configured"] else "optional"
                cd_val = int(str(row["cooldown_s"]))
                cd = f"cd:{cd_val}s" if cd_val > 0 else "healthy"
                print(f"{row['name']:<12} {state:<9} {cd:<10} {row['default_model']}")
        return 0

    if args.probe:
        try:
            probe_res = await probe_provider_async(
                args.probe,
                env=env,
                timeout=min(args.timeout, 20.0),
            )
        except RaConfigError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(probe_res, indent=2))
        return 0 if probe_res["ok"] else 1

    if args.parallel_tasks:
        raw_tasks = await read_json_async(Path(args.parallel_tasks))
        if not isinstance(raw_tasks, list):
            print("ERROR: --parallel-tasks JSON must be a list", file=sys.stderr)
            return 1
        summaries = await run_parallel_tasks_async(
            raw_tasks,
            max_workers=args.max_workers,
            env=env,
            timeout=args.timeout,
            thinking=args.thinking,
            use_cache=not args.no_cache,
        )
        if args.handoff:
            handoff = await read_handoff_async(HANDOFF_DEFAULT)
            ok_count = sum(1 for r in summaries if r["ok"])
            compact = "; ".join(
                f"{r['id']}:{ra_common.truncate_middle(str(r.get('summary') or ''), 80)}"
                for r in summaries
            )
            handoff["last_parallel_result"] = {
                "total": len(summaries),
                "ok": ok_count,
                "summary": ra_common.redact_secrets(compact)[:240],
            }
            await write_handoff_async(handoff, HANDOFF_DEFAULT)
        print(json.dumps({"results": summaries}, indent=2, ensure_ascii=False))
        return 0 if all(r["ok"] for r in summaries) else 1

    prompt_text = args.prompt
    if args.file:
        file_content = await read_text_async(Path(args.file))
        prompt_text = f"{prompt_text}\n\n{file_content}".strip() if prompt_text else file_content

    if not prompt_text.strip():
        print("ERROR: --prompt or --file with non-empty content is required", file=sys.stderr)
        return 1

    chunks = chunk_lines(prompt_text, args.chunk_lines) if args.chunk_lines > 0 else [prompt_text]
    results: list[dict[str, Any]] = []
    try:
        for idx, chunk in enumerate(chunks, start=1):
            label = f"[Chunk {idx}/{len(chunks)}]\n{chunk}" if len(chunks) > 1 else chunk
            res = await route_prompt_async(
                label,
                env=env,
                system=args.system,
                provider=args.provider or None,
                model=args.model or None,
                max_tokens=args.max_tokens,
                timeout=args.timeout,
                config_data=cfg,
                thinking=args.thinking,
                use_cache=not args.no_cache,
            )
            results.append(res)
    except (RaProviderError, RaTimeoutError, RaConfigError) as exc:
        print(f"ERROR: {ra_common.redact_secrets(str(exc))}", file=sys.stderr)
        return 1

    if args.handoff and results:
        last = results[-1]
        handoff = await read_handoff_async(HANDOFF_DEFAULT)
        handoff["last_router_result"] = {
            "provider": str(last.get("provider") or ""),
            "model": str(last.get("model") or ""),
            "thinking": args.thinking,
            "cached": bool(last.get("cached", False)),
            "summary": ra_common.redact_secrets(str(last.get("text") or ""))[:240],
        }
        await write_handoff_async(handoff, HANDOFF_DEFAULT)

    if args.as_json:
        output: Any = results[0] if len(results) == 1 else {"chunks": results}
        print(json.dumps(output, indent=2, ensure_ascii=False))
    else:
        for res in results:
            text = str(res["text"])
            if res.get("truncated"):
                text += "\n[NOTE: output truncated at max_tokens]"
            print(text)
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    return asyncio.run(_async_main(argv))


if __name__ == "__main__":
    raise SystemExit(main())
