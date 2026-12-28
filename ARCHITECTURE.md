# How Ra.ai Works

A bird's-eye look at how the team collaborates, stays lean, syncs to every IDE, and keeps running when a provider drops out.

## Team Flow & On-Demand Helpers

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

## One Core, Four IDEs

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

## Automatic Failover Loop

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

## The 8 Engine Scripts (100% Python 3.12 Stdlib)

| Script | What it does |
| :--- | :--- |
| `scripts/ra_common.py` | Shared foundation: errors, secret/brand regexes, redacting JSON logger, `retry_async`, proxy-safe HTTP/FS/SQLite/subprocess, atomic `.ra/handoff.json`, token estimator |
| `scripts/ra_router.py` | 10-provider failover pool (9 cloud + Ollama), self-healing model fallback, SHA-256 response cache, efficiency `--stats`, `--thinking` control, bounded `2-4` parallel workers |
| `scripts/ra_setup.py` | One-shot auto-setup, account key auto-pickup, clean English warnings, permanent repo binding, hidden key input (`chmod 600` `.env`) |
| `scripts/ra_context.py` | Zero-token file prep: `stats`, AST/heading `outline`, line `slice`, log dedup, JSON/JSONL schema compressor, `diff-summary` |
| `scripts/ra_memory.py` | Zero-token SQLite FTS5/BM25 project memory with `sync-handoff`, `compact`, and leak-free connection closing |
| `scripts/ra_module.py` | Optional isolated venv/tool installer (no `shell=True`, path-traversal blocked, OSI license policy enforced) |
| `scripts/ra_sync_ides.py` | Syncs `core/` out to all 4 IDEs while keeping `AGENTS.md < 45` lines and Antigravity under `20,000` tokens |
| `scripts/ra_doctor.py` | One-command checkup: OS/RAM/GPU, `:8082`, provider health, 4-IDE sync, secret scan, and branding audit |
