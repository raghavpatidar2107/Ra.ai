# Ra.ai - Claude Code Adapter

@AGENTS.md

- Native subagents: `.claude/agents/ra-*.md`
- Native slash skills: `.claude/skills/ra-*/SKILL.md`
- MCP config: `.mcp.json` (disabled by default)
- Tools: `scripts/ra_context.py` (`pack|diff-summary`), `scripts/ra_memory.py` (`sync-handoff|compact`), `scripts/ra_router.py` (`--thinking|--handoff|--stats`)
- Handoff state: `.ra/handoff.json`
