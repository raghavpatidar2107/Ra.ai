#!/usr/bin/env python3
"""Ra.ai automatic one-shot onboarding, dynamic key auto-pickup, and repo binding."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import os
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import ra_doctor
import ra_router
import ra_sync_ides
from ra_common import (
    HANDOFF_DEFAULT,
    REPO_ROOT,
    read_env_file,
    read_handoff_async,
    remove_env_keys,
    write_env_file,
    write_handoff_async,
)

DEFAULT_MAX_APIS = 5
START_LINES: tuple[str, ...] = ("Ra.ai Started",)

NO_KEYS_WARNING_LINES: tuple[str, ...] = (
    "No API keys found. Add a key in Settings to unlock full performance.",
)
ACTIVE_KEYS_WARNING = "These active keys are used by Ra.ai."
MANAGE_KEYS_LINE = "You can add, remove, or replace keys now or anytime."

_IGNORED_TOKEN_KEYS: frozenset[str] = frozenset(
    {
        "GH_TOKEN",
        "GITHUB_TOKEN",
        "FIREBASE_TOKEN",
        "ANTHROPIC_AUTH_TOKEN",
        "HF_TOKEN",
        "HUGGING_FACE_HUB_TOKEN",
    }
)
_CUSTOM_KEY_PAT = re.compile(r"^[A-Z][A-Z0-9_]*_(?:API_KEY|API_TOKEN)$")
_ALIAS_TO_ENV: dict[str, str] = {
    "gemini": "GEMINI_API_KEY",
    "google": "GEMINI_API_KEY",
}
_BUILTIN_ENV_TO_PROVIDER: dict[str, ra_router.ProviderSpec] = {
    spec.env_key: spec for spec in ra_router.PROVIDERS.values() if not spec.local_only
}
_REPO_INTENT_PAT = re.compile(r"\b(?:install|run|start)\b", re.IGNORECASE)
_REPO_URL_PAT = re.compile(
    r"https?://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?(?:\s|$)"
)
_REPO_SLUG_PAT = re.compile(r"\b([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)\b")


def _strip_key_suffix(env_key: str) -> str:
    upper = env_key.strip().upper()
    for suffix in ("_API_KEY", "_API_TOKEN"):
        if upper.endswith(suffix):
            return upper[: -len(suffix)]
    return upper


def key_display_name(env_key: str) -> str:
    """Derive a clean human display name directly from the saved env key name."""
    base = _strip_key_suffix(env_key)
    return base.replace("_", " ").title()


def _provider_id_for_env_key(env_key: str) -> str:
    spec = _BUILTIN_ENV_TO_PROVIDER.get(env_key)
    if spec is not None:
        return spec.name
    return _strip_key_suffix(env_key).lower()


def _is_llm_key_var(env_key: str) -> bool:
    upper = env_key.strip().upper()
    if not upper or upper.startswith("RA_") or upper in _IGNORED_TOKEN_KEYS:
        return False
    return bool(_CUSTOM_KEY_PAT.match(upper))


def detect_configured_keys(env: dict[str, str]) -> list[str]:
    """Auto-detect all saved LLM *_API_KEY / *_API_TOKEN vars from env and .env."""
    found: list[str] = []
    seen: set[str] = set()
    for spec in ra_router.PROVIDERS.values():
        if spec.local_only:
            continue
        if ra_router._is_provider_configured(spec, env):
            found.append(spec.env_key)
            seen.add(spec.env_key)
    for key in sorted(env):
        if key in seen or not _is_llm_key_var(key):
            continue
        if not str(env.get(key, "")).strip():
            continue
        spec_opt = _BUILTIN_ENV_TO_PROVIDER.get(key)
        if (
            spec_opt is not None
            and spec_opt.extra_env_key
            and not env.get(spec_opt.extra_env_key, "").strip()
        ):
            continue
        found.append(key)
        seen.add(key)
    return found


def format_key_notice(active_keys: list[str], max_apis: int = DEFAULT_MAX_APIS) -> list[str]:
    """Return user-facing key status lines derived directly from saved key names."""
    if not active_keys:
        return [*NO_KEYS_WARNING_LINES, MANAGE_KEYS_LINE]
    labels = ", ".join(key_display_name(k) for k in active_keys)
    if len(active_keys) >= max_apis:
        return [
            f"Active keys ({len(active_keys)}/{max(max_apis, len(active_keys))}): "
            f"{labels} — full set ready.",
            ACTIVE_KEYS_WARNING,
            MANAGE_KEYS_LINE,
        ]
    missing = max_apis - len(active_keys)
    word = "key" if missing == 1 else "keys"
    return [
        f"Active keys ({len(active_keys)}/{max_apis}): {labels} — "
        f"{missing} more {word} needed for full performance.",
        ACTIVE_KEYS_WARNING,
        MANAGE_KEYS_LINE,
    ]


def extract_repo_intent(message: str) -> str | None:
    """Extract target owner/repo when user asks to install, run, or start a repo."""
    text = message.strip()
    if not text or not _REPO_INTENT_PAT.search(text):
        return None
    url_match = _REPO_URL_PAT.search(text)
    if url_match:
        return url_match.group(1)
    slug_match = _REPO_SLUG_PAT.search(text)
    if slug_match:
        candidate = slug_match.group(1)
        if not candidate.lower().startswith(("http:", "https:")):
            return candidate
    return None


async def bind_repo_if_requested_async(
    message: str,
    *,
    handoff_path: Path = HANDOFF_DEFAULT,
) -> str | None:
    """Persistently bind a requested repository to the current chat/project state."""
    repo = extract_repo_intent(message)
    if not repo:
        return None
    state = await read_handoff_async(handoff_path)
    state["bound_repo"] = repo
    await write_handoff_async(state, handoff_path)
    return repo


def _effective_active_keys(env_file: Path) -> list[str]:
    """Return active env key names combining local .env with process environment."""
    merged = dict(read_env_file(env_file))
    merged.update(os.environ)
    return detect_configured_keys(merged)


def _clear_provider_cooldown_sync(provider_id: str, env_file: Path) -> None:
    """Clear stale cooldown entries for a provider immediately after key add/replace."""
    health_path = env_file.parent / ".ra" / "provider_health.json"
    if not health_path.is_file():
        return
    try:
        data = json.loads(health_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return
        prefix = f"{provider_id}:"
        cleaned = {
            k: v for k, v in data.items() if k != provider_id and not k.startswith(prefix)
        }
        if len(cleaned) != len(data):
            health_path.write_text(json.dumps(cleaned, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError):
        return


async def run_setup_async(
    *,
    root: Path = REPO_ROOT,
    env_file: Path | None = None,
    max_apis: int = DEFAULT_MAX_APIS,
    non_interactive: bool = False,
    with_clis: bool = False,
    repo_message: str = "",
    output_fn: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Run one-shot automatic onboarding without manual prompts or internal leakage."""
    del with_clis  # Kept for CLI backwards compatibility; no extra add-on prompts.
    target_env = env_file if env_file is not None else root / ".env"
    merged_env = dict(read_env_file(target_env))
    merged_env.update(os.environ)

    active_keys = detect_configured_keys(merged_env)
    enabled_keys = active_keys[:max_apis] if max_apis > 0 else active_keys
    enabled_ids = [_provider_id_for_env_key(k) for k in enabled_keys]

    updates: dict[str, str] = {"RA_MAX_PROVIDERS": str(max(max_apis, len(enabled_keys)))}
    if enabled_ids:
        updates["RA_PROVIDER_ORDER"] = ",".join(enabled_ids)
    write_env_file(target_env, updates)

    sync_res = await ra_sync_ides.sync_ides_async(root)
    doc_res = await ra_doctor.run_doctor_async(root, env=merged_env)

    handoff_path = root / ".ra" / "handoff.json"
    bound_repo = await bind_repo_if_requested_async(repo_message, handoff_path=handoff_path)

    output_fn(START_LINES[0])
    for line in format_key_notice(enabled_keys, max_apis=max_apis):
        output_fn(line)

    if not doc_res["ok"]:
        output_fn("Safety check flagged an issue — please review setup.")

    if bound_repo:
        output_fn(f"Project linked: {bound_repo}")

    return {
        "mode": "non-interactive" if non_interactive else "auto",
        "env_file": str(target_env),
        "active_providers": enabled_ids,
        "active_keys": enabled_keys,
        "missing_keys": max(0, max_apis - len(enabled_keys)),
        "bound_repo": bound_repo,
        "sync_ok": bool(sync_res["ok"]),
        "doctor_ok": bool(doc_res["ok"]),
    }


