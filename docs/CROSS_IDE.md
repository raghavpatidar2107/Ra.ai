# Cross-IDE Setup Guide (`Ra.ai` v2.0)

Run `python3 scripts/ra_sync_ides.py` after editing anything inside `core/`.

| IDE / Agent | Generated Files | How to Use |
| :--- | :--- | :--- |
| **Antigravity** | `AGENTS.md`, `.agents/agents/*.md`, `.agents/skills/*/SKILL.md`, `.agents/mcp_config.json` | Automatically loaded from workspace root (<45 lines, <20k tokens). |
| **Claude Code / `fcc-claude`** | `CLAUDE.md`, `AGENTS.md` | Automatically reads `CLAUDE.md`. Launch `fcc-claude` when `http://127.0.0.1:8082/admin` returns HTTP 200. |
| **Cursor** | `.cursor/rules/ra-ai.mdc` | Automatically applied (`alwaysApply: true`). Download Cursor GUI separately. |
| **Codex / OpenCode** | `AGENTS.md` | Automatically reads root `AGENTS.md` operating contract. |

## MCP Configuration Note

Workspace MCP lives strictly at `.agents/mcp_config.json` with `context7` disabled by default to avoid startup token bloat and duplicate Chrome MCP servers.
