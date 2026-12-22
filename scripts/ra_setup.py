#!/usr/bin/env python3
"""Ra.ai zero-friction automated onboarding & 10-provider Power+Token setup wizard."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import os
import shutil
import sys
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import ra_doctor
import ra_router
import ra_sync_ides
from ra_common import (
    REPO_ROOT,
    RaProviderError,
    RaTimeoutError,
    http_request_async,
    read_env_file,
    write_env_file,
)

DEFAULT_MAX_APIS = 5
OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"
OPTIONAL_CLIS: tuple[str, ...] = ("uv", "claude", "codex", "opencode", "fcc-server")

CLOUD_CATALOG: tuple[str, ...] = tuple(ra_router.ranked_provider_names(include_local=False))


def print_noninteractive_box(out: Callable[[str], None] = print) -> None:
    """Print concise guidance for non-interactive AI agent / cloud shells."""
    out("+----------------------------------------------------------------------+")
    out("| Ra.ai core setup complete (non-interactive shell detected).          |")
    out("| Local terminal wizard: python3 scripts/ra_setup.py                   |")
    out("| Cloud/Web: Antigravity -> Settings -> Environment -> Network Secrets |")
    out("| Top keys: CEREBRAS | NVIDIA | GEMINI | GROQ | MISTRAL | OPENROUTER   |")
    out("+----------------------------------------------------------------------+")


def detect_configured_providers(env: dict[str, str]) -> list[str]:
    """Return configured cloud providers ranked by descending Power+Token score."""
    found: list[str] = []
    for name in CLOUD_CATALOG:
        spec = ra_router.PROVIDERS[name]
        if ra_router._is_provider_configured(spec, env):
            found.append(name)
    return found


def rank_by_power_token(providers: list[str]) -> list[str]:
    """Sort a subset of provider names by descending composite Power+Token score."""
    return sorted(
        providers,
        key=lambda n: (-ra_router.PROVIDERS[n].power_token_score, n),
    )


async def fetch_live_free_catalog_async(timeout: float = 5.0) -> list[dict[str, Any]]:
    """Run read-only reachability check for OpenRouter :free & return ranked catalog."""
    openrouter_free_count = 0
    try:
        resp = await http_request_async(OPENROUTER_MODELS_URL, method="GET", timeout=timeout)
        if resp.status == 200:
            data = json.loads(resp.body)
            models = data.get("data", []) if isinstance(data, dict) else []
            openrouter_free_count = sum(
                1 for m in models if isinstance(m, dict) and str(m.get("id", "")).endswith(":free")
            )
    except (RaProviderError, RaTimeoutError, json.JSONDecodeError, OSError):
        openrouter_free_count = 0

    rows: list[dict[str, Any]] = []
    for name in CLOUD_CATALOG:
        spec = ra_router.PROVIDERS[name]
        row: dict[str, Any] = {
            "name": name,
            "env_key": spec.env_key,
            "default_model": spec.default_model,
            "power_score": spec.power_score,
            "token_score": spec.token_score,
            "power_token_score": spec.power_token_score,
            "signup_url": spec.signup_url,
            "notes": spec.notes,
        }
        if name == "openrouter" and openrouter_free_count > 0:
            row["live_free_models"] = openrouter_free_count
        rows.append(row)
    return rows


def parse_provider_selection(raw: str, allowed: list[str], limit: int) -> list[str]:
    """Parse comma-separated provider names or 1-based indices up to limit."""
    tokens = [t.strip().lower() for t in raw.split(",") if t.strip()]
    selected: list[str] = []
    for tok in tokens:
        candidate = ""
        if tok.isdigit():
            idx = int(tok) - 1
            if 0 <= idx < len(allowed):
                candidate = allowed[idx]
        elif tok in allowed:
            candidate = tok
        if candidate and candidate not in selected:
            selected.append(candidate)
        if len(selected) >= limit:
            break
    return selected


def parse_priority_order(raw: str, providers: list[str]) -> list[str]:
    """Reorder providers according to comma-separated input, preserving missing items."""
    if not raw.strip():
        return rank_by_power_token(providers)
    chosen = parse_provider_selection(raw, providers, len(providers))
    for p in providers:
        if p not in chosen:
            chosen.append(p)
    return chosen


def detect_optional_clis() -> dict[str, bool]:
    """Detect optional CLI tools without modifying the host."""
    return {cli: shutil.which(cli) is not None for cli in OPTIONAL_CLIS}


async def run_setup_wizard_async(
    *,
    root: Path = REPO_ROOT,
    env_file: Path | None = None,
    max_apis: int = DEFAULT_MAX_APIS,
    non_interactive: bool = False,
    with_clis: bool = False,
    input_fn: Callable[[str], str] = input,
    secret_fn: Callable[[str], str] = getpass.getpass,
    output_fn: Callable[[str], None] = print,
    open_browser_fn: Callable[[str], bool] = webbrowser.open,
    probe_fn: Callable[[str, dict[str, str]], Any] | None = None,
) -> dict[str, Any]:
    """Run the Ra.ai setup wizard across interactive and non-interactive shells."""
    target_env = env_file if env_file is not None else root / ".env"
    if non_interactive or not (sys.stdin.isatty() and sys.stdout.isatty()):
        print_noninteractive_box(output_fn)
        return {"mode": "non-interactive", "env_file": str(target_env), "added": []}

    effective_probe = probe_fn or (lambda p, e: ra_router.probe_provider_async(p, env=e))
    file_env = read_env_file(target_env)
    merged_env = dict(file_env)
    merged_env.update(os.environ)

    output_fn("=== Ra.ai Setup Wizard ===")
    output_fn("SECURITY: Never paste API keys into an AI chat window.")
    output_fn("Keys entered here use masked input and save to .env (chmod 600).")

    existing = detect_configured_providers(merged_env)
    updates: dict[str, str] = {}
    added: list[str] = []
    probe_results: list[dict[str, Any]] = []

    if len(existing) == max_apis:
        output_fn(
            f"Detected {len(existing)}/{max_apis} active providers (ranked): "
            f"{', '.join(existing)}"
        )
        raw_order = input_fn("Priority order (blank uses optimal Power+Token ranking): ")
        order = parse_priority_order(raw_order, existing)
        updates["RA_PROVIDER_ORDER"] = ",".join(order)
        updates["RA_MAX_PROVIDERS"] = str(max_apis)
    elif len(existing) > max_apis:
        output_fn(
            f"Detected {len(existing)} providers (max={max_apis}, ranked): "
            f"{', '.join(existing)}"
        )
        raw_pick = input_fn(f"Select up to {max_apis} providers in priority order: ")
        selected = parse_provider_selection(raw_pick, existing, max_apis) or existing[:max_apis]
        updates["RA_PROVIDER_ORDER"] = ",".join(selected)
        updates["RA_MAX_PROVIDERS"] = str(max_apis)
    else:
        remaining = max_apis - len(existing)
        output_fn(
            f"Connected: {', '.join(existing) if existing else 'none'} "
            f"({len(existing)}/{max_apis} active slots, {remaining} remaining)."
        )
        want_add = input_fn("Add free provider API key(s) now? [y/N]: ").strip().lower()
        if want_add not in {"y", "yes"}:
            output_fn(
                "Skipping API keys. Note: you miss free cloud offload & automatic failover."
            )
            output_fn(
                "Core tools (ra_context, ra_memory, ra_module) and IDE model/Ollama still work."
            )
            updates["RA_MAX_PROVIDERS"] = str(max_apis)
        else:
            mode = input_fn(
                "Choose mode: (1) Manual fast add  (2) Live free API finder [1/2]: "
            ).strip()
            available = [name for name in CLOUD_CATALOG if name not in existing]
            if mode == "2":
                catalog = await fetch_live_free_catalog_async()
                output_fn("Verified free cloud catalog (ranked by Power+Token score):")
                for idx, row in enumerate(catalog, start=1):
                    extra = (
                        f" | {row['live_free_models']} :free models"
                        if "live_free_models" in row
                        else ""
                    )
                    output_fn(
                        f"  {idx}. {row['name']} [{row['power_token_score']}] "
                        f"({row['default_model']}) - {row['signup_url']}{extra}"
                    )
                open_ans = input_fn("Open signup URLs in browser? [y/N]: ").strip().lower()
                if open_ans in {"y", "yes"}:
                    for name in available[:remaining]:
                        open_browser_fn(ra_router.PROVIDERS[name].signup_url)

            raw_pick = input_fn(
                f"Pick up to {remaining} provider(s) from [{', '.join(available)}]: "
            )
            chosen = parse_provider_selection(raw_pick, available, remaining)
            for name in chosen:
                spec = ra_router.PROVIDERS[name]
                key_val = secret_fn(f"Enter {spec.env_key} (masked, blank to skip): ").strip()
                if not key_val:
                    continue
                updates[spec.env_key] = key_val
                merged_env[spec.env_key] = key_val
                if spec.extra_env_key:
                    extra_val = input_fn(f"Enter {spec.extra_env_key}: ").strip()
                    if extra_val:
                        updates[spec.extra_env_key] = extra_val
                        merged_env[spec.extra_env_key] = extra_val
                added.append(name)
                probe_res = await effective_probe(name, merged_env)
                probe_results.append(probe_res)
                if isinstance(probe_res, dict) and probe_res.get("ok"):
                    model_id = str(probe_res.get("model", ""))
                    if model_id:
                        updates[f"RA_MODEL_{name.upper()}"] = model_id
                    output_fn(
                        f"  [OK] {name} -> {model_id} ({probe_res.get('latency_ms', 0)} ms)"
                    )
                else:
                    output_fn(f"  [WARN] {name} probe failed; key saved for later retry.")

            final_list = rank_by_power_token([*existing, *added])[:max_apis]
            if final_list:
                updates["RA_PROVIDER_ORDER"] = ",".join(final_list)
            updates["RA_MAX_PROVIDERS"] = str(max_apis)

    if updates:
        write_env_file(target_env, updates)

    cli_status = detect_optional_clis()
    if with_clis:
        output_fn("Optional CLI status:")
        for cli, present in cli_status.items():
            output_fn(f"  {cli:<12} {'installed' if present else 'not installed'}")
        output_fn(
            "Note: GUI IDEs like Cursor download separately and read .cursor/rules/ra-ai.mdc."
        )

    sync_res = await ra_sync_ides.sync_ides_async(root)
    doc_res = await ra_doctor.run_doctor_async(root, env=merged_env)
    output_fn(
        f"Sync: 4 IDEs ({sync_res['agents_synced']} agents, {sync_res['skills_synced']} skills, "
        f"~{sync_res['estimated_tokens']}/{sync_res['token_budget']} tokens) | "
        f"Doctor: {'PASS' if doc_res['ok'] else 'FAIL'}"
    )
    return {
        "mode": "interactive",
        "env_file": str(target_env),
        "added": added,
        "probes": probe_results,
        "provider_order": updates.get("RA_PROVIDER_ORDER", ""),
        "clis": cli_status,
        "doctor_ok": doc_res["ok"],
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ra.ai onboarding & API setup wizard")
    parser.add_argument("--root", default=str(REPO_ROOT))
    parser.add_argument("--env-file", default="", help="Override target .env path")
    parser.add_argument("--max-apis", type=int, default=DEFAULT_MAX_APIS)
    parser.add_argument("--non-interactive", action="store_true")
    parser.add_argument("--with-clis", action="store_true")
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
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    return asyncio.run(_async_main(argv))


if __name__ == "__main__":
    raise SystemExit(main())
