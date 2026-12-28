---
name: ra-build-ship
description: Ship features through the 6-step loop: DEFINE -> PLAN -> BIND -> BUILD -> VERIFY -> GOLDFISH AUDIT.
---

# ra-build-ship
1. **DEFINE:** Nail the goal, limits, and what "done" looks like.
2. **PLAN:** Map the affected files (`ra_context.py stats|outline`) and the checks you'll run.
3. **BIND:** Load 1-3 needed skills, match optional packs (`ra_module.py`), and write `.ra/handoff.json`.
4. **BUILD:** Make clean, minimal, typed edits (`fcc-claude` when `:8082` is up).
5. **VERIFY:** Check `diff-summary`, then run `ruff`, `mypy --strict`, `pytest --cov-branch`, and live smoke checks.
6. **GOLDFISH AUDIT:** Fresh-eyes `ra-verifier` pass, secret/branding scan, and `ra_memory.py sync-handoff|compact` before pushing.
