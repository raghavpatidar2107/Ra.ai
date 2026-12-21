# Ra.ai v2.0

A 100% original, **stdlib-only Python 3.12 async multi-agent orchestration framework** that installs and configures itself across **Linux, macOS, Windows, and Mobile/Cloud Web**, and syncs natively to **Antigravity, Claude Code, Cursor, and Codex/OpenCode**.

## Quick Start (1 Command per OS)

| Platform | Command |
| :--- | :--- |
| Linux / WSL | `bash install.sh` |
| macOS / Apple Silicon | `bash installers/macos/install.sh` |
| Windows (PowerShell 7+) | `pwsh -File installers/windows/install.ps1` |
| Mobile / Cloud Web (0-GPU) | `bash installers/mobile-web/setup.sh` |

Every installer completes zero-key core setup (`ra_sync_ides.py` + `ra_doctor.py`) first, then automatically opens `python3 scripts/ra_setup.py` **only** when running inside an interactive terminal (never hangs AI agent shells).

## What's Inside

- **6 Corporate Agents** (`core/agents/`): `ra-boss`, `ra-architect`, `ra-builder`, `ra-offload`, `ra-researcher`, `ra-verifier` (Goldfish Auditor)
- **6 Progressive Skills** (`core/skills/`): `ra-triage`, `ra-token-guard`, `ra-build-ship`, `ra-ui-craft`, `ra-media-studio`, `ra-code-audit`
- **8 Stdlib-Only Async Scripts** (`scripts/`): `ra_common.py`, `ra_router.py`, `ra_setup.py`, `ra_context.py`, `ra_memory.py`, `ra_module.py`, `ra_sync_ides.py`, `ra_doctor.py`
- **10 On-Demand OSI Modules** (`modules/registry.json`): zero startup bloat; installed into `tools/venvs/<name>` only when requested.

## Honest Limits

`Ra.ai` does **not** claim unlimited free tokens or anti-bot social scraping. It maximizes real work per token through deterministic local compression (`ra_context.py`), SQLite FTS5 memory (`ra_memory.py`), progressive skill loading (1–3 per task), bounded chunking, and multi-provider free-tier failover (`ra_router.py`).

## Common Commands

```bash
python3 scripts/ra_doctor.py
python3 scripts/ra_setup.py
python3 scripts/ra_router.py --list-providers
python3 scripts/ra_router.py --prompt "Reply with OK"
python3 scripts/ra_context.py outline scripts/ra_router.py
python3 scripts/ra_memory.py add decision "Use stdlib-only Python 3.12 runtime" --tags arch
python3 scripts/ra_module.py list
python3 scripts/ra_sync_ides.py
```

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — File inventory, Mermaid graphs, async design
- [docs/FREE_APIS.md](docs/FREE_APIS.md) — Verified Dec 2026 no-card free providers & limits
- [docs/CROSS_IDE.md](docs/CROSS_IDE.md) — Antigravity, Claude Code, Cursor, Codex/OpenCode guides
- [installers/mobile-web/GUIDE.md](installers/mobile-web/GUIDE.md) — Antigravity Web Network Secrets guide

## License

MIT License — Copyright (c) 2026 Raghav Patidar
