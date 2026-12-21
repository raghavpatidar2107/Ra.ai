# Ra.ai v2.0 Handoff & Runtime Architecture

See the full repository map in [../ARCHITECTURE.md](../ARCHITECTURE.md).

## `.ra/handoff.json` Contract

Agents exchange compact state through `.ra/handoff.json` (gitignored):

```json
{
  "task_id": "2026-12-21-example",
  "stage": "BUILD",
  "owner": "ra-builder",
  "active_skills": ["ra-build-ship", "ra-token-guard"],
  "changed_files": ["scripts/ra_router.py"],
  "decisions": ["Use qwen/qwen4-35b-a3b as default NVIDIA NIM model"],
  "verification": {
    "ruff": "pass",
    "mypy": "pass",
    "pytest_branch_cov": 92.4
  }
}
```

## 6-Stage Loop

`DEFINE -> PLAN -> BIND -> BUILD -> VERIFY -> GOLDFISH AUDIT`
