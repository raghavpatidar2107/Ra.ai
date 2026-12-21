#!/usr/bin/env python3
"""Ra.ai Full Health Check (non-secret diagnostics)."""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRET_PAT = re.compile(r"(\bnvapi-|\bghp_|\bgithub_pat_|\bsk-|\bAIza|\bgsk_|Bearer [A-Za-z0-9._-]{10,})")


def check_fcc_server() -> str:
    try:
        with urllib.request.urlopen("http://127.0.0.1:8082/admin", timeout=3) as resp:
            return f"HTTP {resp.status}"
    except Exception:  # noqa: BLE001
        return "unreachable"


def scan_secrets(root: Path) -> int:
    hits = 0
    skip_dirs = {".git", "tools", "__pycache__", "node_modules"}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs]
        for fname in filenames:
            if fname in (".env", "test_secret_scan.py", "ra_doctor.py") or fname.endswith(".log"):
                continue
            p = Path(dirpath) / fname
            if p.parent.name == "ra-code-audit" and fname == "SKILL.md":
                continue
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if SECRET_PAT.search(txt):
                hits += 1
    return hits


def main() -> int:
    providers = [
        ("nvidia", "NVIDIA_API_KEY"),
        ("google", "GEMINI_API_KEY"),
        ("groq", "GROQ_API_KEY"),
        ("openrouter", "OPENROUTER_API_KEY"),
        ("cloudflare", "CLOUDFLARE_API_TOKEN"),
        ("zai", "ZAI_API_KEY"),
        ("vaaya", "VAAYA_API_KEY"),
    ]
    configured = [name for name, env in providers if os.environ.get(env, "").strip()]

    agents_dir = ROOT / ".agents" / "agents"
    skills_dir = ROOT / ".agents" / "skills"
    mcp_cfg = ROOT / ".agents" / "mcp_config.json"
    agents_md = ROOT / "AGENTS.md"

    custom_bytes = 0
    if agents_md.is_file():
        custom_bytes += agents_md.stat().st_size
    for d in (agents_dir, skills_dir):
        if d.is_dir():
            for p in d.rglob("*.md"):
                custom_bytes += p.stat().st_size
    approx_tokens = custom_bytes // 4

    report = {
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "python": sys.version.split()[0],
        "gpu_present": shutil.which("nvidia-smi") is not None,
        "tools": {t: shutil.which(t) is not None for t in ("git", "gh", "uv", "node", "docker", "claude", "fcc-claude")},
        "fcc_server_8082": check_fcc_server(),
        "configured_free_providers": configured,
        "ide_configs": {
            "AGENTS.md": agents_md.is_file(),
            ".agents/mcp_config.json": mcp_cfg.is_file(),
            "CLAUDE.md": (ROOT / "CLAUDE.md").is_file(),
            ".cursor/rules/ra-ai.mdc": (ROOT / ".cursor" / "rules" / "ra-ai.mdc").is_file(),
            "customization_approx_tokens": approx_tokens,
            "under_20k_budget": approx_tokens < 20000,
        },
        "secret_scan_hits": scan_secrets(ROOT),
    }
    print(json.dumps(report, indent=2))
    return 0 if report["secret_scan_hits"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
