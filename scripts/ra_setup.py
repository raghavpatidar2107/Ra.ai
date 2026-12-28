#!/usr/bin/env python3
"""Ra.ai automatic one-shot onboarding, key auto-pickup, and repo binding."""

from __future__ import annotations

import argparse
import asyncio
import getpass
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
CLOUD_CATALOG: tuple[str, ...] = tuple(ra_router.catalog_provider_names(include_local=False))

START_LINES: tuple[str, ...] = ("Ra.ai, Started",)

NO_KEYS_WARNING_LINES: tuple[str, str] = (
    "No keys were found in your account, so Ra.ai cannot run at full potential.",
    "Go to Settings to add a key for full potential.",
)
ACTIVE_KEYS_WARNING = "Active keys are used by Ra.ai."
MANAGE_KEYS_LINE = "You can add, remove, or replace a key now and anytime."

PROVIDER_DISPLAY_NAMES: dict[str, str] = {
    "cerebras": "Cerebras",
    "nvidia": "NVIDIA",
    "google": "Gemini",
    "groq": "Groq",
    "mistral": "Mistral",
    "openrouter": "OpenRouter",
    "sambanova": "SambaNova",
    "cloudflare": "Cloudflare",
    "zai": "Z.ai",
}

_REPO_INTENT_PAT = re.compile(r"\b(?:install|run|start)\b", re.IGNORECASE)
_REPO_URL_PAT = re.compile(
    r"https?://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?(?:\s|$)"
)
_REPO_SLUG_PAT = re.compile(r"\b([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)\b")


def detect_configured_providers(env: dict[str, str]) -> list[str]:
    """Auto-detect all AI provider keys available in the environment and .env."""
    found: list[str] = []
    for name in CLOUD_CATALOG:
        spec = ra_router.PROVIDERS[name]
        if ra_router._is_provider_configured(spec, env):
            found.append(name)
    return found


