---
name: ra-triage
description: Route tasks by domain, choose sequential vs bounded parallel helpers, and pick minimal skills/packs.
---

# ra-triage
1. Spot the domain fast (backend, UI, data, media, security/audit, research).
2. If something critical is ambiguous, ask at most 5 quick questions before touching code.
3. Default to **sequential mode**; spin up 2-4 parallel helpers *only* for independent side tasks.
4. Load just 1-3 skills and match optional packs via `python3 scripts/ra_module.py match "<task>"`.
5. Save the short plan to `.ra/handoff.json` before delegating.
