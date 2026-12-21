---
name: ra-build-ship
description: Execute software tasks through the 6-stage loop: DEFINE -> PLAN -> BIND -> BUILD -> VERIFY -> GOLDFISH AUDIT.
---

# ra-build-ship
1. **DEFINE:** Confirm goal, constraints, and acceptance criteria.
2. **PLAN:** Outline affected files and verification steps.
3. **BIND:** Pick 1–3 skills, match needed modules (`ra_module.py`), and write `.ra/handoff.json`.
4. **BUILD:** Implement minimal, typed, well-structured edits (`fcc-claude` when `:8082` is UP).
5. **VERIFY:** Run `ruff`, `mypy --strict`, `pytest --cov-branch`, and live smoke tests.
6. **GOLDFISH AUDIT:** Fresh-eyes `ra-verifier` review + secret scan before pushing to `origin main`.
