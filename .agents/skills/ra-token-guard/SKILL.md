---
name: ra-token-guard
description: Minimize token spend using zero-token local tools (ra_context, ra_memory, handoff.json), chunking, and multi-provider failover.
---

# ra-token-guard
1. Run `python3 scripts/ra_context.py stats|outline <file>` before reading large files; read only needed `slice` ranges.
2. Deduplicate logs/JSON/diffs locally via `compress-log`, `compress-json`, and `diff-summary`.
3. Offload bulk text (`--chunk-lines 40`) to `python3 scripts/ra_router.py` (10-provider failover + SHA-256 cache + `--stats`).
4. Persist decisions in `.ra/memory.db` (`ra_memory.py sync-handoff|search|compact`) and pass compact state via `.ra/handoff.json` (`--handoff`).
