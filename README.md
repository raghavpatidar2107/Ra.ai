# Ra.ai

**Modular, cross-device multi-agent orchestration framework** built for lean token usage, deterministic local tooling, and multi-provider free-tier auto-failover.

## Highlights
- **Single Source of Truth (`core/`):** 6 original agents (`ra-boss`, `ra-architect`, `ra-builder`, `ra-offload`, `ra-researcher`, `ra-verifier`) + 6 lean `SKILL.md` packages synced to Antigravity, Claude Code, Cursor, and Codex/OpenCode.
- **Zero-Token Engine (`scripts/`):** AST/heading outlines, numbered slices, log deduplication, JSON schema compression (`ra_context.py`), and local SQLite FTS5/BM25 memory (`ra_memory.py`).
- **Auto-Failover Router (`scripts/ra_router.py`):** Stdlib-only multi-provider router supporting NVIDIA NIM, Google AI Studio, Groq, OpenRouter (`:free` enforced), Cloudflare Workers AI, Z.ai, Vaaya, and optional local Ollama. Falls back to `reasoning_content` and never exits `0` on empty output.
- **Isolated On-Demand Packs (`modules/`):** `scripts/ra_module.py` enforces `security_policy.json` (allowed OSI licenses, blocklist) and installs pinned packages into `tools/venvs/<name>` with one-command rollback.
- **Honest Limits:** Ra.ai does **not** create unlimited free tokens. It maximizes useful output per token within real provider quotas and device hardware limits.

## Quick Start by Device
| Platform | Command |
| :--- | :--- |
| Auto-detect | `bash install.sh` |
| Linux / WSL | `bash installers/linux/install.sh` |
| macOS (Intel / Apple Silicon) | `bash installers/macos/install.sh` |
| Windows (PowerShell 7+) | `pwsh -File installers/windows/install.ps1` |
| Mobile / Cloud Web (0-GPU) | `bash installers/mobile-web/setup.sh` |

## Common Commands
```bash
python3 scripts/ra_doctor.py
python3 scripts/ra_router.py --list-providers
python3 scripts/ra_router.py --prompt "Reply with OK"
python3 scripts/ra_context.py outline scripts/ra_router.py
python3 scripts/ra_memory.py add --topic "arch" --text "Use isolated venvs"
python3 scripts/ra_module.py list
python3 -m unittest discover -s tests -v
```

## License
MIT © 2026 Raghav Patidar
