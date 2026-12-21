# Ra.ai v2.0 Architecture

## Orchestration Flow

```mermaid
flowchart TD
    User["User / IDE Request"] --> Boss["ra-boss (Triage + Gates)"]
    Boss --> Arch["ra-architect (SPEC / DESIGN)"]
    Boss --> Builder["ra-builder (fcc-claude / Edits)"]
    Boss --> Offload["ra-offload (ra_router.py)"]
    Boss --> Research["ra-researcher (Lawful Public Docs)"]
    Builder --> Verify["ra-verifier (Goldfish Auditor)"]
    Offload --> Verify
    Research --> Verify
    Verify --> Mem[".ra/memory.db (FTS5) + .ra/handoff.json"]
```

## Module Dependency Graph

```mermaid
flowchart LR
    common["scripts/ra_common.py"]
    router["scripts/ra_router.py"]
    setup["scripts/ra_setup.py"]
    ctx["scripts/ra_context.py"]
    mem["scripts/ra_memory.py"]
    mod["scripts/ra_module.py"]
    sync["scripts/ra_sync_ides.py"]
    doc["scripts/ra_doctor.py"]

    router --> common
    ctx --> common
    mem --> common
    mod --> common
    sync --> common
    doc --> common
    doc --> router
    doc --> sync
    setup --> common
    setup --> router
    setup --> sync
    setup --> doc
```

## File Inventory

| Path | Purpose |
| :--- | :--- |
| `core/manifest.json` | Single source of truth: v2.0.0 metadata, 6 agents, 6 skills, 20k token budget |
| `core/agents/ra-*.md` | 6 corporate role definitions synced to IDEs |
| `core/skills/ra-*/SKILL.md` | 6 progressive skill packs (load 1–3 per task) |
| `scripts/ra_common.py` | Shared exceptions, `SECRET_PAT`, JSON redacting logger, `retry_async`, proxy-safe HTTP/FS/SQLite/subprocess |
| `scripts/ra_router.py` | Async multi-provider free failover router, RAM-tiered Ollama, `--probe`, `:free` enforcement |
| `scripts/ra_setup.py` | Zero-friction onboarding wizard (non-interactive safe, masked input, live probing, priority ordering) |
| `scripts/ra_context.py` | Async AST/heading outline, line slicer, log dedup, JSON/JSONL schema compressor |
| `scripts/ra_memory.py` | Async SQLite FTS5/BM25 memory with guaranteed connection closing |
| `scripts/ra_module.py` | Async isolated module manager (no `shell=True`, path-traversal guard, OSI policy) |
| `scripts/ra_sync_ides.py` | Generates `AGENTS.md`, `.agents/`, `CLAUDE.md`, `.cursor/rules/ra-ai.mdc` under budget |
| `scripts/ra_doctor.py` | Concurrent health check (OS/RAM/GPU, `:8082` retry, providers, CLIs, sync, secret scan) |
| `modules/registry.json` | 10 OSI-licensed on-demand packs (none pre-installed) |
| `modules/security_policy.json` | OSI allowlist + hard-reject blocklist |
| `installers/*` | Linux/WSL, macOS, Windows PowerShell 7+, and 0-GPU Mobile/Cloud Web installers |
| `tests/test_*.py` | Automated suite enforcing `>=90%` branch coverage across `scripts/` |

## Design Principles

- **Stdlib-only runtime:** Zero third-party dependencies in `scripts/`.
- **Async with proxy safety:** Uses `asyncio.to_thread` around stdlib `urllib.request`, `sqlite3`, and filesystem ops so HTTP proxy secret swapping works transparently.
- **No `shell=True`:** All subprocesses run via `asyncio.create_subprocess_exec` with `shlex.split` and validated names.
- **Zero-bias Goldfish audit:** `ra-verifier` re-runs quality gates, coverage, and secret scans independently before delivery.
