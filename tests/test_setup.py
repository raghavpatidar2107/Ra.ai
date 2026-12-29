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
                    ra_setup.run_setup_async(
                        root=REPO_ROOT,
                        env_file=env_file,
                        max_apis=5,
                        output_fn=lines.append,
                    )
                )
            self.assertEqual(res["active_providers"], [])
            self.assertEqual(res["missing_keys"], 5)
            self.assertEqual(lines[0], "Ra.ai Started")
            self.assertEqual(
                lines[1:], [*ra_setup.NO_KEYS_WARNING_LINES, ra_setup.MANAGE_KEYS_LINE]
            )
            self.assertNotIn(ra_setup.ACTIVE_KEYS_WARNING, "\n".join(lines))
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
                    ra_setup.run_setup_async(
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
            self.assertIn("3 more keys needed", joined)
            self.assertIn(ra_setup.ACTIVE_KEYS_WARNING, joined)
            self.assertIn(ra_setup.MANAGE_KEYS_LINE, joined)
            self.assertNotIn("turned off in Settings", joined)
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
                    ra_setup.run_setup_async(
                        root=REPO_ROOT,
                        env_file=env_file,
                        max_apis=5,
                        output_fn=lines.append,
                    )
                )
            self.assertEqual(len(res["active_providers"]), 5)
            self.assertEqual(res["missing_keys"], 0)
            joined = "\n".join(lines)
            self.assertIn("full set ready", joined)
            self.assertIn(ra_setup.ACTIVE_KEYS_WARNING, joined)
            self.assertIn(ra_setup.MANAGE_KEYS_LINE, joined)
            self.assertNotIn("turned off in Settings", joined)
            self._assert_no_internals(lines)

    def test_single_missing_key_grammar(self) -> None:
        notice = ra_setup.format_key_notice(["nvidia"], max_apis=2)
        self.assertIn("1 more key needed", notice[0])
        self.assertEqual(notice[1], ra_setup.ACTIVE_KEYS_WARNING)
        self.assertEqual(notice[2], ra_setup.MANAGE_KEYS_LINE)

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
                    ra_setup.run_setup_async(
                        root=tmp_root,
                        env_file=env_file,
                        repo_message="install octocat/Spoon-Knife",
                        output_fn=lines.append,
                    )
                )
            self.assertFalse(res["doctor_ok"])
            self.assertEqual(res["bound_repo"], "octocat/Spoon-Knife")
            self.assertTrue(any("Safety check flagged" in ln for ln in lines))
            self.assertTrue(any("Project linked: octocat/Spoon-Knife" in ln for ln in lines))
            self._assert_no_internals(lines)

        self.assertEqual(ra_setup.main(["--non-interactive"]), 0)

    def test_manage_keys_add_change_remove_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            out: list[str] = []

            # Add new key (using 'gemini' alias -> google)
            rc = ra_setup.set_provider_key(
                "gemini",
                env_file,
                secret_fn=lambda _: "fake-gem-1",
                output_fn=out.append,
            )
            self.assertEqual(rc, 0)
            self.assertIn("Gemini key added.", out)
            self.assertEqual(out[-1], ra_setup.MANAGE_KEYS_LINE)
            self.assertIn(ra_setup.ACTIVE_KEYS_WARNING, out)
            self.assertNotIn("turned off in Settings", "\n".join(out))
            self.assertEqual(ra_common.read_env_file(env_file)["GEMINI_API_KEY"], "fake-gem-1")
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600)

            # Change/update existing key
            out.clear()
            rc = ra_setup.set_provider_key(
                "google",
                env_file,
                secret_fn=lambda _: "fake-gem-2",
                output_fn=out.append,
            )
            self.assertEqual(rc, 0)
            self.assertIn("Gemini key updated.", out)
            self.assertIn(ra_setup.ACTIVE_KEYS_WARNING, out)
            self.assertEqual(out[-1], ra_setup.MANAGE_KEYS_LINE)
            self.assertEqual(ra_common.read_env_file(env_file)["GEMINI_API_KEY"], "fake-gem-2")

            # Cloudflare companion account ID + missing companion ID branch
            rc = ra_setup.set_provider_key(
                "cloudflare",
                env_file,
                secret_fn=lambda _: "fake-cf",
                input_fn=lambda _: "",
                output_fn=out.append,
            )
            self.assertEqual(rc, 1)
            rc = ra_setup.set_provider_key(
                "cloudflare",
                env_file,
                secret_fn=lambda _: "fake-cf",
                input_fn=lambda _: "acct-99",
                output_fn=out.append,
            )
            self.assertEqual(rc, 0)
            saved = ra_common.read_env_file(env_file)
            self.assertEqual(saved["CLOUDFLARE_ACCOUNT_ID"], "acct-99")

            # Empty key & unknown provider
            self.assertEqual(
                ra_setup.set_provider_key(
                    "nvidia", env_file, secret_fn=lambda _: "   ", output_fn=out.append
                ),
                1,
            )
            self.assertEqual(
                ra_setup.set_provider_key(
                    "nope", env_file, secret_fn=lambda _: "x", output_fn=out.append
                ),
                1,
            )
            self.assertEqual(
                ra_setup.remove_provider_key("nope", env_file, output_fn=out.append),
                1,
            )

            # List keys (no secrets, no internal names)
            listing = ra_setup.list_keys_lines(saved, max_apis=5)
            self.assertTrue(any("Gemini: active" in ln for ln in listing))
            self.assertTrue(any("Cloudflare: active" in ln for ln in listing))
            self.assertTrue(any("Groq: not set" in ln for ln in listing))
            self.assertFalse(any("fake-gem-2" in ln for ln in listing))
            self._assert_no_internals(listing)

            # Remove keys + verify companion ID & RA_PROVIDER_ORDER cleanup + notice
            self.assertEqual(
                ra_setup.remove_provider_key("cloudflare", env_file, output_fn=out.append),
                0,
            )
            self.assertNotIn("CLOUDFLARE_ACCOUNT_ID", ra_common.read_env_file(env_file))
            self.assertEqual(
                ra_setup.remove_provider_key("gemini", env_file, output_fn=out.append),
                0,
            )
            self.assertNotIn("RA_PROVIDER_ORDER", ra_common.read_env_file(env_file))
            out.clear()
            self.assertEqual(
                ra_setup.remove_provider_key("gemini", env_file, output_fn=out.append),
                0,
            )
            self.assertIn("Gemini key is not set.", out)
            self.assertEqual(out[-1], ra_setup.MANAGE_KEYS_LINE)
            self._assert_no_internals(out)

            # CLI flags
            with patch.object(ra_setup.getpass, "getpass", return_value="fake-groq"):
                self.assertEqual(
                    ra_setup.main(["--env-file", str(env_file), "--set-key", "groq"]),
                    0,
                )
            self.assertEqual(
                ra_setup.main(["--env-file", str(env_file), "--list-keys"]),
                0,
            )
            self.assertEqual(
                ra_setup.main(["--env-file", str(env_file), "--remove-key", "groq"]),
                0,
            )

            # Replacing a key clears stale provider cooldown (while keeping unrelated providers)
            ra_dir = Path(tmp) / ".ra"
            ra_dir.mkdir(exist_ok=True)
            hp = ra_dir / "provider_health.json"
            hp.write_text(
                '{"google": {"category": "auth_error"}, '
                '"google:m1": {"category": "model_retired"}, '
                '"nvidia": {"category": "transient"}}\n',
                encoding="utf-8",
            )
            ra_setup.set_provider_key(
                "gemini", env_file, secret_fn=lambda _: "fresh-gem", output_fn=out.append
            )
            health_after = hp.read_text(encoding="utf-8")
            self.assertNotIn('"google"', health_after)
            self.assertNotIn('"google:m1"', health_after)
            self.assertIn('"nvidia"', health_after)

            # Corrupt/non-dict health JSON handled cleanly
            hp.write_text("[]\n", encoding="utf-8")
            ra_setup._clear_provider_cooldown_sync("google", env_file)
            hp.write_text("{bad\n", encoding="utf-8")
            ra_setup._clear_provider_cooldown_sync("google", env_file)


if __name__ == "__main__":
    unittest.main()