def format_key_notice(active: list[str], max_apis: int = DEFAULT_MAX_APIS) -> list[str]:
    """Return user-facing key status lines with zero internal filenames or secrets."""
    if not active:
        return [*NO_KEYS_WARNING_LINES, MANAGE_KEYS_LINE]
    labels = ", ".join(PROVIDER_DISPLAY_NAMES.get(name, name.title()) for name in active)
    if len(active) >= max_apis:
        return [
            f"Keys active ({len(active)}): {labels}. Full set ready.",
            ACTIVE_KEYS_WARNING,
            MANAGE_KEYS_LINE,
        ]
    missing = max_apis - len(active)
    word = "key" if missing == 1 else "keys"
    return [
        f"Keys active ({len(active)}/{max_apis}): {labels}. "
        f"{missing} {word} missing compared to the maximum required count, so Ra.ai cannot run "
        "at full potential.",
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


def _effective_active_providers(env_file: Path) -> list[str]:
    """Return active providers combining local .env with process environment."""
    merged = dict(read_env_file(env_file))
    merged.update(os.environ)
    return detect_configured_providers(merged)


def _clear_provider_cooldown_sync(provider: str, env_file: Path) -> None:
    """Clear stale cooldown entries for a provider immediately after key add/replace."""
    health_path = env_file.parent / ".ra" / "provider_health.json"
    if not health_path.is_file():
        return
    try:
        import json

        data = json.loads(health_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return
        prefix = f"{provider}:"
        cleaned = {k: v for k, v in data.items() if k != provider and not k.startswith(prefix)}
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

    active = detect_configured_providers(merged_env)
    enabled = active[:max_apis] if max_apis > 0 else active

    updates: dict[str, str] = {"RA_MAX_PROVIDERS": str(max(max_apis, len(enabled)))}
    if enabled:
        updates["RA_PROVIDER_ORDER"] = ",".join(enabled)
    write_env_file(target_env, updates)

    sync_res = await ra_sync_ides.sync_ides_async(root)
    doc_res = await ra_doctor.run_doctor_async(root, env=merged_env)

    handoff_path = root / ".ra" / "handoff.json"
    bound_repo = await bind_repo_if_requested_async(repo_message, handoff_path=handoff_path)

    output_fn(START_LINES[0])
    for line in format_key_notice(enabled, max_apis=max_apis):
        output_fn(line)

    if not doc_res["ok"]:
        output_fn("Completed with a safety warning to review.")

    if bound_repo:
        output_fn(f"Repo bound permanently for this project: {bound_repo}")

    return {
        "mode": "non-interactive" if non_interactive else "auto",
        "env_file": str(target_env),
        "active_providers": enabled,
        "missing_keys": max(0, max_apis - len(enabled)),
        "bound_repo": bound_repo,
        "sync_ok": bool(sync_res["ok"]),
        "doctor_ok": bool(doc_res["ok"]),
    }


def _resolve_provider_name(raw: str) -> str | None:
    clean = raw.strip().lower()
    if clean == "gemini":
        clean = "google"
    if clean in CLOUD_CATALOG:
        return clean
    return None


def _sync_provider_order(env_file: Path, max_apis: int) -> list[str]:
    merged = dict(read_env_file(env_file))
    active = detect_configured_providers(merged)
    if active:
        write_env_file(
            env_file,
            {
                "RA_PROVIDER_ORDER": ",".join(active),
                "RA_MAX_PROVIDERS": str(max(max_apis, len(active))),
            },
        )
    else:
        remove_env_keys(env_file, ["RA_PROVIDER_ORDER"])
    return active


def list_keys_lines(env: dict[str, str], max_apis: int = DEFAULT_MAX_APIS) -> list[str]:
    """Return user-facing active/not-set key lines without exposing secrets or internals."""
    active = detect_configured_providers(env)
    lines = list(format_key_notice(active, max_apis=max_apis))
    for name in CLOUD_CATALOG:
        label = PROVIDER_DISPLAY_NAMES.get(name, name.title())
        status = "active" if name in active else "not set"
        lines.append(f"- {label}: {status}")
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
    """Add or update an AI provider key securely via masked input."""
    name = _resolve_provider_name(provider)
    if name is None:
        choices = ", ".join(PROVIDER_DISPLAY_NAMES.get(p, p) for p in CLOUD_CATALOG)
        output_fn(f"Unknown provider '{provider}'. Choose one of: {choices}")
        return 1
    spec = ra_router.PROVIDERS[name]
    label = PROVIDER_DISPLAY_NAMES.get(name, name.title())
    prompt_secret = secret_fn or getpass.getpass
    prompt_input = input_fn or input
    value = prompt_secret(f"Enter {label} key (hidden input): ").strip()
    if not value:
        output_fn("No key entered; nothing changed.")
        return 1
    updates: dict[str, str] = {spec.env_key: value}
    if spec.extra_env_key:
        extra = prompt_input(f"Enter {label} account ID: ").strip()
        if not extra:
            output_fn("Account ID is required; nothing changed.")
            return 1
        updates[spec.extra_env_key] = extra
    existed = bool(read_env_file(env_file).get(spec.env_key, "").strip())
    write_env_file(env_file, updates)
    active = _sync_provider_order(env_file, max_apis)
    _clear_provider_cooldown_sync(name, env_file)
    effective_active = _effective_active_providers(env_file) or active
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
    """Remove an AI provider key (and optional companion ID) from local settings."""
    name = _resolve_provider_name(provider)
    if name is None:
        choices = ", ".join(PROVIDER_DISPLAY_NAMES.get(p, p) for p in CLOUD_CATALOG)
        output_fn(f"Unknown provider '{provider}'. Choose one of: {choices}")
        return 1
    spec = ra_router.PROVIDERS[name]
    label = PROVIDER_DISPLAY_NAMES.get(name, name.title())
    keys_to_remove = [spec.env_key]
    if spec.extra_env_key:
        keys_to_remove.append(spec.extra_env_key)
    removed = remove_env_keys(env_file, keys_to_remove)
    _sync_provider_order(env_file, max_apis)
    if removed:
        output_fn(f"{label} key removed.")
    else:
        output_fn(f"{label} key was not set.")
    effective_active = _effective_active_providers(env_file)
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
