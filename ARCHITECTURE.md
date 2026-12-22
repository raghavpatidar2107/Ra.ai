# Ra.ai Architecture

## Orchestration & Bounded Parallel Helper Flow

```mermaid
flowchart TD
    User["User / IDE Request"] --> Boss["ra-boss (Sequential-First Triage)"]
    Boss --> Arch["ra-architect (SPEC / DESIGN)"]
    Boss --> Builder["ra-builder (fcc-claude / Edits)"]
    Boss --> Offload["ra-offload (ra_router.py)"]
    Boss --> Research["ra-researcher (Lawful Public Docs)"]
    Offload -. "Independent Only (2-4 max)" .-> Pool["Power+Token Failover Pool (.ra/provider_health.json)"]
    Builder --> Verify["ra-verifier (Goldfish Auditor)"]
    Pool --> Verify
    Research --> Verify
    Verify --> State[".ra/memory.db (FTS5) + .ra/handoff.json"]
```

## 4-IDE Native Sync Graph

```mermaid
flowchart LR
    Core["core/ (6 agents + 6 skills + manifest.json)"] --> Sync["scripts/ra_sync_ides.py"]
    Sync --> AG["Antigravity: AGENTS.md + .agents/"]
    Sync --> CC["Claude Code: CLAUDE.md + .claude/ + .mcp.json"]
    Sync --> CU["Cursor: .cursor/rules/ra-ai.mdc + .cursor/agents/"]
    Sync --> CX["Codex/OpenCode: AGENTS.md + .codex/agents/*.toml"]
```

## Power+Token Failover Flow

```mermaid
flowchart LR
    Req["Task Prompt"] --> Rank["Sort Active Keys by Power+Token Score"]
    Rank --> Skip["Skip Providers in Cooldown (.ra/provider_health.json)"]
    Skip --> Call["Call Top Healthy Provider"]
    Call -- "200 OK + non-empty" --> Out["Return Result"]
    Call -- "401/403 (1800s) | 402/429 (300s/Retry-After) | 5xx/Timeout (120s)" --> Cool["Record Cooldown Atomically"]
    Cool --> Next["Failover Immediately to Next Healthy Provider"]
```

## Module Dependency Graph

| Script | Responsibility |
| :--- | :--- |
| `scripts/ra_common.py` | Exceptions, `SECRET_PAT`, `BRAND_VERSION_PAT`, JSON redacting logger, `retry_async`, proxy-safe HTTP/FS/SQLite/subprocess, atomic `.ra/handoff.json` |
| `scripts/ra_router.py` | 10-provider catalog (9 cloud + Ollama), Power+Token scoring, `.ra/provider_health.json` cooldown failover, bounded `2-4` `--parallel-tasks` |
| `scripts/ra_setup.py` | Automated onboarding wizard (0-API, `<max`, `==max`, `>max`, live finder, Power+Token auto-ranking, masked `chmod 600` `.env`) |
| `scripts/ra_context.py` | Zero-token async AST/heading outline, line slicer, log deduplicator, JSON/JSONL schema compressor |
| `scripts/ra_memory.py` | Zero-token async SQLite FTS5/BM25 memory with guaranteed connection closing |
| `scripts/ra_module.py` | Async isolated venv/tool manager (no `shell=True`, path-traversal guard, OSI policy) |
| `scripts/ra_sync_ides.py` | 4-IDE native adapter generator enforcing `AGENTS.md < 45` lines and `< 20,000` Antigravity tokens |
| `scripts/ra_doctor.py` | Concurrent diagnostics: OS/RAM/GPU, `:8082`, provider cooldowns, 4-IDE sync, secret scan, branding audit |
