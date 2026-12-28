#!/usr/bin/env python3
"""Ra.ai concurrent async health diagnostics, secret scan, and branding audit."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import shutil
import sys
import time
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import ra_router
import ra_sync_ides
from ra_common import (
    BRAND_VERSION_PAT,
    REPO_ROOT,
    SECRET_PAT,
    RaProviderError,
    RaTimeoutError,
    RetryPolicy,
    detect_host_ram_gib,
    estimate_tokens,
    http_request_async,
    load_env_with_defaults,
    read_json_async,
    retry_async,
)

EXCLUDED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".ra",
        "tools",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "htmlcov",
        "node_modules",
    }
)
EXCLUDED_FILES: frozenset[str] = frozenset({".env"})
TEXT_EXTS: frozenset[str] = frozenset(
    {
        ".py",
        ".md",
        ".mdc",
        ".json",
        ".toml",
        ".sh",
        ".ps1",
        ".txt",
        ".yaml",
        ".yml",
        ".example",
    }
)
CHECK_CLIS: tuple[str, ...] = (
    "uv",
    "git",
    "node",
    "rg",
    "ffmpeg",
    "claude",
    "codex",
    "opencode",
    "fcc-server",
    "fcc-claude",
)


def _iter_repo_text_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDED_DIRS]
        base = Path(dirpath)
        for fname in filenames:
            if fname in EXCLUDED_FILES or fname.endswith(".log"):
                continue
            fpath = base / fname
            if (
                fpath.suffix.lower() not in TEXT_EXTS
                and fname not in {".gitignore", ".env.example"}
            ):
                continue
            files.append(fpath)
    files.sort()
    return files


def scan_repo_secrets(root: Path = REPO_ROOT) -> list[str]:
    """Scan repository text files for leaked secret patterns (returns rel paths)."""
    hits: list[str] = []
    for fpath in _iter_repo_text_files(root):
        try:
            content = fpath.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if SECRET_PAT.search(content):
            hits.append(str(fpath.relative_to(root)))
    return hits


def scan_repo_branding(root: Path = REPO_ROOT) -> list[str]:
    """Fail if forbidden legacy version branding appears in any tracked text file."""
    hits: list[str] = []
    for fpath in _iter_repo_text_files(root):
        try:
            content = fpath.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if BRAND_VERSION_PAT.search(content):
            hits.append(str(fpath.relative_to(root)))
    return hits


async def probe_fcc_server_async(url: str = "http://127.0.0.1:8082/admin") -> dict[str, Any]:
    """Probe local fcc-server admin endpoint with a brief retry."""

    async def _check() -> int:
        resp = await http_request_async(url, method="GET", timeout=3.0)
        if resp.status >= 500:
            raise RaProviderError(f"fcc-server HTTP {resp.status}", retryable=True)
        return resp.status

    try:
        status = await retry_async(
            _check,
            policy=RetryPolicy(attempts=2, base_delay=0.1, max_delay=0.3, jitter=0.0),
        )
        return {"ok": status == 200, "status": status, "url": url}
    except (RaProviderError, RaTimeoutError) as exc:
        return {"ok": False, "status": 0, "url": url, "error": str(exc)}


async def check_ide_sync_async(root: Path = REPO_ROOT) -> dict[str, Any]:
    """Verify all 4 native IDE adapter layouts and Antigravity token budget."""
    required = [
        root / "AGENTS.md",
        root / "CLAUDE.md",
        root / ".mcp.json",
        root / ".agents" / "mcp_config.json",
        root / ".cursor" / "rules" / "ra-ai.mdc",
    ]
    required_dirs = [
        root / ".agents" / "agents",
        root / ".agents" / "skills",
        root / ".claude" / "agents",
        root / ".claude" / "skills",
        root / ".cursor" / "agents",
        root / ".codex" / "agents",
    ]
    missing = [str(p.relative_to(root)) for p in required if not p.is_file()]
    missing.extend(str(d.relative_to(root)) for d in required_dirs if not d.is_dir())

    agents_md_lines = 0
    total_tokens = 0
    budget = ra_sync_ides.DEFAULT_BUDGET_TOKENS
    manifest_path = root / "core" / "manifest.json"
    if manifest_path.is_file():
        manifest = await read_json_async(manifest_path)
        budget = int(manifest.get("customization_token_budget", budget))

    if (root / "AGENTS.md").is_file():
        text = (root / "AGENTS.md").read_text(encoding="utf-8", errors="replace")
        agents_md_lines = len(text.splitlines())
        total_tokens += estimate_tokens(text)

    for folder in (root / ".agents" / "agents", root / ".agents" / "skills"):
        if folder.is_dir():
            for md in folder.rglob("*.md"):
                total_tokens += estimate_tokens(md.read_text(encoding="utf-8", errors="replace"))

    ok = (
        not missing
        and agents_md_lines <= ra_sync_ides.MAX_AGENTS_MD_LINES
        and total_tokens < budget
    )
    return {
        "ok": ok,
        "missing": missing,
        "agents_md_lines": agents_md_lines,
        "estimated_tokens": total_tokens,
        "token_budget": budget,
    }


def detect_gpu_hint() -> bool:
    """Best-effort check for NVIDIA/Apple GPU tooling without subprocesses."""
    return shutil.which("nvidia-smi") is not None or (
        platform.system() == "Darwin" and platform.machine() == "arm64"
    )


async def run_doctor_async(
    root: Path = REPO_ROOT,
    *,
    fcc_url: str = "http://127.0.0.1:8082/admin",
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Run all health checks concurrently and return a structured report."""
    effective_env = env if env is not None else load_env_with_defaults(root / ".env")
    fcc_task = asyncio.create_task(probe_fcc_server_async(fcc_url))
    ide_task = asyncio.create_task(check_ide_sync_async(root))
    secret_task = asyncio.create_task(asyncio.to_thread(scan_repo_secrets, root))
    brand_task = asyncio.create_task(asyncio.to_thread(scan_repo_branding, root))
    health_task = asyncio.create_task(
        ra_router.load_health_async(root / ".ra" / "provider_health.json")
    )
    metrics_task = asyncio.create_task(
        ra_router.load_metrics_async(root / ".ra" / "metrics.json")
    )
    cache_task = asyncio.create_task(
        ra_router.load_cache_async(root / ".ra" / "router_cache.json")
    )

    fcc_info, ide_info, secret_hits, brand_hits, health = await asyncio.gather(
        fcc_task,
        ide_task,
        secret_task,
        brand_task,
        health_task,
    )
    metrics, cache = await asyncio.gather(metrics_task, cache_task)

    now = time.time()
    configured_providers = ra_router.resolve_candidate_providers(effective_env, health=health)
    cooling = {
        name: int(ra_router._cooldown_remaining(health, name, now))
        for name in configured_providers
        if ra_router._cooldown_remaining(health, name, now) > 0.0
    }
    clis = {cli: shutil.which(cli) is not None for cli in CHECK_CLIS}
    ram_gib = round(detect_host_ram_gib(), 1)
    efficiency = {**metrics, "cache_entries": len(cache)}
    state_info = {
        "memory_db": (root / ".ra" / "memory.db").is_file(),
        "handoff_json": (root / ".ra" / "handoff.json").is_file(),
    }

    return {
        "ok": bool(ide_info["ok"] and not secret_hits and not brand_hits),
        "system": {
            "os": platform.system(),
            "arch": platform.machine(),
            "python": platform.python_version(),
            "cpu_count": os.cpu_count() or 1,
            "ram_gib": ram_gib,
            "gpu_detected": detect_gpu_hint(),
        },
        "fcc_server": fcc_info,
        "providers_configured": configured_providers,
        "providers_cooling": cooling,
        "clis": clis,
        "ide_sync": ide_info,
        "efficiency": efficiency,
        "state": state_info,
        "secret_scan": {"ok": len(secret_hits) == 0, "hits": secret_hits},
        "brand_scan": {"ok": len(brand_hits) == 0, "hits": brand_hits},
    }


