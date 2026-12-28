# Ra.ai

A 100% free, **stdlib-only Python 3.12 async multi-agent orchestration framework** that installs and configures itself across **Linux, macOS, Windows, and Mobile/Cloud Web**, and syncs natively to **Antigravity, Claude Code, Cursor, and Codex/OpenCode**.

## Quick Start (All Devices & Users)

**Prerequisites:** Python 3.12+ and Git.

| Device / OS | 1-Line Clone + Install Command |
| :--- | :--- |
| Linux / WSL | `git clone https://github.com/raghavpatidar2107/Ra.ai.git && cd Ra.ai && bash install.sh` |
| macOS / Apple Silicon | `git clone https://github.com/raghavpatidar2107/Ra.ai.git && cd Ra.ai && bash installers/macos/install.sh` |
| Windows (PowerShell 7+) | `git clone https://github.com/raghavpatidar2107/Ra.ai.git; cd Ra.ai; pwsh -File installers/windows/install.ps1` |
| Mobile / Cloud Web (0-GPU) | `git clone https://github.com/raghavpatidar2107/Ra.ai.git && cd Ra.ai && bash installers/mobile-web/setup.sh` |

**Already cloned?** Run just the installer script for your device:

- Linux / WSL: `bash install.sh` (or `bash installers/linux/install.sh`)
- macOS / Apple Silicon: `bash installers/macos/install.sh`
- Windows (PowerShell 7+): `pwsh -File installers/windows/install.ps1`
- Mobile / Cloud Web (0-GPU): `bash installers/mobile-web/setup.sh`

**User Setup Options:**

- **New / 0-API user:** Just run the installer — everything works immediately without any API key.
- **Interactive terminal user:** The installer finishes core setup first, then automatically opens `python3 scripts/ra_setup.py`.
- **Non-interactive / AI-agent / CI:** `python3 scripts/ra_setup.py --non-interactive` (completes safely with zero prompts).
- **Optional CLI tools (`uv`, `claude`, `codex`, `opencode`, `fcc-server`):** `python3 scripts/ra_setup.py --with-clis`.

Every installer completes zero-key core setup (`ra_sync_ides.py` + `ra_doctor.py`) first, then automatically launches `python3 scripts/ra_setup.py` **only** inside an interactive terminal (never hangs AI agent shells).

## Modes

- **0-API Mode:** All 6 agents, 6 skills, 4-IDE native adapters, local `ra_context.py`, `ra_memory.py`, `ra_module.py`, and your IDE's built-in model (or local Ollama) work immediately.
- **Multi-API Failover Pool (10 Choices, Up to 5 Active):** Share one pooled failover chain across 9 no-card free cloud providers + optional Ollama, picking up all available keys automatically with instant cooldown failover (`.ra/provider_health.json`).

## How Agents Work (First Run)

Open the cloned `Ra.ai` folder directly in your preferred IDE/CLI — native adapters are already synced:

- **Antigravity:** Reads `AGENTS.md`, `.agents/agents/`, `.agents/skills/`, and `.agents/mcp_config.json`.
- **Claude Code / `fcc-claude`:** Reads `CLAUDE.md` (`@AGENTS.md`), `.claude/agents/`, `.claude/skills/`, and `.mcp.json`.
- **Cursor:** Reads `.cursor/rules/ra-ai.mdc`, `.cursor/agents/`, and `.agents/skills/`.
- **Codex CLI / OpenCode:** Reads `AGENTS.md`, `.codex/agents/*.toml`, and `.agents/skills/`.

Then give a single task (for example: *"Add a CSV export command with unit tests"*). `Ra.ai` executes the 6-agent flow (`DEFINE -> PLAN -> BIND -> BUILD -> VERIFY -> GOLDFISH AUDIT`):

1. `ra-boss` triages the task using 1–3 progressive skills (`ra-triage`, `ra-token-guard`, `ra-build-ship`).
2. `ra-architect` checks outlines via `ra_context.py` and writes a concise plan (asking at most 5 questions if unclear).
3. `ra-builder` edits code sequentially (using `fcc-claude` when `http://127.0.0.1:8082/admin` is HTTP 200).
4. `ra-offload` compresses bulk logs/JSON and routes chunks across the free failover pool — spinning up **2–4 bounded parallel helpers** (`--parallel-tasks`) *only* for truly independent subtasks, then shutting them down immediately.
5. `ra-researcher` fetches lawful public docs with citations when external context is needed.
6. `ra-verifier` runs an independent Goldfish audit (tests, coverage, secret scan, branding scan) before completion.

State persists cleanly across sessions in `.ra/memory.db` and `.ra/handoff.json`.

## Troubleshooting

