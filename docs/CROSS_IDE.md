# One Team, Every IDE

Edit once inside `core/`, run `python3 scripts/ra_sync_ides.py`, and all 4 coding tools stay in sync automatically.

| Tool | What gets generated | Good to know |
| :--- | :--- | :--- |
| **Antigravity** | `AGENTS.md`, `.agents/agents/ra-*.md`, `.agents/skills/ra-*/SKILL.md`, `.agents/mcp_config.json` | Keeps `AGENTS.md < 45` lines and total footprint `< 20,000` tokens. |
| **Claude Code / `fcc-claude`** | `CLAUDE.md` (`@AGENTS.md`), `.claude/agents/ra-*.md`, `.claude/skills/ra-*/SKILL.md`, `.mcp.json` | Tight per-role `tools`, native `/ra-*` slash skills, 0 Antigravity token cost. |
| **Cursor** | `.cursor/rules/ra-ai.mdc`, `.cursor/agents/ra-*.md` (plus `.agents/skills/` natively) | `alwaysApply: true` MDC rule, 0 Antigravity token cost. |
| **Codex CLI / OpenCode** | `AGENTS.md`, `.codex/agents/ra-*.toml` (plus `.agents/skills/` natively) | Safe per-role `sandbox_mode`: `read-only` for planning/research/audits, `workspace-write` for building/offload. |

## Keeping MCP Lean

Both `.agents/mcp_config.json` and `.mcp.json` ship with `context7` turned off by default so you don't burn startup tokens or duplicate Chrome MCP servers.
