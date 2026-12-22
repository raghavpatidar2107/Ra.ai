# Cross-IDE Native Parity Guide (`Ra.ai`)

Run `python3 scripts/ra_sync_ides.py` after editing anything inside `core/`.

| IDE / CLI | Native Generated Artifacts | Token / Scope Notes |
| :--- | :--- | :--- |
| **Antigravity** | `AGENTS.md`, `.agents/agents/ra-*.md`, `.agents/skills/ra-*/SKILL.md`, `.agents/mcp_config.json` | Root `AGENTS.md` `<45` lines; `.agents/` + `AGENTS.md` `<20,000` tokens. |
| **Claude Code / `fcc-claude`** | `CLAUDE.md` (`@AGENTS.md`), `.claude/agents/ra-*.md`, `.claude/skills/ra-*/SKILL.md`, `.mcp.json` | Least-privilege `tools` per role; native `/ra-*` slash skills; 0 Antigravity token cost. |
| **Cursor** | `.cursor/rules/ra-ai.mdc`, `.cursor/agents/ra-*.md` (+ reads `.agents/skills/` natively) | `alwaysApply: true` MDC rule; 0 Antigravity token cost. |
| **Codex CLI / OpenCode** | `AGENTS.md`, `.codex/agents/ra-*.toml` (+ reads `.agents/skills/` natively) | Per-role `sandbox_mode` (`read-only` for architect/researcher/verifier; `workspace-write` for boss/builder/offload). |

## MCP Note

Both `.agents/mcp_config.json` and `.mcp.json` ship with `context7` disabled by default to prevent startup token bloat and duplicate Chrome MCP servers.
