---
name: ra-code-audit
description: Security review, secret scanning, and authorized-only static or binary checks.
---

# ra-code-audit
1. Keep all static, dynamic, and reverse-engineering (`re-toolkit`) work strictly **authorized-targets-only**.
2. Scan code and git diffs for leaked tokens using `ra_common.SECRET_PAT` and `ra_doctor.py`.
3. Reject `shell=True`, path traversal, unpinned risky scripts, non-OSI licenses, and anti-bot bypass tools.
