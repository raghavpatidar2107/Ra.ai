---
name: ra-token-guard
description: Minimize token spend using zero-token local tools (ra_context, ra_memory, handoff.json), chunking, and Power+Token failover.
---

# ra-token-guard
1. Run `python3 scripts/ra_context.py outline <file>` before reading large files; read only needed `slice` ranges.
2. Deduplicate logs/JSON locally via `compress-log` / `compress-json`.
3. Offload bulk text (`--chunk-lines 40`) to `python3 scripts/ra_router.py` (10-provider Power+Token pool).
4. Persist durable decisions in `.ra/memory.db` (`ra_memory.py`) and pass compact state via `.ra/handoff.json`.
