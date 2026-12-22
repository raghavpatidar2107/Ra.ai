# Ra.ai

A 100% free, **stdlib-only Python 3.12 async multi-agent orchestration framework** that installs and configures itself across **Linux, macOS, Windows, and Mobile/Cloud Web**, and syncs natively to **Antigravity, Claude Code, Cursor, and Codex/OpenCode**.

## Quick Start (1 Command per OS)

| Platform | Command |
| :--- | :--- |
| Linux / WSL | `bash install.sh` |
| macOS / Apple Silicon | `bash installers/macos/install.sh` |
| Windows (PowerShell 7+) | `pwsh -File installers/windows/install.ps1` |
| Mobile / Cloud Web (0-GPU) | `bash installers/mobile-web/setup.sh` |

Every installer completes zero-key core setup (`ra_sync_ides.py` + `ra_doctor.py`) first, then automatically launches `python3 scripts/ra_setup.py` **only** inside an interactive terminal (never hangs AI agent shells).

## Modes

- **0-API Mode:** All 6 agents, 6 skills, 4-IDE native adapters, local `ra_context.py`, `ra_memory.py`, `ra_module.py`, and your IDE's built-in model (or local Ollama) work immediately.
- **Multi-API Failover Pool (10 Choices, Up to 5 Active):** Share one pooled failover chain across 9 no-card free cloud providers + optional Ollama, ranked automatically by **Power+Token composite score** with instant cooldown failover (`.ra/provider_health.json`).

## What's Inside

- **6 Corporate Agents** (`core/agents/`): `ra-boss`, `ra-architect`, `ra-builder`, `ra-offload`, `ra-researcher`, `ra-verifier` (Goldfish Auditor)
- **6 Progressive Skills** (`core/skills/`): `ra-triage`, `ra-token-guard`, `ra-build-ship`, `ra-ui-craft`, `ra-media-studio`, `ra-code-audit`
- **4 Native IDE Syncs** (`scripts/ra_sync_ides.py`): `.agents/` (Antigravity), `.claude/` + `CLAUDE.md` + `.mcp.json` (Claude Code), `.cursor/` (Cursor), `.codex/agents/*.toml` (Codex CLI)
- **8 Stdlib-Only Async Scripts** (`scripts/`): `ra_common.py`, `ra_router.py`, `ra_setup.py`, `ra_context.py`, `ra_memory.py`, `ra_module.py`, `ra_sync_ides.py`, `ra_doctor.py`
- **10 On-Demand OSI Modules** (`modules/registry.json`): zero startup bloat; installed into `tools/venvs/<name>` only when requested.

## Honest Limits

`Ra.ai` does **not** claim unlimited free tokens or anti-bot social scraping. It maximizes real work per token through deterministic local compression (`ra_context.py`), SQLite FTS5 memory (`ra_memory.py`), compact `.ra/handoff.json` state, progressive skill loading (1-3 per task), bounded parallel helpers (2-4 max), and Power+Token multi-provider free failover (`ra_router.py`).

## Common Commands

```bash
python3 scripts/ra_doctor.py
python3 scripts/ra_setup.py
python3 scripts/ra_router.py --list-providers
python3 scripts/ra_router.py --prompt "Reply with OK"
python3 scripts/ra_router.py --parallel-tasks tasks.json --max-workers 4
python3 scripts/ra_router.py --reset-health
python3 scripts/ra_context.py outline scripts/ra_router.py
python3 scripts/ra_memory.py add decision "Use stdlib-only Python 3.12 runtime" --tags arch
python3 scripts/ra_module.py list
python3 scripts/ra_sync_ides.py
```

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — System map, Mermaid graphs, Power+Token failover & 4-IDE sync
- [docs/FREE_APIS.md](docs/FREE_APIS.md) — All 9 free cloud APIs + Ollama, Power+Token scores & limits
- [docs/CROSS_IDE.md](docs/CROSS_IDE.md) — Native parity guide for Antigravity, Claude Code, Cursor, Codex & OpenCode
- [installers/mobile-web/GUIDE.md](installers/mobile-web/GUIDE.md) — Antigravity Web Network Secrets guide

## License

MIT License — Copyright (c) 2026 Raghav Patidar
