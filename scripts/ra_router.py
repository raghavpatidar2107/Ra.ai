#!/usr/bin/env python3
"""Ra.ai v2.0 async multi-provider free-tier router with failover and probing."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import ra_common
from ra_common import (
    REPO_ROOT,
    HttpResponse,
    RaConfigError,
    RaProviderError,
    RaTimeoutError,
    RetryPolicy,
    detect_host_ram_gib,
    get_logger,
    http_request_async,
    load_env_with_defaults,
    read_json_async,
    read_text_async,
    retry_async,
)

LOGGER = get_logger("ra.router")
RETRYABLE_STATUSES: frozenset[int] = frozenset({408, 429, 500, 502, 503, 504})
DEFAULT_MAX_PROVIDERS = 5
DEFAULT_MAX_TOKENS = 4096


@dataclass(frozen=True, slots=True)
class ProviderSpec:
    """Metadata and defaults for an OpenAI-compatible LLM provider."""

    name: str
    env_key: str
    endpoint: str
    default_model: str
    fallback_models: tuple[str, ...]
    signup_url: str
    requires_free_suffix: bool = False
    extra_env_key: str = ""
    local_only: bool = False
    notes: str = ""


def select_ollama_model_for_ram(ram_gib: float) -> str:
    """Auto-select a sensible local Ollama model based on host RAM."""
    if ram_gib <= 8.0:
        return "qwen3:8b"
    if ram_gib <= 16.0:
        return "gpt-oss:20b"
    return "qwen3-coder:30b"


PROVIDERS: dict[str, ProviderSpec] = {
    "nvidia": ProviderSpec(
        name="nvidia",
        env_key="NVIDIA_API_KEY",
        endpoint="https://integrate.api.nvidia.com/v1/chat/completions",
        default_model="qwen/qwen4-35b-a3b",
        fallback_models=("qwen/qwen3.5-coder-32b-instruct",),
        signup_url="https://build.nvidia.com/settings/api-keys",
        notes="No-card free tier; skip degraded nemotron-3-ultra-550b-a55b.",
    ),
    "google": ProviderSpec(
        name="google",
        env_key="GEMINI_API_KEY",
        endpoint="https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        default_model="gemini-helium",
        fallback_models=("gemini-3.5-flash-lite", "gemini-3.8-flash"),
        signup_url="https://aistudio.google.com/apikey",
        notes="No-card free tier via Google AI Studio OpenAI-compatible endpoint.",
    ),
    "groq": ProviderSpec(
        name="groq",
        env_key="GROQ_API_KEY",
        endpoint="https://api.groq.com/openai/v1/chat/completions",
        default_model="openai/gpt-oss-120b",
        fallback_models=("qwen/qwen3.8-27b", "openai/gpt-oss-20b"),
        signup_url="https://console.groq.com/keys",
        notes="No-card free tier; replaces retired llama-3.3-70b-versatile.",
    ),
    "openrouter": ProviderSpec(
        name="openrouter",
        env_key="OPENROUTER_API_KEY",
        endpoint="https://openrouter.ai/api/v1/chat/completions",
        default_model="meta-llama/llama-3.3-70b-instruct:free",
        fallback_models=("qwen/qwen3-coder:free", "google/gemini-2.0-flash-exp:free"),
        signup_url="https://openrouter.ai/keys",
        requires_free_suffix=True,
        notes=":free suffix strictly enforced to prevent paid charges.",
    ),
    "cloudflare": ProviderSpec(
        name="cloudflare",
        env_key="CLOUDFLARE_API_TOKEN",
        endpoint="https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1/chat/completions",
        default_model="@cf/meta/llama-3.1-8b-instruct",
        fallback_models=("@cf/qwen/qwen2.5-coder-32b-instruct",),
        signup_url="https://dash.cloudflare.com/",
        extra_env_key="CLOUDFLARE_ACCOUNT_ID",
        notes="Workers AI OpenAI-compatible free daily neurons tier.",
    ),
    "zai": ProviderSpec(
        name="zai",
        env_key="ZAI_API_KEY",
        endpoint="https://api.z.ai/api/paas/v4/chat/completions",
        default_model="glm-4.5-flash",
        fallback_models=(),
        signup_url="https://open.bigmodel.cn/",
        notes="Z.ai OpenAI-compatible free flash tier.",
    ),
    "vaaya": ProviderSpec(
        name="vaaya",
        env_key="VAAYA_API_KEY",
        endpoint="https://api.vaaya.ai/v1/chat/completions",
        default_model="vaaya-default",
        fallback_models=(),
        signup_url="https://vaaya.ai/",
        notes="Vaaya OpenAI-compatible endpoint.",
    ),
    "ollama": ProviderSpec(
        name="ollama",
        env_key="OLLAMA_HOST",
        endpoint="http://127.0.0.1:11434/v1/chat/completions",
        default_model="qwen3:8b",
        fallback_models=("lfm3:1.7b", "gpt-oss:20b", "qwen3-coder:30b"),
        signup_url="https://ollama.com/download",
        local_only=True,
        notes="Optional local offline engine; auto-skipped when unreachable.",
    ),
}

DEFAULT_ORDER: tuple[str, ...] = (
    "nvidia",
    "google",
    "groq",
    "openrouter",
    "cloudflare",
    "zai",
    "vaaya",
    "ollama",
)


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
    if spec.requires_free_suffix and not model.endswith(":free"):
        raise RaConfigError(
            f"OpenRouter model '{model}' rejected: ':free' suffix is strictly required"
        )
    return model


def _is_provider_configured(spec: ProviderSpec, env: dict[str, str]) -> bool:
    if spec.local_only:
        return bool(env.get(spec.env_key, "").strip())
    if not env.get(spec.env_key, "").strip():
        return False
    return not (spec.extra_env_key and not env.get(spec.extra_env_key, "").strip())


def _load_provider_config(
    env: dict[str, str],
    config_data: dict[str, Any] | None = None,
) -> tuple[list[str], int]:
    cfg = config_data or {}
    order_raw = env.get("RA_PROVIDER_ORDER", "").strip()
    if order_raw:
        order = [p.strip().lower() for p in order_raw.split(",") if p.strip()]
    elif isinstance(cfg.get("provider_order"), list):
        order = [str(p).strip().lower() for p in cfg["provider_order"] if str(p).strip()]
    else:
        order = list(DEFAULT_ORDER)

    max_raw = env.get("RA_MAX_PROVIDERS", "").strip()
    if max_raw.isdigit() and int(max_raw) > 0:
        max_providers = int(max_raw)
    elif isinstance(cfg.get("max_providers"), int) and cfg["max_providers"] > 0:
        max_providers = int(cfg["max_providers"])
    else:
        max_providers = DEFAULT_MAX_PROVIDERS

    dedup: list[str] = []
    for name in order:
        if name in PROVIDERS and name not in dedup:
            dedup.append(name)
    return dedup, max_providers


def resolve_candidate_providers(
    env: dict[str, str],
    *,
    requested: str | None = None,
    config_data: dict[str, Any] | None = None,
) -> list[str]:
    """Return ordered list of providers to try, enforcing RA_MAX_PROVIDERS."""
    if requested:
        req = requested.strip().lower()
        if req not in PROVIDERS:
            raise RaConfigError(f"Unknown provider '{req}'")
        return [req]
    order, max_providers = _load_provider_config(env, config_data)
    configured = [
        name
        for name in order
        if _is_provider_configured(PROVIDERS[name], env) and not PROVIDERS[name].local_only
    ]
    return configured[:max_providers]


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
    if isinstance(exc, RaProviderError):
        return exc.retryable
    return False


async def call_provider_async(
    spec: ProviderSpec,
    *,
    prompt: str,
    env: dict[str, str],
    system: str = "",
    model_override: str | None = None,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    timeout: float = 45.0,
    policy: RetryPolicy | None = None,
) -> dict[str, Any]:
    """Send one chat completion request to a provider with retry on transient errors."""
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

    body = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
    }

    async def _attempt() -> HttpResponse:
        resp = await http_request_async(
            endpoint,
            method="POST",
            headers=headers,
            json_body=body,
            timeout=timeout,
        )
        if resp.status in RETRYABLE_STATUSES:
            raise RaProviderError(
                f"{spec.name} HTTP {resp.status}",
                status_code=resp.status,
                retryable=True,
            )
        if "DEGRADED" in resp.body.upper() and resp.status >= 400:
            raise RaProviderError(
                f"{spec.name} DEGRADED ({resp.status})",
                status_code=resp.status,
                retryable=True,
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


async def route_prompt_async(
    prompt: str,
    *,
    env: dict[str, str] | None = None,
    system: str = "",
    provider: str | None = None,
    model: str | None = None,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    timeout: float = 45.0,
    config_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Try configured providers in priority order until one returns non-empty output."""
    effective_env = env if env is not None else load_env_with_defaults()
    candidates = resolve_candidate_providers(
        effective_env,
        requested=provider,
        config_data=config_data,
    )
    if not candidates:
        raise RaProviderError("No configured providers available. Run scripts/ra_setup.py.")

    errors: list[str] = []
    for name in candidates:
        spec = PROVIDERS[name]
        try:
            result = await call_provider_async(
                spec,
                prompt=prompt,
                env=effective_env,
                system=system,
                model_override=model,
                max_tokens=max_tokens,
                timeout=timeout,
            )
            return result
        except (RaProviderError, RaTimeoutError, RaConfigError) as exc:
            msg = ra_common.redact_secrets(f"{name}: {exc}")
            errors.append(msg)
            LOGGER.warning("provider failover: %s", msg)

    raise RaProviderError("All providers failed: " + "; ".join(errors))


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
                max_tokens=16,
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
    parser = argparse.ArgumentParser(description="Ra.ai v2.0 async free-tier LLM router")
    parser.add_argument("--prompt", default="", help="Prompt text to send")
    parser.add_argument("--system", default="", help="Optional system instruction")
    parser.add_argument("--file", default="", help="Read prompt content from a file")
    parser.add_argument("--chunk-lines", type=int, default=0, help="Split file/prompt into chunks")
    parser.add_argument("--provider", default="", help="Force a specific provider")
    parser.add_argument("--model", default="", help="Override model ID")
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    parser.add_argument("--timeout", type=float, default=45.0)
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")
    parser.add_argument("--list-providers", action="store_true", help="List known providers")
    parser.add_argument("--probe", default="", help="Probe a provider for fastest working model")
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

    if args.list_providers:
        rows = [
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
                "signup_url": p.signup_url,
            }
            for p in PROVIDERS.values()
        ]
        if args.as_json:
            print(json.dumps(rows, indent=2))
        else:
            for row in rows:
                state = "configured" if row["configured"] else "missing"
                print(f"{row['name']:<12} {state:<11} {row['default_model']}  ({row['env_key']})")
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
            )
            results.append(res)
    except (RaProviderError, RaTimeoutError, RaConfigError) as exc:
        print(f"ERROR: {ra_common.redact_secrets(str(exc))}", file=sys.stderr)
        return 1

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
