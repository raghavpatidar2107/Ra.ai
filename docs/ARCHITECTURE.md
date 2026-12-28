# Ra.ai Handoff & On-Demand Helper Lifecycle

See the full repository map in [../ARCHITECTURE.md](../ARCHITECTURE.md).

## `.ra/handoff.json` Contract

Agents exchange compact state atomically via `ra_common.read_handoff_async` / `ra_common.write_handoff_async`:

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

## On-Demand Parallel Helper Policy

- **Default:** Single-thread sequential core (`ra-boss` + 1 active worker).
- **Parallel Trigger:** Spawn 2-4 bounded workers (`--parallel-tasks <json>`) ONLY for truly independent subtasks (multi-source research, non-overlapping file audits, independent bulk chunks).
- **Immediate Teardown:** Workers return only compact JSON summaries and exit immediately.