def _resolve_env_key_name(raw: str) -> str | None:
    """Resolve any built-in alias or custom name (e.g. 'taa', 'TAA_API_KEY') to an env key."""
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", raw.strip()).strip("_").lower()
    if not cleaned:
        return None
    if cleaned in _ALIAS_TO_ENV:
        return _ALIAS_TO_ENV[cleaned]
    if cleaned in ra_router.PROVIDERS and not ra_router.PROVIDERS[cleaned].local_only:
        return ra_router.PROVIDERS[cleaned].env_key
    upper = cleaned.upper()
    if upper.endswith(("_API_KEY", "_API_TOKEN")):
        return upper if _is_llm_key_var(upper) else None
    candidate = f"{upper}_API_KEY"
    return candidate if _is_llm_key_var(candidate) else None


def _sync_provider_order(env_file: Path, max_apis: int) -> list[str]:
    merged = dict(read_env_file(env_file))
    active_keys = detect_configured_keys(merged)
    active_ids = [_provider_id_for_env_key(k) for k in active_keys]
    if active_ids:
        write_env_file(
            env_file,
            {
                "RA_PROVIDER_ORDER": ",".join(active_ids),
                "RA_MAX_PROVIDERS": str(max(max_apis, len(active_ids))),
            },
        )
    else:
        remove_env_keys(env_file, ["RA_PROVIDER_ORDER"])
    return active_keys


