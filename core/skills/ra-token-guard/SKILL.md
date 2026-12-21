---
name: ra-token-guard
description: Minimize token spend using deterministic AST/log/JSON compression, local SQLite FTS5 memory, and chunked free-tier offloading.
---

# ra-token-guard

- Prefer deterministic scripts before any LLM call:
  - `python3 scripts/ra_context.py outline <file>`
  - `python3 scripts/ra_context.py slice <file> --start N --end M`
  - `python3 scripts/ra_context.py compress-log <log>`
  - `python3 scripts/ra_context.py compress-json <json>`
- Persist decisions in `.ra/memory.db` via `python3 scripts/ra_memory.py`.
- Offload bulk summaries/drafts via `python3 scripts/ra_router.py --chunk-lines 40`.
- Remember: no tool creates unlimited tokens; optimize output per token honestly.
