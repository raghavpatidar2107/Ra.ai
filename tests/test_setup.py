from __future__ import annotations

import asyncio
import http.server
import json
import os
import stat
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import ra_common  # noqa: E402
import ra_setup  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


class _CatalogHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = json.dumps(
            {
                "data": [
                    {"id": "qwen/free-model:free"},
                    {"id": "paid/model"},
                ]
            }
        )
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))

    def log_message(self, format: str, *args: Any) -> None:
        return


class TestSetup(unittest.TestCase):
    def test_selection_and_priority_helpers(self) -> None:
        allowed = ["nvidia", "google", "groq"]
        self.assertEqual(
            ra_setup.parse_provider_selection("1, groq, nvidia", allowed, 2),
            ["nvidia", "groq"],
        )
        self.assertEqual(ra_setup.parse_provider_selection("99, invalid", allowed, 2), [])
        self.assertEqual(ra_setup.parse_priority_order("", allowed), allowed)
        self.assertEqual(
            ra_setup.parse_priority_order("groq,google", allowed),
            ["groq", "google", "nvidia"],
        )

    def test_noninteractive_mode(self) -> None:
        lines: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            res = asyncio.run(
                ra_setup.run_setup_wizard_async(
                    root=REPO_ROOT,
                    env_file=Path(tmp) / ".env",
                    non_interactive=True,
                    output_fn=lines.append,
                )
            )
            self.assertEqual(res["mode"], "non-interactive")
            self.assertTrue(any("Network Secrets" in line for line in lines))

    def test_live_catalog_fetch(self) -> None:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _CatalogHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.object(ra_setup, "OPENROUTER_MODELS_URL", f"http://127.0.0.1:{port}/models"):
                rows = asyncio.run(ra_setup.fetch_live_free_catalog_async())
            or_row = next(r for r in rows if r["name"] == "openrouter")
            self.assertEqual(or_row["live_free_models"], 1)
        finally:
            server.shutdown()
            server.server_close()

        with patch.object(ra_setup, "OPENROUTER_MODELS_URL", "http://127.0.0.1:1/bad"):
            rows = asyncio.run(ra_setup.fetch_live_free_catalog_async(timeout=0.5))
            self.assertTrue(rows)

    def test_wizard_denied_0_keys(self) -> None:
        out: list[str] = []
        answers = iter(["n"])
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            with patch.dict(os.environ, {}, clear=True), patch.object(
                sys.stdin, "isatty", return_value=True
            ), patch.object(sys.stdout, "isatty", return_value=True):
                res = asyncio.run(
                    ra_setup.run_setup_wizard_async(
                        root=REPO_ROOT,
                        env_file=env_file,
                        input_fn=lambda _: next(answers),
                        secret_fn=lambda _: "",
                        output_fn=out.append,
                        with_clis=True,
                    )
                )
            self.assertEqual(res["added"], [])
            self.assertTrue(env_file.is_file())
            self.assertTrue(any("miss free cloud offload" in line for line in out))

    def test_wizard_option1_and_option2_lt_max(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            answers = iter(["y", "1", "nvidia"])
            secrets = iter(["fake-test-value"])

            async def _fake_probe(name: str, env: dict[str, str]) -> dict[str, Any]:
                return {"provider": name, "ok": True, "model": "mock-model", "latency_ms": 12}

            with patch.dict(os.environ, {}, clear=True), patch.object(
                sys.stdin, "isatty", return_value=True
            ), patch.object(sys.stdout, "isatty", return_value=True):
                res = asyncio.run(
                    ra_setup.run_setup_wizard_async(
                        root=REPO_ROOT,
                        env_file=env_file,
                        input_fn=lambda _: next(answers),
                        secret_fn=lambda _: next(secrets),
                        output_fn=lambda _: None,
                        probe_fn=_fake_probe,
                    )
                )
            self.assertEqual(res["added"], ["nvidia"])
            saved = ra_common.read_env_file(env_file)
            self.assertEqual(saved["RA_MODEL_NVIDIA"], "mock-model")
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600)

        # Option 2 live finder + cloudflare extra_env_key + failed probe
        opened: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            answers = iter(["y", "2", "y", "cloudflare", "acct-123"])
            secrets = iter(["fake-cf-token"])

            async def _fail_probe(name: str, env: dict[str, str]) -> dict[str, Any]:
                return {"provider": name, "ok": False}

            with patch.dict(os.environ, {}, clear=True), patch.object(
                sys.stdin, "isatty", return_value=True
            ), patch.object(sys.stdout, "isatty", return_value=True), patch.object(
                ra_setup, "fetch_live_free_catalog_async", return_value=[
                    {
                        "name": "cloudflare",
                        "env_key": "CLOUDFLARE_API_TOKEN",
                        "default_model": "m",
                        "power_token_score": 71.1,
                        "signup_url": "https://dash.cloudflare.com/",
                        "notes": "",
                        "live_free_models": 3,
                    }
                ]
            ):
                res = asyncio.run(
                    ra_setup.run_setup_wizard_async(
                        root=REPO_ROOT,
                        env_file=env_file,
                        input_fn=lambda _: next(answers),
                        secret_fn=lambda _: next(secrets),
                        output_fn=lambda _: None,
                        open_browser_fn=lambda url: (opened.append(url), True)[1],
                        probe_fn=_fail_probe,
                    )
                )
            self.assertEqual(res["added"], ["cloudflare"])
            self.assertTrue(opened)

    def test_wizard_eq_max_and_gt_max(self) -> None:
        env_eq = {"NVIDIA_API_KEY": "a", "GEMINI_API_KEY": "b"}
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            with patch.dict(os.environ, env_eq, clear=True), patch.object(
                sys.stdin, "isatty", return_value=True
            ), patch.object(sys.stdout, "isatty", return_value=True):
                res = asyncio.run(
                    ra_setup.run_setup_wizard_async(
                        root=REPO_ROOT,
                        env_file=env_file,
                        max_apis=2,
                        input_fn=lambda _: "google,nvidia",
                        output_fn=lambda _: None,
                    )
                )
            self.assertEqual(res["provider_order"], "google,nvidia")

        env_gt = {"NVIDIA_API_KEY": "a", "GEMINI_API_KEY": "b", "GROQ_API_KEY": "c"}
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            with patch.dict(os.environ, env_gt, clear=True), patch.object(
                sys.stdin, "isatty", return_value=True
            ), patch.object(sys.stdout, "isatty", return_value=True):
                res = asyncio.run(
                    ra_setup.run_setup_wizard_async(
                        root=REPO_ROOT,
                        env_file=env_file,
                        max_apis=2,
                        input_fn=lambda _: "groq,nvidia",
                        output_fn=lambda _: None,
                    )
                )
            self.assertEqual(res["provider_order"], "groq,nvidia")

    def test_cli_noninteractive(self) -> None:
        self.assertEqual(ra_setup.main(["--non-interactive"]), 0)


if __name__ == "__main__":
    unittest.main()
