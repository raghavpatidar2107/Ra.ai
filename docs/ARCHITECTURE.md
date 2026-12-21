# Ra.ai Architecture

Ra.ai organizes work as a compact corporate team backed by deterministic zero-token Python scripts and multi-provider free-tier failover.

```text
ra-boss (triage, permission gate, final sign-off)
 ├── ra-architect  -> SPEC.md / DESIGN.md / token budget
 ├── ra-builder    -> multi-file coding (fcc-claude when :8082 is healthy)
 ├── ra-offload    -> bulk chunks via scripts/ra_router.py (free APIs)
 ├── ra-researcher -> lawful public web & GitHub research with citations
 └── ra-verifier   -> tests, secret scan, license & DOM audit
```

## Shared Handoff Contract (`.ra/handoff.json`)
Agents pass concise JSON state instead of repeating conversation history:
```json
{
  "task_id": "t-001",
  "domain": "coding",
  "active_skills": ["ra-triage", "ra-build-ship"],
  "owner": "ra-builder",
  "budget": {"max_chunks": 4, "max_skills": 3},
  "files_touched": [],
  "status": "in_progress",
  "evidence": []
}
```

## Progressive Disclosure & Token Budget
- Root `AGENTS.md` stays under **45 lines**.
- Load at most **1–3 skills** per task from `.agents/skills/`.
- Keep total customization overhead comfortably under **20,000 tokens** (verified by `ra_sync_ides.py` and `ra_doctor.py`).
- No framework provides unlimited free tokens; Ra.ai maximizes useful work per token via `ra_context.py`, `ra_memory.py`, and chunked free-tier failover.
