"""Automated secret-leak check across the entire Ra.ai repository."""

from __future__ import annotations

import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRET_PAT = re.compile(r"(\bnvapi-|\bghp_|\bgithub_pat_|\bsk-|\bAIza|\bgsk_|Bearer [A-Za-z0-9._-]{10,})")
SKIP_DIRS = {".git", "tools", "__pycache__", "node_modules", ".pytest_cache"}
SKIP_FILES = {".env", "test_secret_scan.py", "ra_doctor.py", "ra-code-audit"}


class TestSecretScan(unittest.TestCase):
    def test_zero_secrets_in_repo(self) -> None:
        hits: list[str] = []
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for fname in filenames:
                if fname in SKIP_FILES or fname.endswith(".log"):
                    continue
                p = Path(dirpath) / fname
                if p.parent.name == "ra-code-audit" and fname == "SKILL.md":
                    continue
                txt = p.read_text(encoding="utf-8", errors="ignore")
                if SECRET_PAT.search(txt):
                    hits.append(str(p.relative_to(ROOT)))
        self.assertEqual(hits, [], f"Potential secret matches found in: {hits}")


if __name__ == "__main__":
    unittest.main()
