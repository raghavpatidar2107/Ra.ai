from __future__ import annotations

import asyncio
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import ra_common  # noqa: E402
import ra_setup  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_INTERNALS = (
    "ra_setup",
    "ra_doctor",
    "ra_router",
    "ra_sync_ides",
    "r-agent",
    "r-doctor",
    "ra-doctor",
    "ra-boss",
    ".env",
    ".py",
    ".json",
    ".db",
)


class TestSetup(unittest.TestCase):
    def _assert_no_internals(self, lines: list[str]) -> None:
        joined = "\n".join(lines).lower()
        for token in FORBIDDEN_INTERNALS:
            self.assertNotIn(token, joined, f"Internal token '{token}' leaked in user output")

    def test_zero_keys_shows_exact_warning_and_hides_internals(self) -> None:
        lines: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            with patch.dict(os.environ, {}, clear=True):
                res = asyncio.run(
                    ra_setup.run_setup_wizard_async(
                        root=REPO_ROOT,
                        env_file=env_file,
                        max_apis=5,
                        output_fn=lines.append,
                    )
                )
            self.assertEqual(res["active_providers"], [])
            self.assertEqual(res["missing_keys"], 5)
            self.assertEqual(lines[0], ra_setup.START_LINES[0])
            self.assertEqual(lines[1], ra_setup.START_LINES[1])
            joined = "\n".join(lines)
            self.assertIn(ra_setup.NO_KEYS_WARNING_LINES[0], joined)
            self.assertIn(ra_setup.NO_KEYS_WARNING_LINES[1], joined)
            self.assertIn("📦 Download & Set Up:", joined)
            self.assertIn("⚙️ Plug In & Safety Check:", joined)
            self.assertIn("🔑 Key Auto-Pickup:", joined)
            self.assertIn("🧠 Understand & Plan:", joined)
            self.assertIn("⚡ Build Smartly:", joined)
            self.assertIn("✅ Inspect & Remember:", joined)
            self._assert_no_internals(lines)
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600)

    def test_partial_keys_warns_missing_count(self) -> None:
        lines: list[str] = []
        fake_env = {"NVIDIA_API_KEY": "k1", "GEMINI_API_KEY": "k2"}
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            with patch.dict(os.environ, fake_env, clear=True):
                res = asyncio.run(
                    ra_setup.run_setup_wizard_async(
                        root=REPO_ROOT,
                        env_file=env_file,
                        max_apis=5,
                        output_fn=lines.append,
                    )
                )
            self.assertEqual(len(res["active_providers"]), 2)
            self.assertEqual(res["missing_keys"], 3)
            joined = "\n".join(lines)
            self.assertIn("NVIDIA", joined)
            self.assertIn("Gemini", joined)
            self.assertIn("3 keys missing", joined)
            self.assertIn("Settings", joined)
            self._assert_no_internals(lines)

    def test_full_keys_notice_and_settings_hint(self) -> None:
        lines: list[str] = []
        fake_env = {
            "CEREBRAS_API_KEY": "k1",
            "NVIDIA_API_KEY": "k2",
            "GEMINI_API_KEY": "k3",
            "GROQ_API_KEY": "k4",
            "MISTRAL_API_KEY": "k5",
        }
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            with patch.dict(os.environ, fake_env, clear=True):
                res = asyncio.run(
                    ra_setup.run_setup_wizard_async(
                        root=REPO_ROOT,
                        env_file=env_file,
                        max_apis=5,
                        output_fn=lines.append,
                    )
                )
            self.assertEqual(len(res["active_providers"]), 5)
            self.assertEqual(res["missing_keys"], 0)
            joined = "\n".join(lines)
            self.assertIn("Full set ready", joined)
            self.assertIn("Settings", joined)
            self._assert_no_internals(lines)

    def test_single_missing_key_grammar(self) -> None:
        notice = ra_setup.format_key_notice(["nvidia"], max_apis=2)
        self.assertIn("1 key missing", notice[0])

    def test_repo_intent_and_permanent_binding(self) -> None:
        self.assertEqual(
            ra_setup.extract_repo_intent("install https://github.com/octocat/hello-world.git"),
            "octocat/hello-world",
        )
        self.assertEqual(
            ra_setup.extract_repo_intent("please run owner/my-app"),
            "owner/my-app",
        )
        self.assertIsNone(ra_setup.extract_repo_intent("just explain python decorators"))
        self.assertIsNone(ra_setup.extract_repo_intent(""))
        self.assertIsNone(ra_setup.extract_repo_intent("start my new website"))

        with tempfile.TemporaryDirectory() as tmp:
            hf = Path(tmp) / ".ra" / "handoff.json"
            self.assertIsNone(
                asyncio.run(ra_setup.bind_repo_if_requested_async("hi", handoff_path=hf))
            )
            bound = asyncio.run(
                ra_setup.bind_repo_if_requested_async("start owner/demo-repo", handoff_path=hf)
            )
            self.assertEqual(bound, "owner/demo-repo")
            saved = asyncio.run(ra_common.read_handoff_async(hf))
            self.assertEqual(saved["bound_repo"], "owner/demo-repo")

    def test_safety_warning_branch_and_cli(self) -> None:
        lines: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            env_file = tmp_root / ".env"
            with patch.object(
                ra_setup.ra_sync_ides, "sync_ides_async", return_value={"ok": True}
            ), patch.object(
                ra_setup.ra_doctor, "run_doctor_async", return_value={"ok": False}
            ), patch.dict(os.environ, {}, clear=True):
                res = asyncio.run(
                    ra_setup.run_setup_wizard_async(
                        root=tmp_root,
                        env_file=env_file,
                        repo_message="install octocat/Spoon-Knife",
                        output_fn=lines.append,
                    )
                )
            self.assertFalse(res["doctor_ok"])
            self.assertEqual(res["bound_repo"], "octocat/Spoon-Knife")
            self.assertTrue(any("safety warning" in ln for ln in lines))
            self._assert_no_internals(lines)

        self.assertEqual(ra_setup.main(["--non-interactive"]), 0)


if __name__ == "__main__":
    unittest.main()