def _format_human_report(report: dict[str, Any]) -> str:
    sys_info = report["system"]
    fcc = report["fcc_server"]
    ide = report["ide_sync"]
    sec = report["secret_scan"]
    brand = report["brand_scan"]
    eff = report.get("efficiency", {})
    installed_clis = [k for k, v in report["clis"].items() if v]
    sec_label = "PASS (0 hits)" if sec["ok"] else f"FAIL ({len(sec['hits'])} hits)"
    brand_label = "PASS (0 hits)" if brand["ok"] else f"FAIL ({len(brand['hits'])} hits)"
    cool_count = len(report.get("providers_cooling", {}))
    lines = [
        "=== Ra.ai Doctor ===",
        f"Host: {sys_info['os']} {sys_info['arch']} | Python {sys_info['python']} | "
        f"{sys_info['cpu_count']} CPU | {sys_info['ram_gib']} GiB RAM | "
        f"GPU={'yes' if sys_info['gpu_detected'] else 'no'}",
        f"fcc-server ({fcc['url']}): {'UP (200)' if fcc['ok'] else 'DOWN (optional)'}",
        f"Active providers: {', '.join(report['providers_configured']) or 'none'} "
        f"(cooling: {cool_count})",
        f"Installed CLIs: {', '.join(installed_clis) or 'none'}",
        f"4-IDE sync: {'OK' if ide['ok'] else 'FAIL'} | "
        f"AGENTS.md={ide['agents_md_lines']} lines | "
        f"~{ide['estimated_tokens']}/{ide['token_budget']} tokens",
        f"Cache/telemetry: entries={eff.get('cache_entries', 0)} | "
        f"hits={eff.get('cache_hits', 0)} | saved~{eff.get('est_tokens_saved', 0)} tok",
        f"Secret scan: {sec_label}",
        f"Branding scan: {brand_label}",
        f"Overall: {'PASS' if report['ok'] else 'FAIL'}",
    ]
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ra.ai health doctor")
    parser.add_argument("--root", default=str(REPO_ROOT))
    parser.add_argument("--fcc-url", default="http://127.0.0.1:8082/admin")
    parser.add_argument("--json", action="store_true", dest="as_json")
    return parser


async def _async_main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    report = await run_doctor_async(Path(args.root).resolve(), fcc_url=args.fcc_url)
    if args.as_json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_human_report(report))
    return 0 if report["ok"] else 1


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    return asyncio.run(_async_main(argv))


if __name__ == "__main__":
    raise SystemExit(main())
