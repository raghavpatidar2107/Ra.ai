---
name: ra-code-audit
description: Perform defensive code review, secret scanning, and authorized-only static or binary analysis.
---

# ra-code-audit

- **Authorized targets only:** Never inspect, probe, or reverse-engineer unauthorized systems or accounts.
- Run secret regex scans (`nvapi-`, `ghp_`, `github_pat_`, `sk-`, `AIza`, `gsk_`, raw `Bearer` tokens) before every commit.
- Reject archived dependencies, unreviewed `curl | sh` installers, and unknown/disallowed licenses.
- Report findings by severity with exact file paths, line numbers, and concrete remediations.
