#!/usr/bin/env python3
"""Ra.ai v2.0 async cross-IDE adapter generator and token-budget enforcer."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from ra_common import REPO_ROOT, RaConfigError, read_json_async, read_text_async, write_text_async

DEFAULT_BUDGET_TOKENS = 20000
MAX_AGENTS_MD_LINES = 45


def estimate_tokens(text: str) -> int:
    """Deterministic ~4-chars-per-token upper estimate."""
    return (len(text) + 3) // 4


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}, text
    raw_fm = text[4:end]
    body = text[end + 5 :].lstrip("\n")
    meta: dict[str, str] = {}
    for line in raw_fm.splitlines():
        if ":" in line:
            key, val = line.split(":", 1)
            meta[key.strip()] = val.strip().strip('"').strip("'")
    return meta, body


def _render_antigravity_agent(name: str, text: str) -> str:
    meta, body = _parse_frontmatter(text)
    agent_name = meta.get("name") or name
    desc = meta.get("description") or f"Ra.ai {agent_name} agent"
    return f"---\nname: {agent_name}\ndescription: {desc}\nsubagent: true\n---\n\n{body.rstrip()}\n"


def _render_agents_md(manifest: dict[str, Any]) -> str:
    version = str(manifest.get("version", "2.0.0"))
    skills = ", ".join(f"`{s}`" for s in manifest.get("skills", []))
    lines = [
        f"# Ra.ai v{version} Master Operating Contract",
        "",
        "- **Identity:** Operate as `ra-boss` inside `Ra.ai` (modular, cross-device, token-lean orchestration).",
        "- **Lean Context First:** Before reading full files, run `python3 scripts/ra_context.py outline|slice|compress-log|compress-json`.",
        "- **Offload Heavy Work:** Send bulk analysis, batch drafts, and log summaries to `python3 scripts/ra_router.py --chunk-lines 40`.",
        "- **Iterative Coding:** Use `fcc-claude` (when `http://127.0.0.1:8082/admin` is HTTP 200) or `ra-builder` for multi-file edits.",
        f"- **Progressive Skills:** Load only 1–3 relevant skills per task from `.agents/skills/` ({skills}).",
        "- **On-Demand Modules:** Match and install optional OSI packs only on approval via `python3 scripts/ra_module.py`.",
        "- **Memory & Handoff:** Store key decisions in `.ra/memory.db` (`scripts/ra_memory.py`) and pass state via `.ra/handoff.json`.",
        "- **Security & Honesty:** Never print/commit secrets, never claim unlimited free tokens, never use anti-bot/ToS-bypass tools, never skip verification.",
        "- **Loop:** `DEFINE -> PLAN -> BIND -> BUILD -> VERIFY -> GOLDFISH AUDIT` (zero-bias fresh-eyes check).",
        "",
    ]
    return "\n".join(lines)


def _render_claude_md(manifest: dict[str, Any]) -> str:
    version = str(manifest.get("version", "2.0.0"))
    return (
        f"# Ra.ai v{version} — Claude Code Adapter\n\n"
        "Read [AGENTS.md](AGENTS.md) as the master operating contract.\n"
        "- Agents: `.agents/agents/` (source of truth: `core/agents/`)\n"
        "- Skills: `.agents/skills/` (load 1–3 per task)\n"
        "- Context & offload: `scripts/ra_context.py`, `scripts/ra_router.py`, `scripts/ra_memory.py`\n"
        "- Handoff state: `.ra/handoff.json`\n"
    )


def _render_cursor_mdc(manifest: dict[str, Any]) -> str:
    version = str(manifest.get("version", "2.0.0"))
    return (
        "---\n"
        f"description: Ra.ai v{version} token-lean orchestration rules\n"
        "alwaysApply: true\n"
        "---\n\n"
        "Follow `AGENTS.md` (single source of truth in `core/`):\n"
        "- Run `python3 scripts/ra_context.py` before reading large files.\n"
        "- Offload bulk chunks/logs to `python3 scripts/ra_router.py`.\n"
        "- Load only 1–3 relevant skills from `.agents/skills/`.\n"
        "- Persist key decisions in `.ra/memory.db` and handoffs in `.ra/handoff.json`.\n"
        "- Never print/commit secrets or skip real verification.\n"
    )


def _render_mcp_config() -> dict[str, Any]:
    return {
        "mcpServers": {
            "context7": {
                "command": "npx",
                "args": ["-y", "@upstash/context7-mcp"],
                "disabled": True,
            }
        }
    }


async def sync_ides_async(root: Path = REPO_ROOT) -> dict[str, Any]:
    """Generate all IDE adapters from core/ and enforce token & line budgets."""
    core_dir = root / "core"
    manifest_path = core_dir / "manifest.json"
    if not manifest_path.is_file():
        raise RaConfigError(f"Missing manifest: {manifest_path}")
    manifest: dict[str, Any] = await read_json_async(manifest_path)
    budget = int(manifest.get("customization_token_budget", DEFAULT_BUDGET_TOKENS))

    agents_md = _render_agents_md(manifest)
    if len(agents_md.splitlines()) > MAX_AGENTS_MD_LINES:
        raise RaConfigError(f"AGENTS.md exceeds {MAX_AGENTS_MD_LINES} lines")

    total_tokens = estimate_tokens(agents_md)
    synced_agents: list[str] = []
    synced_skills: list[str] = []

    await write_text_async(root / "AGENTS.md", agents_md)
    await write_text_async(root / "CLAUDE.md", _render_claude_md(manifest))
    await write_text_async(root / ".cursor" / "rules" / "ra-ai.mdc", _render_cursor_mdc(manifest))
    await write_text_async(
        root / ".agents" / "mcp_config.json",
        json.dumps(_render_mcp_config(), indent=2) + "\n",
    )

    for agent_name in manifest.get("agents", []):
        src = core_dir / "agents" / f"{agent_name}.md"
        if not src.is_file():
            raise RaConfigError(f"Missing core agent file: {src}")
        raw = await read_text_async(src)
        rendered = _render_antigravity_agent(str(agent_name), raw)
        total_tokens += estimate_tokens(rendered)
        await write_text_async(root / ".agents" / "agents" / f"{agent_name}.md", rendered)
        synced_agents.append(str(agent_name))

    for skill_name in manifest.get("skills", []):
        src = core_dir / "skills" / str(skill_name) / "SKILL.md"
        if not src.is_file():
            raise RaConfigError(f"Missing core skill file: {src}")
        raw = await read_text_async(src)
        total_tokens += estimate_tokens(raw)
        await write_text_async(root / ".agents" / "skills" / str(skill_name) / "SKILL.md", raw)
        synced_skills.append(str(skill_name))

    if total_tokens >= budget:
        raise RaConfigError(
            f"Customization budget exceeded: {total_tokens} tokens >= limit {budget}"
        )

    return {
        "ok": True,
        "version": manifest.get("version", "2.0.0"),
        "agents_synced": len(synced_agents),
        "skills_synced": len(synced_skills),
        "agents_md_lines": len(agents_md.splitlines()),
        "estimated_tokens": total_tokens,
        "token_budget": budget,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ra.ai cross-IDE adapter sync")
    parser.add_argument("--root", default=str(REPO_ROOT), help="Repository root directory")
    parser.add_argument("--json", action="store_true", dest="as_json")
    return parser


async def _async_main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        report = await sync_ides_async(Path(args.root).resolve())
    except RaConfigError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if args.as_json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Synced Ra.ai v{report['version']}: "
            f"{report['agents_synced']} agents, {report['skills_synced']} skills, "
            f"AGENTS.md={report['agents_md_lines']} lines, "
            f"~{report['estimated_tokens']}/{report['token_budget']} tokens"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    return asyncio.run(_async_main(argv))


if __name__ == "__main__":
    raise SystemExit(main())
