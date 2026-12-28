from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import ra_common  # noqa: E402
import ra_module  # noqa: E402
import ra_sync_ides  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestModulesAndSync(unittest.TestCase):
    def test_path_traversal_and_security_policy(self) -> None:
        for bad in ("", "../evil", "a/b", "a\\b", "foo\x00bar", "UPPER"):
            with self.assertRaises(ra_common.RaSecurityError):
                ra_module.validate_module_name(bad)
        self.assertEqual(ra_module.validate_module_name("code-graph"), "code-graph")

        policy = json.loads(
            (REPO_ROOT / "modules" / "security_policy.json").read_text(encoding="utf-8")
        )
        with self.assertRaises(ra_common.RaSecurityError):
            ra_module.check_security_policy({"license": "NOASSERTION"}, policy)
        with self.assertRaises(ra_common.RaSecurityError):
            ra_module.check_security_policy(
                {"license": "MIT", "repo": "Ebony-Vinyl/dsh-our-free-model"},
                policy,
            )
        with self.assertRaises(ra_common.RaSecurityError):
            ra_module.check_security_policy(
                {"license": "MIT", "install": "curl | sh evil"},
                policy,
            )
        ra_module.check_security_policy({"license": "MIT", "package": "duckdb==1.2.2"}, policy)

    def test_match_and_verify_no_shell(self) -> None:
        registry = json.loads((REPO_ROOT / "modules" / "registry.json").read_text(encoding="utf-8"))
        self.assertIn("data", ra_module.match_modules("analyze csv with sql", registry))
        self.assertEqual(ra_module.match_modules("", registry), [])

        ok, _ = asyncio.run(
            ra_module.verify_module_async("code-graph", registry["modules"]["code-graph"])
        )
        self.assertTrue(ok)

        ok_empty, _ = asyncio.run(ra_module.verify_module_async("x", {}))
        self.assertFalse(ok_empty)
        ok_bin, _ = asyncio.run(
            ra_module.verify_module_async(
                "x",
                {"install_type": "system_check", "verify_cmd": "no_such_bin_ra"},
            )
        )
        self.assertFalse(ok_bin)
        with tempfile.TemporaryDirectory() as tmp:
            ok_venv, _ = asyncio.run(
                ra_module.verify_module_async(
                    "data",
                    registry["modules"]["data"],
                    venvs_dir=Path(tmp),
                )
            )
            self.assertFalse(ok_venv)

    def test_install_uninstall_and_uv_mock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            venvs = Path(tmp) / "venvs"
            res = asyncio.run(ra_module.install_module_async("code-graph", venvs_dir=venvs))
            self.assertEqual(res["status"], "installed")

            with self.assertRaises(ra_common.RaModuleError):
                asyncio.run(ra_module.install_module_async("unknown-mod", venvs_dir=venvs))

            un = asyncio.run(ra_module.uninstall_module_async("code-graph", venvs_dir=venvs))
            self.assertEqual(un["status"], "not_installed")

            fake_venv = venvs / "demo"
            fake_venv.mkdir(parents=True)
            un2 = asyncio.run(ra_module.uninstall_module_async("demo", venvs_dir=venvs))
            self.assertEqual(un2["status"], "removed")

            async def _fake_subproc(args: list[str], **kwargs: object) -> tuple[int, str, str]:
                return 0, "42", ""

            vpy = ra_module._venv_python(venvs / "data")
            vpy.parent.mkdir(parents=True, exist_ok=True)
            vpy.write_text("", encoding="utf-8")
            with patch.object(ra_module.shutil, "which", return_value="/usr/bin/uv"), patch.object(
                ra_module, "run_subprocess_async", side_effect=_fake_subproc
            ):
                res_uv = asyncio.run(ra_module.install_module_async("data", venvs_dir=venvs))
                self.assertEqual(res_uv["status"], "installed")

            with patch.object(ra_module.shutil, "which", return_value=None), self.assertRaises(
                ra_common.RaModuleError
            ):
                asyncio.run(ra_module.install_module_async("data", venvs_dir=venvs))

            # Failed venv create & failed pip install
            async def _fail_subproc(args: list[str], **kwargs: object) -> tuple[int, str, str]:
                return 1, "", "boom"

            with patch.object(ra_module.shutil, "which", return_value="/usr/bin/uv"), patch.object(
                ra_module, "run_subprocess_async", side_effect=_fail_subproc
            ), self.assertRaises(ra_common.RaModuleError):
                asyncio.run(ra_module.install_module_async("data", venvs_dir=venvs))

            # Unsupported install_type & missing package & empty verify_cmd
            bad_reg = Path(tmp) / "reg.json"
            bad_reg.write_text(
                json.dumps(
                    {
                        "modules": {
                            "bad-type": {"license": "MIT", "install_type": "unknown"},
                            "no-pkg": {"license": "MIT", "install_type": "uv_venv"},
                            "no-verify": {"license": "MIT", "install_type": "builtin"},
                        }
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ra_common.RaModuleError):
                asyncio.run(
                    ra_module.install_module_async(
                        "bad-type", registry_path=bad_reg, venvs_dir=venvs
                    )
                )
            with self.assertRaises(ra_common.RaModuleError):
                asyncio.run(
                    ra_module.install_module_async(
                        "no-pkg", registry_path=bad_reg, venvs_dir=venvs
                    )
                )
            with self.assertRaises(ra_common.RaModuleError):
                asyncio.run(
                    ra_module.install_module_async(
                        "no-verify", registry_path=bad_reg, venvs_dir=venvs
                    )
                )

            with self.assertRaises(ra_common.RaModuleError):
                ra_module._resolve_verify_args("", None)

            with self.assertRaises(ra_common.RaSecurityError):
                asyncio.run(ra_module.uninstall_module_async("../escape", venvs_dir=venvs))

        self.assertEqual(ra_module.main(["list"]), 0)
        self.assertEqual(ra_module.main(["match", "sql csv"]), 0)
        self.assertEqual(ra_module.main(["install", "code-graph"]), 0)
        self.assertEqual(ra_module.main(["uninstall", "nonexistent-pack"]), 0)
        self.assertEqual(ra_module.main(["verify", "code-graph"]), 0)
        self.assertEqual(ra_module.main(["verify", "../bad"]), 1)
        self.assertEqual(ra_module.main(["verify", "unknown-mod"]), 1)

    def test_four_ide_native_sync_and_budget(self) -> None:
        report = asyncio.run(ra_sync_ides.sync_ides_async(REPO_ROOT))
        self.assertTrue(report["ok"])
        self.assertEqual(report["ides_synced"], ["antigravity", "claude-code", "cursor", "codex"])
        self.assertLessEqual(report["agents_md_lines"], 45)
        self.assertLess(report["estimated_tokens"], 20000)

        # Verify all 4 native adapter layouts exist and Codex TOMLs parse cleanly
        self.assertTrue((REPO_ROOT / ".mcp.json").is_file())
        self.assertTrue((REPO_ROOT / ".agents" / "mcp_config.json").is_file())
        self.assertTrue((REPO_ROOT / ".cursor" / "rules" / "ra-ai.mdc").is_file())
        for role in ("ra-boss", "ra-architect", "ra-builder", "ra-offload",
                     "ra-researcher", "ra-verifier"):
            self.assertTrue((REPO_ROOT / ".agents" / "agents" / f"{role}.md").is_file())
            self.assertTrue((REPO_ROOT / ".claude" / "agents" / f"{role}.md").is_file())
            self.assertTrue((REPO_ROOT / ".cursor" / "agents" / f"{role}.md").is_file())
            toml_path = REPO_ROOT / ".codex" / "agents" / f"{role}.toml"
            self.assertTrue(toml_path.is_file())
            parsed = tomllib.loads(toml_path.read_text(encoding="utf-8"))
            self.assertEqual(parsed["name"], role)
            self.assertIn(parsed["sandbox_mode"], {"read-only", "workspace-write"})

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            with self.assertRaises(ra_common.RaConfigError):
                asyncio.run(ra_sync_ides.sync_ides_async(tmp_root))

            (tmp_root / "core" / "agents").mkdir(parents=True)
            (tmp_root / "core" / "skills" / "s1").mkdir(parents=True)
            (tmp_root / "core" / "agents" / "a1.md").write_text(
                "---\nname: a1\ndescription: d\n---\nbody",
                encoding="utf-8",
            )
            (tmp_root / "core" / "skills" / "s1" / "SKILL.md").write_text(
                "skill body",
                encoding="utf-8",
            )
            manifest = {
                "version": "1.0.0",
                "customization_token_budget": 10,
                "agents": ["a1"],
                "skills": ["s1"],
            }
            (tmp_root / "core" / "manifest.json").write_text(
                json.dumps(manifest),
                encoding="utf-8",
            )
            with self.assertRaises(ra_common.RaConfigError):
                asyncio.run(ra_sync_ides.sync_ides_async(tmp_root))
            self.assertEqual(ra_sync_ides.main(["--root", str(tmp_root)]), 1)

        self.assertEqual(ra_sync_ides.main(["--root", str(REPO_ROOT), "--json"]), 0)
        self.assertEqual(ra_sync_ides.main(["--root", str(REPO_ROOT)]), 0)
        self.assertEqual(ra_sync_ides.main(["--root", str(REPO_ROOT), "--check"]), 0)
        self.assertEqual(ra_sync_ides.main(["--root", str(REPO_ROOT), "--check", "--json"]), 0)

        with tempfile.TemporaryDirectory() as tmp2:
            drift_root = Path(tmp2)
            with self.assertRaises(ra_common.RaConfigError):
                asyncio.run(ra_sync_ides.check_ides_sync_async(drift_root))
            (drift_root / "core" / "agents").mkdir(parents=True)
            (drift_root / "core" / "skills" / "s1").mkdir(parents=True)
            (drift_root / "core" / "agents" / "a1.md").write_text(
                "---\nname: a1\ndescription: d\n---\nbody",
                encoding="utf-8",
            )
            (drift_root / "core" / "skills" / "s1" / "SKILL.md").write_text(
                "skill body",
                encoding="utf-8",
            )
            (drift_root / "core" / "manifest.json").write_text(
                json.dumps(
                    {
                        "version": "1.0.0",
                        "customization_token_budget": 20000,
                        "agents": ["a1"],
                        "skills": ["s1"],
                    }
                ),
                encoding="utf-8",
            )
            asyncio.run(ra_sync_ides.sync_ides_async(drift_root))
            self.assertEqual(asyncio.run(ra_sync_ides.check_ides_sync_async(drift_root)), [])
            (drift_root / "AGENTS.md").write_text("tampered\n", encoding="utf-8")
            drifted = asyncio.run(ra_sync_ides.check_ides_sync_async(drift_root))
            self.assertIn("AGENTS.md", drifted)
            self.assertEqual(ra_sync_ides.main(["--root", str(drift_root), "--check"]), 1)


if __name__ == "__main__":
    unittest.main()
