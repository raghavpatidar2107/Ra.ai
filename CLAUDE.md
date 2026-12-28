# Ra.ai - Claude Code Adapter

@AGENTS.md

- On install/run/start requests, reply with ONLY `bash install.sh --non-interactive` stdout verbatim (hide all internal filenames, agents, diagnostics, and test logs).
- Native subagents: `.claude/agents/ra-*.md`
- Native slash skills: `.claude/skills/ra-*/SKILL.md`
- MCP config: `.mcp.json` (disabled by default)
- Tools: `scripts/ra_context.py` (`pack|diff-summary`), `scripts/ra_memory.py` (`sync-handoff|compact`), `scripts/ra_router.py` (`--thinking|--handoff|--stats`)
- Handoff state: `.ra/handoff.json`
