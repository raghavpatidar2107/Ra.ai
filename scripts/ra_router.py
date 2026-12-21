#!/usr/bin/env python3
"""Ra.ai Multi-Provider Free-Tier Auto-Failover LLM Router (stdlib-only).

Features:
- Zero third-party dependencies (Python 3.10+ stdlib only).
- Fixes empty-content bugs on reasoning models by falling back to `reasoning_content`.
- NEVER exits 0 on empty output: fails over to the next configured provider,
  or exits non-zero (1) with a clear stderr message if all providers fail.
- Supports bounded `--chunk-lines` processing for large files.
- Never prints or logs API keys or tokens.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    url: str
    default_model: str
    env_key: str
    extra_env_key: str | None = None
    free_only_hint: str = ""
    local_only: bool = False


def get_provider_specs() -> list[ProviderSpec]:
    cf_account = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    cf_url = (
        f"https://api.cloudflare.com/client/v4/accounts/{cf_account}/ai/v1/chat/completions"
        if cf_account
        else "https://api.cloudflare.com/client/v4/accounts/ACCOUNT_ID/ai/v1/chat/completions"
    )
    ollama_host = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
    return [
        ProviderSpec(
            name="nvidia",
            url="https://integrate.api.nvidia.com/v1/chat/completions",
            default_model="qwen/qwen4-35b-a3b",
            env_key="NVIDIA_API_KEY",
            free_only_hint="NVIDIA NIM free developer credits",
        ),
        ProviderSpec(
            name="google",
            url="https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            default_model="gemini-2.5-flash",
            env_key="GEMINI_API_KEY",
            free_only_hint="Google AI Studio free tier",
        ),
        ProviderSpec(
            name="groq",
            url="https://api.groq.com/openai/v1/chat/completions",
            default_model="llama-3.3-70b-versatile",
            env_key="GROQ_API_KEY",
            free_only_hint="Groq free tier",
        ),
        ProviderSpec(
            name="openrouter",
            url="https://openrouter.ai/api/v1/chat/completions",
            default_model="qwen/qwen3-coder:free",
            env_key="OPENROUTER_API_KEY",
            free_only_hint="OpenRouter :free models only",
        ),
        ProviderSpec(
            name="cloudflare",
            url=cf_url,
            default_model="@cf/meta/llama-3.3-70b-instruct-fp8-fast",
            env_key="CLOUDFLARE_API_TOKEN",
            extra_env_key="CLOUDFLARE_ACCOUNT_ID",
            free_only_hint="Cloudflare Workers AI daily free neurons",
        ),
        ProviderSpec(
            name="zai",
            url="https://api.z.ai/api/paas/v4/chat/completions",
            default_model="glm-4.5-flash",
            env_key="ZAI_API_KEY",
            free_only_hint="Z.ai free flash tier",
        ),
        ProviderSpec(
            name="vaaya",
            url="https://api.vaaya.ai/v1/chat/completions",
            default_model="default",
            env_key="VAAYA_API_KEY",
            free_only_hint="Vaaya free tier",
        ),
        ProviderSpec(
            name="ollama",
            url=f"{ollama_host}/v1/chat/completions",
            default_model="llama3.2:3b",
            env_key="OLLAMA_HOST",
            free_only_hint="Local Ollama (CPU/GPU dependent)",
            local_only=True,
        ),
    ]


def is_ollama_reachable(url: str, timeout: float = 0.8) -> bool:
    try:
        req = urllib.request.Request(url.replace("/v1/chat/completions", "/api/tags"), method="GET")
        with urllib.request.urlopen(req, timeout=timeout):
            return True
    except Exception:  # noqa: BLE001
        return False


def is_provider_configured(spec: ProviderSpec, force_ollama: bool = False) -> bool:
    if spec.local_only:
        host = os.environ.get("OLLAMA_HOST", "").strip()
        if not host and not force_ollama:
            return False
        return is_ollama_reachable(spec.url)
    if not os.environ.get(spec.env_key, "").strip():
        return False
    if spec.extra_env_key and not os.environ.get(spec.extra_env_key, "").strip():
        return False
    return True


def enforce_free_openrouter(spec: ProviderSpec, model: str) -> str:
    if spec.name == "openrouter" and not model.endswith(":free"):
        return f"{model}:free"
    return model


def extract_text_from_response(body: dict[str, Any]) -> tuple[str, bool, str]:
    """Return (text, truncated, field_used). Never silently lose reasoning_content."""
    choices = body.get("choices") or []
    if not choices:
        return "", False, "none"
    choice = choices[0] or {}
    finish_reason = str(choice.get("finish_reason") or "")
    truncated = finish_reason == "length"
    message = choice.get("message") or {}

    content = message.get("content")
    if isinstance(content, str) and content.strip():
        return content.strip(), truncated, "content"

    reasoning = message.get("reasoning_content")
    if isinstance(reasoning, str) and reasoning.strip():
        return reasoning.strip(), truncated, "reasoning_content"

    return "", truncated, "empty"


def should_failover_http(code: int, body_text: str) -> bool:
    if code in (408, 429) or code >= 500:
        return True
    if code == 400 and "DEGRADED" in body_text.upper():
        return True
    return False


def default_http_post(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: int) -> tuple[int, str]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read().decode("utf-8", errors="replace")


def chunk_text(text: str, max_lines: int) -> list[str]:
    if max_lines <= 0:
        return [text]
    lines = text.splitlines(keepends=True)
    if len(lines) <= max_lines:
        return [text]
    return ["".join(lines[i : i + max_lines]) for i in range(0, len(lines), max_lines)]


def call_with_failover(
    messages: list[dict[str, str]],
    *,
    preferred_provider: str | None = None,
    model_override: str | None = None,
    max_tokens: int = 4096,
    timeout: int = 90,
    force_ollama: bool = False,
    http_post: Callable[[str, dict[str, str], dict[str, Any], int], tuple[int, str]] = default_http_post,
) -> dict[str, Any]:
    specs = get_provider_specs()
    if preferred_provider:
        matching = [s for s in specs if s.name == preferred_provider]
        if not matching:
            raise RuntimeError(f"Unknown provider: {preferred_provider}")
        ordered = matching + [s for s in specs if s.name != preferred_provider]
    else:
        ordered = specs

    candidates = [s for s in ordered if is_provider_configured(s, force_ollama=force_ollama)]
    if not candidates:
        raise RuntimeError(
            "No free LLM providers configured. Set NVIDIA_API_KEY, GEMINI_API_KEY, GROQ_API_KEY, "
            "OPENROUTER_API_KEY, CLOUDFLARE_API_TOKEN+CLOUDFLARE_ACCOUNT_ID, ZAI_API_KEY, or VAAYA_API_KEY."
        )

    errors: list[str] = []
    for idx, spec in enumerate(candidates):
        model = model_override or spec.default_model
        model = enforce_free_openrouter(spec, model)

        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if not spec.local_only:
            api_key = os.environ.get(spec.env_key, "").strip()
            headers["Authorization"] = f"Bearer {api_key}"

        payload = {
            "model": model,
            "messages": messages,
            "temperature": 0.2,
            "max_tokens": max_tokens,
        }

        t0 = time.monotonic()
        try:
            code, raw = http_post(spec.url, headers, payload, timeout)
        except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
            err_msg = f"{spec.name}: network/timeout error ({type(exc).__name__})"
            errors.append(err_msg)
            if idx + 1 < len(candidates):
                print(f"[ra_router] {err_msg}; failing over to {candidates[idx + 1].name}", file=sys.stderr)
            continue

        elapsed = round(time.monotonic() - t0, 3)

        if code >= 400:
            snippet = raw[:200].replace("\n", " ")
            err_msg = f"{spec.name}: HTTP {code} ({snippet})"
            errors.append(err_msg)
            if should_failover_http(code, raw) and idx + 1 < len(candidates):
                print(f"[ra_router] {err_msg}; failing over to {candidates[idx + 1].name}", file=sys.stderr)
                continue
            if idx + 1 < len(candidates):
                print(f"[ra_router] {err_msg}; trying next provider {candidates[idx + 1].name}", file=sys.stderr)
                continue
            continue

        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            err_msg = f"{spec.name}: invalid JSON response"
            errors.append(err_msg)
            if idx + 1 < len(candidates):
                print(f"[ra_router] {err_msg}; failing over to {candidates[idx + 1].name}", file=sys.stderr)
            continue

        text, truncated, field_used = extract_text_from_response(body)
        if not text:
            err_msg = f"{spec.name}: empty output (finish_reason={'length' if truncated else 'other'})"
            errors.append(err_msg)
            if idx + 1 < len(candidates):
                print(f"[ra_router] {err_msg}; failing over to {candidates[idx + 1].name}", file=sys.stderr)
            continue

        return {
            "provider": spec.name,
            "model": model,
            "text": text,
            "field_used": field_used,
            "truncated": truncated,
            "elapsed_s": elapsed,
            "usage": body.get("usage") or {},
        }

    raise RuntimeError("All configured providers failed: " + "; ".join(errors))


def list_providers(as_json: bool = False) -> int:
    rows = []
    for spec in get_provider_specs():
        rows.append({
            "name": spec.name,
            "configured": is_provider_configured(spec),
            "default_model": spec.default_model,
            "env_key": spec.env_key + (f"+{spec.extra_env_key}" if spec.extra_env_key else ""),
            "notes": spec.free_only_hint,
        })
    if as_json:
        print(json.dumps(rows, indent=2))
    else:
        for r in rows:
            state = "READY" if r["configured"] else "unset"
            print(f"{r['name']:12s} [{state:5s}] model={r['default_model']:40s} env={r['env_key']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Ra.ai multi-provider free-tier auto-failover LLM router.")
    p.add_argument("--prompt", help="Task prompt for the model.")
    p.add_argument("--system", help="Optional system instruction.")
    p.add_argument("--file", dest="file_path", help="Optional file to attach or chunk.")
    p.add_argument("--chunk-lines", type=int, default=0, help="Split --file into chunks of N lines (0 = single call).")
    p.add_argument("--provider", help="Preferred provider name.")
    p.add_argument("--model", help="Optional model override.")
    p.add_argument("--max-tokens", type=int, default=4096, help="Max tokens per request (default: 4096).")
    p.add_argument("--timeout", type=int, default=90, help="HTTP timeout per provider in seconds.")
    p.add_argument("--json", action="store_true", help="Output structured JSON metadata.")
    p.add_argument("--force-ollama", action="store_true", help="Allow Ollama fallback even if OLLAMA_HOST is unset.")
    p.add_argument("--list-providers", action="store_true", help="List provider availability (non-secret).")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.list_providers:
        return list_providers(as_json=args.json)

    if not args.prompt:
        print("Error: --prompt is required (or pass --list-providers).", file=sys.stderr)
        return 2

    chunks = [None]
    if args.file_path:
        with open(args.file_path, "r", encoding="utf-8", errors="replace") as f:
            raw_file = f.read()
        chunks = chunk_text(raw_file, args.chunk_lines)

    results: list[dict[str, Any]] = []
    for idx, ch in enumerate(chunks, start=1):
        user_content = args.prompt
        if ch is not None:
            label = f"{args.file_path} (chunk {idx}/{len(chunks)})" if len(chunks) > 1 else args.file_path
            user_content = f"{args.prompt}\n\n--- FILE: {label} ---\n{ch}\n--- END FILE ---"
        messages: list[dict[str, str]] = []
        if args.system:
            messages.append({"role": "system", "content": args.system})
        messages.append({"role": "user", "content": user_content})

        try:
            res = call_with_failover(
                messages,
                preferred_provider=args.provider,
                model_override=args.model,
                max_tokens=args.max_tokens,
                timeout=args.timeout,
                force_ollama=args.force_ollama,
            )
            results.append(res)
        except Exception as exc:  # noqa: BLE001
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    if len(results) == 1:
        res = results[0]
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            print(res["text"])
            if res["truncated"]:
                print("\n[ra_router note: output reached max_tokens (finish_reason=length)]", file=sys.stderr)
    else:
        combined = "\n\n".join(f"### Chunk {i}\n{r['text']}" for i, r in enumerate(results, start=1))
        if args.json:
            print(json.dumps({"chunks": len(results), "results": results, "text": combined}, indent=2))
        else:
            print(combined)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
