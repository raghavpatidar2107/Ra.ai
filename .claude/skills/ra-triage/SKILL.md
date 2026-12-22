---
name: ra-triage
description: Classify tasks by domain, decide sequential vs on-demand parallel helpers, and match minimal skills/modules.
---

# ra-triage
1. Classify domain (backend, frontend/UI, data, media, security/audit, research).
2. If ambiguous, ask at most 5 crisp clarifying questions before editing code.
3. Choose **sequential core** by default; enable temporary parallel helpers (2-4 max) ONLY for independent subtasks.
4. Load only 1-3 skills and match optional packs via `python3 scripts/ra_module.py match "<task>"`.
5. Record the plan in `.ra/handoff.json` before delegating.
