---
name: ra-code-audit
description: Perform defensive code review, secret scanning, and authorized-only static or binary analysis.
---

# ra-code-audit
1. Enforce **authorized-targets-only** scope for all static, dynamic, or reverse-engineering (`re-toolkit`) work.
2. Scan code and git diffs for leaked tokens using `ra_common.SECRET_PAT` and `ra_doctor.py`.
3. Reject `shell=True`, path traversal, unpinned risky scripts, non-OSI licenses, and anti-bot/ToS-bypass tooling.
