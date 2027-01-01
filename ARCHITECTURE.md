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
| `scripts/ra_common.py` | Shared foundation: errors, secret/brand regexes, redacting JSON logger, `retry_async`, proxy-safe HTTP/FS/SQLite/subprocess, Windows `HKLM`/`HKCU` env loader, atomic `.ra/handoff.json`, token estimator |
| `scripts/ra_router.py` | 10 built-in presets + dynamic custom providers, self-healing model fallback, SHA-256 response cache, efficiency `--stats`, `--thinking` control, bounded `2-4` parallel workers |
| `scripts/ra_setup.py` | One-shot auto-setup, dynamic `*_API_KEY` / `*_API_TOKEN` pickup, clean English notices, permanent repo binding, hidden key input (`chmod 600` `.env`), cooldown auto-clear on replace |
| `scripts/ra_context.py` | Zero-token file prep: `pack`, `stats`, AST/heading `outline`, line `slice`, log dedup, JSON/JSONL schema compressor, `diff-summary`, stdin (`-`) piping |
| `scripts/ra_memory.py` | Zero-token SQLite FTS5/BM25 project memory with `sync-handoff`, `compact`, and leak-free connection closing |
| `scripts/ra_module.py` | Optional isolated venv/tool installer (no `shell=True`, path-traversal blocked, OSI license policy enforced) |
| `scripts/ra_sync_ides.py` | Syncs `core/` out to all 4 IDEs with `--check` drift guard while keeping `AGENTS.md < 45` lines and Antigravity under `20,000` tokens |
| `scripts/ra_doctor.py` | One-command checkup: OS/RAM/GPU, `:8082`, provider health, 4-IDE sync, cache telemetry, secret scan, and branding audit |

## Passing State via `.ra/handoff.json`

Instead of re-reading huge chat histories, agents swap one tiny JSON snapshot atomically via `ra_common.read_handoff_async` and `ra_common.write_handoff_async`:

```json
{
  "task_id": "2026-12-22-example",
  "stage": "BUILD",
  "owner": "ra-builder",
  "active_skills": ["ra-build-ship", "ra-token-guard"],
  "changed_files": ["scripts/ra_router.py"],
  "decisions": ["Use automatic account key pool with cooldown failover"],
  "updated_at": "2026-12-22T09:00:00+00:00"
}
```

## Keeping Parallel Helpers Smart

- **Default:** Stay single-thread (`ra-boss` + 1 focused worker). Faster, cleaner, way fewer tokens.
- **When to fan out:** Spin up **2–4 bounded helpers** (`--parallel-tasks <json>`) *only* when tasks truly don't depend on each other — multi-source research, non-overlapping file audits, or independent bulk chunks.
- **Clean exit:** Every helper hands back a short JSON summary and shuts down right away. Zero lingering context burn.
