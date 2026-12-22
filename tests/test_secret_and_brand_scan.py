from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import ra_doctor  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestSecretAndBrandScan(unittest.TestCase):
    def test_repo_contains_no_secrets(self) -> None:
        hits = ra_doctor.scan_repo_secrets(REPO_ROOT)
        self.assertEqual(hits, [], f"Potential secret leak(s) found in: {hits}")

    def test_repo_enforces_strict_ra_ai_branding(self) -> None:
        hits = ra_doctor.scan_repo_branding(REPO_ROOT)
        self.assertEqual(hits, [], f"Forbidden legacy version branding found in: {hits}")


if __name__ == "__main__":
    unittest.main()
