---
name: ra-token-guard
description: Save tokens using zero-token local tools (ra_context, ra_memory, handoff.json), chunking, caching, and free failover.
---

# ra-token-guard
1. Run `python3 scripts/ra_context.py stats|outline <file>` first; read only the `slice` lines you actually need.
2. Shrink logs, JSON, and diffs locally via `compress-log`, `compress-json`, and `diff-summary`.
3. Offload bulk text (`--chunk-lines 40`) to `python3 scripts/ra_router.py` (10-provider failover + SHA-256 cache + `--stats`).
4. Store durable notes in `.ra/memory.db` (`ra_memory.py sync-handoff|search|compact`) and pass tiny state through `.ra/handoff.json` (`--handoff`).
