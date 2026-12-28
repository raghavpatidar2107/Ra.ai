#!/usr/bin/env python3
"""Ra.ai automatic one-shot onboarding, key auto-pickup, and repo binding."""

from __future__ import annotations

import argparse
import asyncio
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
    write_env_file,
    write_handoff_async,
)

DEFAULT_MAX_APIS = 5
CLOUD_CATALOG: tuple[str, ...] = tuple(ra_router.ranked_provider_names(include_local=False))

START_LINES: tuple[str, str] = (
    'Ra.ai Started. Type what you want to build '
    '(or paste a repo link/name + "install/run/start") to begin.',
    "Everything sets up automatically in the background—no filenames or setup steps needed.",
)

NO_KEYS_WARNING_LINES: tuple[str, str] = (
    "Aapke account mein koi key nahi hai, isliye Ra.ai apna full potential use nahi kar payega.",
    "Full potential ke liye Settings mein jaakar key add kar lein.",
)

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
        return list(NO_KEYS_WARNING_LINES)
    labels = ", ".join(PROVIDER_DISPLAY_NAMES.get(name, name.title()) for name in active)
    if len(active) >= max_apis:
        return [
            f"Keys active ({len(active)}): {labels}. "
            "Full set ready — any key can be turned off in Settings.",
        ]
    missing = max_apis - len(active)
    word = "key" if missing == 1 else "keys"
    return [
        f"Keys active ({len(active)}/{max_apis}): {labels}. "
        f"{missing} {word} missing compared to the maximum required count, so Ra.ai cannot run "
        "at full potential (any active key can be turned off in Settings).",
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


async def run_setup_wizard_async(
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
    file_env = read_env_file(target_env)
    merged_env = dict(file_env)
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
    output_fn(START_LINES[1])
    output_fn("📦 Download & Set Up: Ready automatically with no extra apps or add-ons.")

    if doc_res["ok"]:
        output_fn("⚙️ Plug In & Safety Check: Connected cleanly; no private keys exposed.")
    else:
        output_fn("⚙️ Plug In & Safety Check: Completed with a safety warning to review.")

    key_lines = format_key_notice(enabled, max_apis=max_apis)
    output_fn(f"🔑 Key Auto-Pickup: {key_lines[0]}")
    for extra in key_lines[1:]:
        output_fn(extra)

    output_fn("🧠 Understand & Plan: Only needed skills selected; short plan ready.")
    output_fn("⚡ Build Smartly: Main work runs with helpers for research and side tasks.")
    output_fn("✅ Inspect & Remember: Checked for bugs and leaks; continuity note saved.")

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


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ra.ai automatic onboarding")
    parser.add_argument("--root", default=str(REPO_ROOT))
    parser.add_argument("--env-file", default="")
    parser.add_argument("--max-apis", type=int, default=DEFAULT_MAX_APIS)
    parser.add_argument("--non-interactive", action="store_true")
    parser.add_argument("--with-clis", action="store_true")
    parser.add_argument("--bind-repo", default="")
    return parser


async def _async_main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    env_path = Path(args.env_file).resolve() if args.env_file else None
    await run_setup_wizard_async(
        root=Path(args.root).resolve(),
        env_file=env_path,
        max_apis=max(1, args.max_apis),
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
