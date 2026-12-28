# Handoffs & On-Demand Helpers

Want the full system map and diagrams? Check [../ARCHITECTURE.md](../ARCHITECTURE.md).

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
