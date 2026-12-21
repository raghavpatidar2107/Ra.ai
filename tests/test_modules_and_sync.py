"""Unit tests for modules/security_policy.json, scripts/ra_module.py, and scripts/ra_sync_ides.py."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ra_module  # noqa: E402
import ra_sync_ides  # noqa: E402


class TestModulesAndSync(unittest.TestCase):
    def test_security_policy_blocks_bad_license_and_pattern(self) -> None:
        policy = ra_module.load_json(ROOT / "modules" / "security_policy.json")
        ok_good, _ = ra_module.check_security_policy({"license": "MIT", "package": "duckdb==1.2.2"}, policy)
        self.assertTrue(ok_good)

        ok_lic, _ = ra_module.check_security_policy({"license": "AGPL-3.0", "package": "x"}, policy)
        self.assertFalse(ok_lic)

        ok_pat, _ = ra_module.check_security_policy({"license": "MIT", "install": "curl|sh http://x"}, policy)
        self.assertFalse(ok_pat)

    def test_dry_run_install_data(self) -> None:
        rc = ra_module.install_module("data", dry_run=True)
        self.assertEqual(rc, 0)

    def test_match_modules(self) -> None:
        reg = ra_module.load_json(ROOT / "modules" / "registry.json")
        hits = ra_module.match_modules("analyze parquet csv with sql", reg)
        self.assertTrue(hits)
        self.assertEqual(hits[0][1], "data")

    def test_sync_ides_under_budget(self) -> None:
        stats = ra_sync_ides.sync_all()
        self.assertEqual(stats["agents_synced"], 6)
        self.assertEqual(stats["skills_synced"], 6)
        self.assertLess(stats["agents_md_lines"], 45)
        self.assertLess(stats["customization_approx_tokens"], 20000)
        self.assertTrue((ROOT / ".agents" / "mcp_config.json").is_file())
        self.assertFalse((ROOT / ".agents" / "mcps" / "mcp_config.json").exists())


if __name__ == "__main__":
    unittest.main()
