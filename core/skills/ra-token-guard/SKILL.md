---
name: ra-token-guard
description: Minimize token spend using deterministic AST/log/JSON compression, local SQLite FTS5 memory, and chunked free-tier offloading.
---

# ra-token-guard
1. Run `python3 scripts/ra_context.py outline <file>` before reading large files.
2. Read only needed lines via `python3 scripts/ra_context.py slice <file> <start> <end>`.
3. Deduplicate logs/JSON locally via `compress-log` / `compress-json`.
4. Offload bulk text (`--chunk-lines 40`) to `python3 scripts/ra_router.py`.
5. Persist reusable facts in `.ra/memory.db` with `python3 scripts/ra_memory.py add|search`.