| Issue | Fix |
| :--- | :--- |
| Python `< 3.12` | Install Python 3.12+ (`pyenv`, `brew install python@3.12`, or `uv python install 3.12`) and re-run the installer. |
| Windows PowerShell policy | Run `pwsh -ExecutionPolicy Bypass -File installers/windows/install.ps1` (or `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`). |
| API timeout / stale cooldown | Run `python3 scripts/ra_router.py --reset-health` and retry, or check `python3 scripts/ra_router.py --list-providers`. |
| Port `8082` conflict | Stop the conflicting process on `127.0.0.1:8082` (or run without `fcc-server` — `ra-builder` works directly). |

## What's Inside

- **6 Corporate Agents** (`core/agents/`): `ra-boss`, `ra-architect`, `ra-builder`, `ra-offload`, `ra-researcher`, `ra-verifier` (Goldfish Auditor)
- **6 Progressive Skills** (`core/skills/`): `ra-triage`, `ra-token-guard`, `ra-build-ship`, `ra-ui-craft`, `ra-media-studio`, `ra-code-audit`
- **4 Native IDE Syncs** (`scripts/ra_sync_ides.py`): `.agents/` (Antigravity), `.claude/` + `CLAUDE.md` + `.mcp.json` (Claude Code), `.cursor/` (Cursor), `.codex/agents/*.toml` (Codex CLI)
- **8 Stdlib-Only Async Scripts** (`scripts/`): `ra_common.py`, `ra_router.py`, `ra_setup.py`, `ra_context.py`, `ra_memory.py`, `ra_module.py`, `ra_sync_ides.py`, `ra_doctor.py`
- **10 On-Demand OSI Modules** (`modules/registry.json`): zero startup bloat; installed into `tools/venvs/<name>` only when requested.

## Honest Limits

`Ra.ai` does **not** claim unlimited free tokens or anti-bot social scraping. It maximizes real work per token through deterministic local compression (`ra_context.py`), SQLite FTS5 memory (`ra_memory.py`), compact `.ra/handoff.json` state, progressive skill loading (1-3 per task), bounded parallel helpers (2-4 max), and multi-provider free failover (`ra_router.py`).

## Common Commands

```bash
# Health, setup & IDE sync
python3 scripts/ra_doctor.py
python3 scripts/ra_setup.py
python3 scripts/ra_setup.py --non-interactive
python3 scripts/ra_setup.py --with-clis
python3 scripts/ra_sync_ides.py

# Multi-provider router, thinking, parallel helpers, cache & telemetry
python3 scripts/ra_router.py --list-providers
python3 scripts/ra_router.py --prompt "Reply with OK"
python3 scripts/ra_router.py --prompt "Reply with OK" --no-cache --handoff
python3 scripts/ra_router.py --thinking auto|off|low|medium|high --prompt "Design an API schema"
python3 scripts/ra_router.py --parallel-tasks tasks.json --max-workers 4 --thinking off
python3 scripts/ra_router.py --stats
python3 scripts/ra_router.py --reset-health

# Zero-token local context & diff tools
python3 scripts/ra_context.py stats scripts/ra_router.py
python3 scripts/ra_context.py outline scripts/ra_router.py
python3 scripts/ra_context.py slice scripts/ra_router.py 1 80
python3 scripts/ra_context.py compress-log app.log
python3 scripts/ra_context.py compress-json data.json
python3 scripts/ra_context.py diff-summary changes.diff

# Persistent SQLite FTS5 memory & compaction
python3 scripts/ra_memory.py add decision "Use stdlib-only Python 3.12 runtime" --tags arch
python3 scripts/ra_memory.py search "stdlib"
python3 scripts/ra_memory.py sync-handoff
python3 scripts/ra_memory.py compact --keep 200

# Optional isolated modules
python3 scripts/ra_module.py list
python3 scripts/ra_module.py match "duckdb analytics"
python3 scripts/ra_module.py install data
python3 scripts/ra_module.py uninstall data
```

## Managing Keys After Install

After the one-time install, you can add, change, remove, or view keys for any provider (`nvidia`, `gemini`, `groq`, `cerebras`, `mistral`, `openrouter`, `sambanova`, `cloudflare`, `zai`, `ollama`) anytime — input is masked and never echoed:

```bash
python3 scripts/ra_setup.py --list-keys
python3 scripts/ra_setup.py --set-key <provider>      # add or change a key
python3 scripts/ra_setup.py --remove-key <provider>   # remove a key
```

You can also add, update, or turn off keys anytime in **Settings** (`Environment / Network Secrets`).

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — System map, Mermaid graphs, failover pool & 4-IDE sync
- [docs/FREE_APIS.md](docs/FREE_APIS.md) — All 9 free cloud APIs + Ollama & limits
- [docs/CROSS_IDE.md](docs/CROSS_IDE.md) — Native parity guide for Antigravity, Claude Code, Cursor, Codex & OpenCode
- [installers/mobile-web/GUIDE.md](installers/mobile-web/GUIDE.md) — Antigravity Web Network Secrets guide

## License

MIT License — Copyright (c) 2026 Raghav Patidar
