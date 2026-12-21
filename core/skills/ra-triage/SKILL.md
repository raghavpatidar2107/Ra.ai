---
name: ra-triage
description: Classify incoming tasks by domain, ask concise clarifying questions when ambiguous, and select the minimal team and skills.
---

# ra-triage

1. Identify the primary domain: `coding`, `research`, `data`, `ui`, `media`, `security`, or `ops`.
2. If critical requirements are missing, ask up to 5 focused questions before building.
3. Select **at most 3 skills** from `core/skills/` and only matching modules from `scripts/ra_module.py match "<task>"`.
4. Write the compact handoff record to `.ra/handoff.json` (`task_id`, `domain`, `active_skills`, `owner`, `budget`, `files_touched`, `status`, `evidence`).
