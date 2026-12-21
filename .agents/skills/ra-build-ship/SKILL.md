---
name: ra-build-ship
description: Execute software tasks through the 6-stage loop: DEFINE, PLAN, BIND, BUILD, VERIFY, AUDIT.
---

# ra-build-ship

1. **DEFINE** — Clear objective and measurable acceptance criteria.
2. **PLAN** — Minimal diff plan and rollback strategy.
3. **BIND** — Pin versions, check licenses (`modules/security_policy.json`), confirm approvals.
4. **BUILD** — Implement cleanly (delegate iterative loops to `ra-builder` / `fcc-claude`).
5. **VERIFY** — Run real unit tests, syntax checks, and smoke tests (record exit codes).
6. **AUDIT** — Secret scan, policy check, and concise evidence report via `ra-verifier`.