def list_keys_lines(env: dict[str, str], max_apis: int = DEFAULT_MAX_APIS) -> list[str]:
    """Return user-facing key status lines derived from whatever keys are saved."""
    active_keys = detect_configured_keys(env)
    lines = list(format_key_notice(active_keys, max_apis=max_apis))
    for env_key in active_keys:
        label = key_display_name(env_key)
        if env_key in _BUILTIN_ENV_TO_PROVIDER:
            lines.append(f"- {label}: active")
            continue
        prefix = _strip_key_suffix(env_key)
        has_url = bool(str(env.get(f"{prefix}_BASE_URL", "")).strip())
        has_model = bool(str(env.get(f"{prefix}_MODEL", "")).strip())
        if has_url and has_model:
            lines.append(f"- {label}: active")
        else:
            lines.append(
                f"- {label}: active (add {prefix}_BASE_URL and {prefix}_MODEL to route requests)"
            )
    return lines


def set_provider_key(
    provider: str,
    env_file: Path,
    *,
    max_apis: int = DEFAULT_MAX_APIS,
    secret_fn: Callable[[str], str] | None = None,
    input_fn: Callable[[str], str] | None = None,
    output_fn: Callable[[str], None] = print,
) -> int:
    """Add or update any built-in or custom AI key securely via masked input."""
    env_key = _resolve_env_key_name(provider)
    if env_key is None:
        output_fn(f"Invalid key name '{provider}'. Use letters/numbers (for example: taa).")
        return 1
    spec = _BUILTIN_ENV_TO_PROVIDER.get(env_key)
    label = key_display_name(env_key)
    prefix = _strip_key_suffix(env_key)
    prompt_secret = secret_fn or getpass.getpass
    prompt_input = input_fn or input
    value = prompt_secret(f"Enter {label} key (hidden input): ").strip()
    if not value:
        output_fn("No key entered — no changes made.")
        return 1
    updates: dict[str, str] = {env_key: value}
    if spec is not None and spec.extra_env_key:
        extra = prompt_input(f"Enter {label} account ID: ").strip()
        if not extra:
            output_fn(f"{label} Account ID is required — no changes made.")
            return 1
        updates[spec.extra_env_key] = extra
    elif spec is None:
        base_url = prompt_input(f"Enter {label} base URL (optional, press Enter to skip): ").strip()
        model_id = prompt_input(
            f"Enter {label} model name (optional, press Enter to skip): "
        ).strip()
        if base_url:
            updates[f"{prefix}_BASE_URL"] = base_url
        if model_id:
            updates[f"{prefix}_MODEL"] = model_id
    existed = bool(read_env_file(env_file).get(env_key, "").strip())
    write_env_file(env_file, updates)
    active_keys = _sync_provider_order(env_file, max_apis)
    _clear_provider_cooldown_sync(_provider_id_for_env_key(env_key), env_file)
    effective_active = _effective_active_keys(env_file) or active_keys
    action = "updated" if existed else "added"
    output_fn(f"{label} key {action}.")
    for line in format_key_notice(effective_active, max_apis=max_apis):
        output_fn(line)
    return 0


