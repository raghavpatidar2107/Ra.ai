# Cross-IDE Usage (`core/` → Adapters)

Run `python3 scripts/ra_sync_ides.py` to regenerate all IDE adapters from `core/`:

| IDE / Agent | Generated Files | Notes |
| :--- | :--- | :--- |
| **Google Antigravity** | `AGENTS.md`, `.agents/agents/`, `.agents/skills/`, `.agents/mcp_config.json` | Native workspace layout; uses `.agents/mcp_config.json` (never `.agents/mcps/`). |
| **Claude Code** | `CLAUDE.md` | Lean pointer referencing `AGENTS.md`, `ra_context.py`, `ra_memory.py`, `ra_router.py`. |
| **Cursor** | `.cursor/rules/ra-ai.mdc` | Valid MDC frontmatter with `alwaysApply: true`. |
| **Codex / OpenCode** | `AGENTS.md`, `.agents/skills/` | Reuses the open `AGENTS.md` + `SKILL.md` standard directly. |

Never edit generated files directly — update `core/` and re-run `python3 scripts/ra_sync_ides.py`.
