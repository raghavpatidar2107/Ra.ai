# Ra.ai v2.0.0 — Claude Code Adapter

Read [AGENTS.md](AGENTS.md) as the master operating contract.
- Agents: `.agents/agents/` (source of truth: `core/agents/`)
- Skills: `.agents/skills/` (load 1–3 per task)
- Context & offload: `scripts/ra_context.py`, `scripts/ra_router.py`, `scripts/ra_memory.py`
- Handoff state: `.ra/handoff.json`
