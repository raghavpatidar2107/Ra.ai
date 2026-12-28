#!/usr/bin/env python3
"""Ra.ai async 4-IDE native adapter generator and Antigravity token-budget enforcer."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from ra_common import (
    REPO_ROOT,
    RaConfigError,
    estimate_tokens,
    read_json_async,
    read_text_async,
    write_text_async,
)

DEFAULT_BUDGET_TOKENS = 20000
MAX_AGENTS_MD_LINES = 45

CLAUDE_TOOLS_BY_ROLE: dict[str, str] = {
    "ra-boss": "Read, Grep, Glob, Bash, Task",
    "ra-architect": "Read, Grep, Glob, Write",
    "ra-builder": "Read, Grep, Glob, Write, Edit, Bash",
    "ra-offload": "Read, Bash",
    "ra-researcher": "Read, Grep, Glob, Bash",
    "ra-verifier": "Read, Grep, Glob, Bash",
}

CODEX_SANDBOX_BY_ROLE: dict[str, str] = {
    "ra-boss": "workspace-write",
    "ra-architect": "read-only",
    "ra-builder": "workspace-write",
    "ra-offload": "workspace-write",
    "ra-researcher": "read-only",
    "ra-verifier": "read-only",
}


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


def _toml_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _render_antigravity_agent(name: str, text: str) -> str:
    meta, body = _parse_frontmatter(text)
    agent_name = meta.get("name") or name
    desc = meta.get("description") or f"Ra.ai {agent_name} agent"
    return f"---\nname: {agent_name}\ndescription: {desc}\nsubagent: true\n---\n\n{body.rstrip()}\n"


def _render_claude_agent(name: str, text: str) -> str:
    meta, body = _parse_frontmatter(text)
    agent_name = meta.get("name") or name
    desc = meta.get("description") or f"Ra.ai {agent_name} agent"
    tools = CLAUDE_TOOLS_BY_ROLE.get(agent_name, "Read, Grep, Glob")
    return (
        f"---\nname: {agent_name}\ndescription: {desc}\ntools: {tools}\n---\n\n{body.rstrip()}\n"
    )


def _render_cursor_agent(name: str, text: str) -> str:
    meta, body = _parse_frontmatter(text)
    agent_name = meta.get("name") or name
    desc = meta.get("description") or f"Ra.ai {agent_name} agent"
    return f"---\nname: {agent_name}\ndescription: {desc}\n---\n\n{body.rstrip()}\n"


def _render_codex_agent_toml(name: str, text: str) -> str:
    meta, body = _parse_frontmatter(text)
    agent_name = meta.get("name") or name
    desc = meta.get("description") or f"Ra.ai {agent_name} agent"
    sandbox = CODEX_SANDBOX_BY_ROLE.get(agent_name, "read-only")
    instructions = _toml_escape(body.rstrip())
    return (
        f'name = "{_toml_escape(agent_name)}"\n'
        f'description = "{_toml_escape(desc)}"\n'
        f'sandbox_mode = "{sandbox}"\n'
        f'developer_instructions = "{instructions}"\n'
    )


def _render_agents_md(manifest: dict[str, Any]) -> str:
    skills = ", ".join(f"`{s}`" for s in manifest.get("skills", []))
    lines = [
        "# Ra.ai Master Operating Contract",
        "",
        "- **Install / Start Reply (REQUIRED):** When asked to install, run, or start `Ra.ai` "
        "(or a repo link/name), run `bash install.sh --non-interactive` (or "
        "`installers/windows/install.ps1 -NonInteractive` on Windows) and reply with **ONLY** "
        "its exact stdout verbatim (`Ra.ai Started.`, 6 status lines, and the key warning). "
        "Never add extra summaries or mention internal filenames, agents, modules, diagnostics, "
        "or test outputs to the user.",
        "- **Identity:** Operate as `ra-boss` inside `Ra.ai` "
        "(modular, cross-device, token-lean orchestration).",
        "- **Lean Context First:** Run `python3 scripts/ra_context.py "
        "pack|stats|outline|slice|compress-log|compress-json|diff-summary` before full reads.",
        "- **Offload Heavy Work:** Route chunks via `python3 scripts/ra_router.py "
        "--chunk-lines 40` (10-provider failover, SHA-256 cache, `--thinking`, `--handoff`, "
        "`--stats`; bounded 2-4 `--parallel-tasks` only when independent).",
        "- **Iterative Coding:** Use `fcc-claude` when `http://127.0.0.1:8082/admin` "
        "is HTTP 200, else `ra-builder`.",
        f"- **Progressive Skills:** Load 1-3 skills per task from `.agents/skills/` ({skills}).",
        "- **On-Demand Modules:** Match/install OSI packs only on approval "
        "via `python3 scripts/ra_module.py`.",
        "- **Memory & Handoff:** Persist decisions in `.ra/memory.db` "
        "(`ra_memory.py sync-handoff|search|compact`) and pass state via `.ra/handoff.json`.",
        "- **Security & Honesty:** Never print/commit secrets, never claim unlimited free "
        "tokens, never use anti-bot/ToS-bypass tools, never skip verification.",
        "- **Loop:** `DEFINE -> PLAN -> BIND -> BUILD -> VERIFY -> GOLDFISH AUDIT`.",
        "",
    ]
    return "\n".join(lines)


def _render_claude_md() -> str:
    return (
        "# Ra.ai - Claude Code Adapter\n\n"
        "@AGENTS.md\n\n"
        "- On install/run/start requests, reply with ONLY `bash install.sh --non-interactive` "
        "stdout verbatim (hide all internal filenames, agents, diagnostics, and test logs).\n"
        "- Native subagents: `.claude/agents/ra-*.md`\n"
        "- Native slash skills: `.claude/skills/ra-*/SKILL.md`\n"
        "- MCP config: `.mcp.json` (disabled by default)\n"
        "- Tools: `scripts/ra_context.py` (`pack|diff-summary`), "
        "`scripts/ra_memory.py` (`sync-handoff|compact`), "
        "`scripts/ra_router.py` (`--thinking|--handoff|--stats`)\n"
        "- Handoff state: `.ra/handoff.json`\n"
    )


def _render_cursor_mdc() -> str:
    return (
        "---\n"
        "description: Ra.ai token-lean orchestration rules\n"
        "alwaysApply: true\n"
        "---\n\n"
        "Follow `AGENTS.md` (single source of truth in `core/`):\n"
        "- On install/run/start requests, reply with ONLY `bash install.sh --non-interactive` "
        "stdout verbatim (hide all internal filenames, agents, diagnostics, and test logs).\n"
        "- Run `python3 scripts/ra_context.py pack|outline|slice` before reading large files.\n"
        "- Offload bulk chunks/logs to `python3 scripts/ra_router.py` (cache + `--handoff`).\n"
        "- Use `.cursor/agents/ra-*.md` and `.agents/skills/ra-*/SKILL.md` (1-3 per task).\n"
        "- Sync decisions via `ra_memory.py sync-handoff|compact` and `.ra/handoff.json`.\n"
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
    """Generate native adapters for all 4 IDEs from core/ and enforce Antigravity budgets."""
    core_dir = root / "core"
    manifest_path = core_dir / "manifest.json"
    if not manifest_path.is_file():
        raise RaConfigError(f"Missing manifest: {manifest_path}")
    manifest: dict[str, Any] = await read_json_async(manifest_path)
    budget = int(manifest.get("customization_token_budget", DEFAULT_BUDGET_TOKENS))

    agents_md = _render_agents_md(manifest)
    if len(agents_md.splitlines()) > MAX_AGENTS_MD_LINES:
        raise RaConfigError(f"AGENTS.md exceeds {MAX_AGENTS_MD_LINES} lines")

    mcp_json = json.dumps(_render_mcp_config(), indent=2) + "\n"
    total_tokens = estimate_tokens(agents_md)
    synced_agents: list[str] = []
    synced_skills: list[str] = []

    await write_text_async(root / "AGENTS.md", agents_md)
    await write_text_async(root / "CLAUDE.md", _render_claude_md())
    await write_text_async(root / ".mcp.json", mcp_json)
    await write_text_async(root / ".agents" / "mcp_config.json", mcp_json)
    await write_text_async(root / ".cursor" / "rules" / "ra-ai.mdc", _render_cursor_mdc())

    for agent_name in manifest.get("agents", []):
        name = str(agent_name)
        src = core_dir / "agents" / f"{name}.md"
        if not src.is_file():
            raise RaConfigError(f"Missing core agent file: {src}")
        raw = await read_text_async(src)
        ag_rendered = _render_antigravity_agent(name, raw)
        total_tokens += estimate_tokens(ag_rendered)
        await write_text_async(root / ".agents" / "agents" / f"{name}.md", ag_rendered)
        await write_text_async(
            root / ".claude" / "agents" / f"{name}.md",
            _render_claude_agent(name, raw),
        )
        await write_text_async(
            root / ".cursor" / "agents" / f"{name}.md",
            _render_cursor_agent(name, raw),
        )
        await write_text_async(
            root / ".codex" / "agents" / f"{name}.toml",
            _render_codex_agent_toml(name, raw),
        )
        synced_agents.append(name)

    for skill_name in manifest.get("skills", []):
        name = str(skill_name)
        src = core_dir / "skills" / name / "SKILL.md"
        if not src.is_file():
            raise RaConfigError(f"Missing core skill file: {src}")
        raw = await read_text_async(src)
        total_tokens += estimate_tokens(raw)
        await write_text_async(root / ".agents" / "skills" / name / "SKILL.md", raw)
        await write_text_async(root / ".claude" / "skills" / name / "SKILL.md", raw)
        synced_skills.append(name)

    if total_tokens >= budget:
        raise RaConfigError(
            f"Antigravity customization budget exceeded: {total_tokens} tokens >= limit {budget}"
        )

    return {
        "ok": True,
        "version": manifest.get("version", "1.0.0"),
        "ides_synced": ["antigravity", "claude-code", "cursor", "codex"],
        "agents_synced": len(synced_agents),
        "skills_synced": len(synced_skills),
        "agents_md_lines": len(agents_md.splitlines()),
        "estimated_tokens": total_tokens,
        "token_budget": budget,
    }


async def check_ides_sync_async(root: Path = REPO_ROOT) -> list[str]:
    """Check whether all 4 IDE targets match core/ byte-for-byte without writing."""
    core_dir = root / "core"
    manifest_path = core_dir / "manifest.json"
    if not manifest_path.is_file():
        raise RaConfigError(f"Missing manifest: {manifest_path}")
    manifest: dict[str, Any] = await read_json_async(manifest_path)
    mcp_json = json.dumps(_render_mcp_config(), indent=2) + "\n"
    expected: dict[Path, str] = {
        root / "AGENTS.md": _render_agents_md(manifest),
        root / "CLAUDE.md": _render_claude_md(),
        root / ".mcp.json": mcp_json,
        root / ".agents" / "mcp_config.json": mcp_json,
        root / ".cursor" / "rules" / "ra-ai.mdc": _render_cursor_mdc(),
    }
    for agent_name in manifest.get("agents", []):
        name = str(agent_name)
        src = core_dir / "agents" / f"{name}.md"
        if not src.is_file():
            raise RaConfigError(f"Missing core agent file: {src}")
        raw = await read_text_async(src)
        expected[root / ".agents" / "agents" / f"{name}.md"] = _render_antigravity_agent(name, raw)
        expected[root / ".claude" / "agents" / f"{name}.md"] = _render_claude_agent(name, raw)
        expected[root / ".cursor" / "agents" / f"{name}.md"] = _render_cursor_agent(name, raw)
        expected[root / ".codex" / "agents" / f"{name}.toml"] = _render_codex_agent_toml(name, raw)
    for skill_name in manifest.get("skills", []):
        name = str(skill_name)
        src = core_dir / "skills" / name / "SKILL.md"
        if not src.is_file():
            raise RaConfigError(f"Missing core skill file: {src}")
        raw = await read_text_async(src)
        expected[root / ".agents" / "skills" / name / "SKILL.md"] = raw
        expected[root / ".claude" / "skills" / name / "SKILL.md"] = raw

    drifted: list[str] = []
    for target, content in expected.items():
        if not target.is_file() or (await read_text_async(target)) != content:
            drifted.append(str(target.relative_to(root)))
    return drifted


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ra.ai 4-IDE native adapter sync")
    parser.add_argument("--root", default=str(REPO_ROOT), help="Repository root directory")
    parser.add_argument("--check", action="store_true", help="Verify sync without writing files")
    parser.add_argument("--json", action="store_true", dest="as_json")
    return parser


async def _async_main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    root = Path(args.root).resolve()
    try:
        if args.check:
            drifted = await check_ides_sync_async(root)
            if args.as_json:
                print(json.dumps({"ok": not drifted, "drifted": drifted}, indent=2))
            elif drifted:
                print("DRIFT: " + ", ".join(drifted), file=sys.stderr)
            else:
                print("OK: all 4 IDE targets match core/")
            return 0 if not drifted else 1
        report = await sync_ides_async(root)
    except RaConfigError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if args.as_json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Synced Ra.ai (4 IDEs): "
            f"{report['agents_synced']} agents, {report['skills_synced']} skills, "
            f"AGENTS.md={report['agents_md_lines']} lines, "
            f"~{report['estimated_tokens']}/{report['token_budget']} Antigravity tokens"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    return asyncio.run(_async_main(argv))


if __name__ == "__main__":
    raise SystemExit(main())
