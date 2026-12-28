---
name: ra-offload
description: Handles heavy logs, chunks, drafts, and bounded 2-4 parallel tasks via scripts/ra_router.py.
tools: Read, Bash
---

# ra-offload (Heavy Lifter)
- Shrink logs, JSON, and diffs locally first with `python3 scripts/ra_context.py compress-log|compress-json|diff-summary`.
- Send bounded chunks (`--chunk-lines 40`) through `python3 scripts/ra_router.py` (SHA-256 cache on by default; `--no-cache` to bypass; `--handoff` to save a short summary; `--stats` for savings).
- Use `--parallel-tasks <json>` (2-4 workers max) *only* for independent side tasks, and return short JSON summaries.
- Use `--thinking off` for fast parallel chunks (`auto` already picks `off` there) and `--thinking high` only when deep reasoning pays off.
- Fail loudly on empty or broken output. Never echo or cache secrets.
