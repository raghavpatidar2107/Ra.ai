---
name: ra-triage
description: Classify incoming tasks by domain, ask concise clarifying questions when ambiguous, and select the minimal team and skills.
---

# ra-triage
1. Classify domain (backend, frontend/UI, data, media, security/audit, research).
2. If ambiguous, ask at most 5 crisp clarifying questions before editing code.
3. Select only 1–3 relevant skills from `.agents/skills/` and match optional packs via `python3 scripts/ra_module.py match "<task>"`.
4. Record decisions in `.ra/handoff.json` before invoking `ra-builder` or `ra-offload`.
