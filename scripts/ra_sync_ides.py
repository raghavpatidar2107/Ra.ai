#!/usr/bin/env python3
"""Ra.ai Cross-IDE Adapter Sync.

Reads `core/` (single source of truth) and generates lean, valid adapters for:
- Antigravity: AGENTS.md (<45 lines), .agents/agents/, .agents/skills/, .agents/mcp_config.json
- Claude Code: CLAUDE.md
- Cursor: .cursor/rules/ra-ai.mdc
- Codex / OpenCode: shares AGENTS.md + .agents/skills/
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "core"

AGENTS_MD = """# Ra.ai Master Operating Contract

- **Identity:** You operate as `ra-boss` inside `Ra.ai` (modular, cross-device, token-lean orchestration).
- **Lean Context First:** Before reading full files, run `python3 scripts/ra_context.py outline|slice|compress-log|compress-json`.
- **Offload Heavy Work:** Send large analysis, batch drafting, and log summaries to `python3 scripts/ra_router.py --chunk-lines 40` (free-tier auto-failover).
- **Iterative Coding:** Use `fcc-claude` (when `http://127.0.0.1:8082` is healthy) or `ra-builder` for multi-file edits.
- **Progressive Skills:** Load only 1–3 relevant skills per task from `.agents/skills/` (`ra-triage`, `ra-token-guard`, `ra-build-ship`, `ra-ui-craft`, `ra-media-studio`, `ra-code-audit`).
- **On-Demand Modules:** Match and install optional OSI-licensed packs only on approval via `python3 scripts/ra_module.py`.
- **Memory & Handoff:** Store key decisions in `.ra/memory.db` (`scripts/ra_memory.py`) and pass compact state via `.ra/handoff.json`.
- **Security & Honesty:** Never print/commit secrets, never claim unlimited free tokens, never use anti-bot/ToS-bypass tools, and never skip real verification.
"""

CLAUDE_MD = """# Ra.ai — Claude Code Adapter

Follow the lean contract in `AGENTS.md` and keep changes minimal and verified.
- Context compression: `python3 scripts/ra_context.py`
- Local memory: `python3 scripts/ra_memory.py`
- Free-tier offload router: `python3 scripts/ra_router.py`
- Health check: `python3 scripts/ra_doctor.py`
- Shared handoff contract: `.ra/handoff.json`
"""

CURSOR_MDC = """---
description: Ra.ai lean multi-agent rules for Cursor
globs: ["**/*"]
alwaysApply: true
---

Follow `AGENTS.md`. Use `scripts/ra_context.py` before reading large files, `scripts/ra_router.py` for heavy free-tier offloading, and `scripts/ra_memory.py` for project decisions. Never print or commit secrets. Run real tests before claiming completion.
"""

MCP_CONFIG = {
    "mcpServers": {
        "context7": {
            "command": "npx",
            "args": ["-y", "@upstash/context7-mcp"],
            "disabled": True,
            "notes": "Enable only when live library documentation lookup is needed and Node/npx is available."
        }
    }
}


def sync_all() -> dict[str, int]:
    agents_src = CORE / "agents"
    skills_src = CORE / "skills"

    # 1. Antigravity AGENTS.md
    (ROOT / "AGENTS.md").write_text(AGENTS_MD.strip() + "\n", encoding="utf-8")

    # 2. .agents/agents/
    agents_dst = ROOT / ".agents" / "agents"
    agents_dst.mkdir(parents=True, exist_ok=True)
    agent_count = 0
    for src in sorted(agents_src.glob("*.md")):
        shutil.copy2(src, agents_dst / src.name)
        agent_count += 1

    # 3. .agents/skills/
    skills_dst = ROOT / ".agents" / "skills"
    skills_dst.mkdir(parents=True, exist_ok=True)
    skill_count = 0
    for src_dir in sorted(skills_src.iterdir()):
        if src_dir.is_dir() and (src_dir / "SKILL.md").is_file():
            target_dir = skills_dst / src_dir.name
            target_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_dir / "SKILL.md", target_dir / "SKILL.md")
            skill_count += 1

    # 4. .agents/mcp_config.json (never .agents/mcps/mcp_config.json)
    mcp_path = ROOT / ".agents" / "mcp_config.json"
    mcp_path.write_text(json.dumps(MCP_CONFIG, indent=2) + "\n", encoding="utf-8")

    # 5. Claude Code CLAUDE.md
    (ROOT / "CLAUDE.md").write_text(CLAUDE_MD.strip() + "\n", encoding="utf-8")

    # 6. Cursor .cursor/rules/ra-ai.mdc
    cursor_dir = ROOT / ".cursor" / "rules"
    cursor_dir.mkdir(parents=True, exist_ok=True)
    (cursor_dir / "ra-ai.mdc").write_text(CURSOR_MDC.strip() + "\n", encoding="utf-8")

    # Compute approx token overhead of AGENTS.md + .agents/
    total_bytes = (ROOT / "AGENTS.md").stat().st_size
    for d in (agents_dst, skills_dst):
        for p in d.rglob("*.md"):
            total_bytes += p.stat().st_size
    agents_md_lines = len((ROOT / "AGENTS.md").read_text(encoding="utf-8").splitlines())

    return {
        "agents_synced": agent_count,
        "skills_synced": skill_count,
        "agents_md_lines": agents_md_lines,
        "customization_bytes": total_bytes,
        "customization_approx_tokens": total_bytes // 4,
    }


def main() -> int:
    stats = sync_all()
    print(json.dumps(stats, indent=2))
    if stats["agents_md_lines"] >= 45:
        print("ERROR: AGENTS.md exceeds 45-line limit!", file=sys.stderr)
        return 1
    if stats["customization_approx_tokens"] >= 20000:
        print("ERROR: Customization overhead exceeds 20,000-token budget!", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
