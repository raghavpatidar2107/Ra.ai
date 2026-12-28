# Ra.ai Architecture

## Orchestration & Bounded Parallel Helper Flow

```mermaid
---
config:
  htmlLabels: false
  flowchart:
    htmlLabels: false
    padding: 16
---
flowchart TD
    User["User / IDE\nRequest"] --> Boss["ra-boss\nSequential"]
    Boss --> Arch["ra-architect\nSPEC / DESIGN"]
    Boss --> Builder["ra-builder\nfcc-claude"]
    Boss --> Offload["ra-offload\nra_router.py"]
    Boss --> Research["ra-researcher\nPublic Docs"]
    Offload -. "Independent\n(2-4 max)" .-> Pool["Multi-Provider\nFailover Pool"]
    Builder --> Verify["ra-verifier\nGoldfish Audit"]
    Pool --> Verify
    Research --> Verify
    Verify --> State[".ra/memory.db\n+ handoff.json"]
```

## 4-IDE Native Sync Graph

```mermaid
---
config:
  htmlLabels: false
  flowchart:
    htmlLabels: false
    padding: 16
---
flowchart TD
    Core["core/\n6 agents\n6 skills"] --> Sync["scripts/\nra_sync_ides"]
    Sync --> AG["Antigravity:\nAGENTS.md\n.agents/"]
    Sync --> CC["Claude Code:\nCLAUDE.md\n.claude/\n.mcp.json"]
    Sync --> CU["Cursor:\nra-ai.mdc\n.cursor/"]
    Sync --> CX["Codex CLI:\nAGENTS.md\n.codex/agents"]
```

## Multi-Provider Failover Flow

```mermaid
---
config:
  htmlLabels: false
  flowchart:
    htmlLabels: false
    padding: 16
---
flowchart TD
    Req["Task Prompt"] --> Load["Load Active\nAccount Keys"]
    Load --> Skip["Skip Cooldown\nhealth.json"]
    Skip --> Call["Call Top\nProvider"]
    Call -- "200 OK\nnon-empty" --> Out["Return Result"]
    Call -- "401/403 1800s\n402/429 300s\n5xx/TO 120s" --> Cool["Record\nCooldown"]
    Cool --> Next["Failover to\nNext Provider"]
```

## Module Dependency Graph

| Script | Responsibility |
| :--- | :--- |
| `scripts/ra_common.py` | Exceptions, `SECRET_PAT`, `BRAND_VERSION_PAT`, JSON redacting logger, `retry_async`, proxy-safe HTTP/FS/SQLite/subprocess, atomic `.ra/handoff.json` |
| `scripts/ra_router.py` | 10-provider catalog (9 cloud + Ollama), self-healing model fallback, `.ra/provider_health.json` cooldown failover, bounded `2-4` `--parallel-tasks` |
| `scripts/ra_setup.py` | One-shot automatic onboarding, account key auto-pickup, clean warnings, permanent repo binding, `chmod 600` `.env` |
| `scripts/ra_context.py` | Zero-token async AST/heading outline, line slicer, log deduplicator, JSON/JSONL schema compressor |
| `scripts/ra_memory.py` | Zero-token async SQLite FTS5/BM25 memory with guaranteed connection closing |
| `scripts/ra_module.py` | Async isolated venv/tool manager (no `shell=True`, path-traversal guard, OSI policy) |
| `scripts/ra_sync_ides.py` | 4-IDE native adapter generator enforcing `AGENTS.md < 45` lines and `< 20,000` Antigravity tokens |
| `scripts/ra_doctor.py` | Concurrent diagnostics: OS/RAM/GPU, `:8082`, provider cooldowns, 4-IDE sync, secret scan, branding audit |