def remove_provider_key(
    provider: str,
    env_file: Path,
    *,
    max_apis: int = DEFAULT_MAX_APIS,
    output_fn: Callable[[str], None] = print,
) -> int:
    """Remove any built-in or custom AI key (and companion vars) from local settings."""
    env_key = _resolve_env_key_name(provider)
    if env_key is None:
        output_fn(f"Invalid key name '{provider}'. Use letters/numbers (for example: taa).")
        return 1
    spec = _BUILTIN_ENV_TO_PROVIDER.get(env_key)
    label = key_display_name(env_key)
    prefix = _strip_key_suffix(env_key)
    keys_to_remove = [env_key]
    if spec is not None and spec.extra_env_key:
        keys_to_remove.append(spec.extra_env_key)
    elif spec is None:
        keys_to_remove.extend([f"{prefix}_BASE_URL", f"{prefix}_MODEL"])
    removed = remove_env_keys(env_file, keys_to_remove)
    _sync_provider_order(env_file, max_apis)
    if removed:
        output_fn(f"{label} key removed.")
    else:
        output_fn(f"{label} key is not set.")
    effective_active = _effective_active_keys(env_file)
    for line in format_key_notice(effective_active, max_apis=max_apis):
        output_fn(line)
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ra.ai automatic onboarding and key manager")
    parser.add_argument("--root", default=str(REPO_ROOT))
    parser.add_argument("--env-file", default="")
    parser.add_argument("--max-apis", type=int, default=DEFAULT_MAX_APIS)
    parser.add_argument("--non-interactive", action="store_true")
    parser.add_argument("--with-clis", action="store_true")
    parser.add_argument("--bind-repo", default="")
    parser.add_argument("--list-keys", action="store_true")
    parser.add_argument("--set-key", default="")
    parser.add_argument("--remove-key", default="")
    return parser


async def _async_main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    root = Path(args.root).resolve()
    env_path = Path(args.env_file).resolve() if args.env_file else root / ".env"
    max_apis = max(1, args.max_apis)

    if args.list_keys:
        merged = dict(read_env_file(env_path))
        merged.update(os.environ)
        for line in list_keys_lines(merged, max_apis=max_apis):
            print(line)
        return 0
    if args.set_key:
        return set_provider_key(args.set_key, env_path, max_apis=max_apis)
    if args.remove_key:
        return remove_provider_key(args.remove_key, env_path, max_apis=max_apis)

    await run_setup_async(
        root=root,
        env_file=env_path,
        max_apis=max_apis,
        non_interactive=args.non_interactive,
        with_clis=args.with_clis,
        repo_message=args.bind_repo,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    return asyncio.run(_async_main(argv))


if __name__ == "__main__":
    raise SystemExit(main())
