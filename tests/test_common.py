from __future__ import annotations

import asyncio
import http.server
import json
import logging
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


class _LoopbackHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/ok":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')
        else:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"not found")

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body or b"{}")

    def log_message(self, format: str, *args: Any) -> None:
        return


class TestCommon(unittest.TestCase):
    def test_redact_and_logger(self) -> None:
        fake = "nvapi-" + "A" * 20
        fake_bearer = "Bea" + "rer " + "a" * 15
        msg = f"leak {fake} and {fake_bearer}"
        redacted = ra_common.redact_secrets(msg)
        self.assertNotIn(fake, redacted)
        self.assertIn("[REDACTED]", redacted)

        flt = ra_common.RedactingFilter()
        rec = logging.LogRecord("t", logging.INFO, __file__, 1, "token=%s", (fake,), None)
        self.assertTrue(flt.filter(rec))
        self.assertNotIn(fake, str(rec.msg))

        bad_rec = logging.LogRecord("t", logging.INFO, __file__, 1, "bad %d", ("str",), None)
        self.assertTrue(flt.filter(bad_rec))

        fmt = ra_common.JsonFormatter()
        line = fmt.format(rec)
        parsed = json.loads(line)
        self.assertEqual(parsed["level"], "INFO")
        self.assertNotIn(fake, parsed["msg"])

        try:
            raise ValueError(fake)
        except ValueError:
            exc_rec = logging.LogRecord(
                "t", logging.ERROR, __file__, 1, "boom", (), sys.exc_info()
            )
            exc_parsed = json.loads(fmt.format(exc_rec))
            self.assertIn("exc", exc_parsed)
            self.assertNotIn(fake, exc_parsed["exc"])

        logger = ra_common.get_logger("ra.test.common")
        self.assertTrue(logger.handlers)

    def test_retry_policy_and_async(self) -> None:
        policy = ra_common.RetryPolicy(attempts=3, base_delay=0.01, max_delay=0.05, jitter=0.1)
        self.assertGreaterEqual(policy.delay_for(0), 0.0)

        with self.assertRaises(ra_common.RaConfigError):
            asyncio.run(
                ra_common.retry_async(
                    lambda: asyncio.sleep(0),
                    policy=ra_common.RetryPolicy(attempts=0),
                )
            )

        attempts = {"n": 0}
        sleeps: list[float] = []

        async def _flaky() -> str:
            attempts["n"] += 1
            if attempts["n"] < 2:
                raise ra_common.RaProviderError("transient", status_code=429, retryable=True)
            return "done"

        async def _sleep(d: float) -> None:
            sleeps.append(d)

        res = asyncio.run(ra_common.retry_async(_flaky, policy=policy, sleep_fn=_sleep))
        self.assertEqual(res, "done")
        self.assertEqual(len(sleeps), 1)

        async def _fatal() -> str:
            raise ra_common.RaConfigError("fatal")

        with self.assertRaises(ra_common.RaConfigError):
            asyncio.run(
                ra_common.retry_async(
                    _fatal,
                    policy=policy,
                    retry_if=lambda e: False,
                    sleep_fn=_sleep,
                )
            )

    def test_env_read_write_and_chmod(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            self.assertEqual(ra_common.read_env_file(env_path), {})
            env_path.write_text(
                "# comment\n\nexport FOO='bar'\nOLD=1\nNOEQUALS\n",
                encoding="utf-8",
            )
            data = ra_common.read_env_file(env_path)
            self.assertEqual(data["FOO"], "bar")
            self.assertEqual(data["OLD"], "1")

            ra_common.write_env_file(env_path, {"OLD": "2", "NEW": "hello"})
            updated = ra_common.read_env_file(env_path)
            self.assertEqual(updated["OLD"], "2")
            self.assertEqual(updated["NEW"], "hello")
            self.assertIn("# comment", env_path.read_text(encoding="utf-8"))
            if os.name == "posix":
                mode = stat.S_IMODE(env_path.stat().st_mode)
                self.assertEqual(mode, 0o600)

            loaded = ra_common.load_env_with_defaults(env_path)
            self.assertEqual(loaded["NEW"], "hello")

            removed = ra_common.remove_env_keys(env_path, ["OLD", "MISSING"])
            self.assertEqual(removed, ["OLD"])
            after = ra_common.read_env_file(env_path)
            self.assertNotIn("OLD", after)
            self.assertEqual(after["NEW"], "hello")
            self.assertIn("# comment", env_path.read_text(encoding="utf-8"))
            self.assertEqual(ra_common.remove_env_keys(Path(tmp) / "nope", ["X"]), [])

    def test_async_fs_json_http_sqlite_subprocess(self) -> None:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _LoopbackHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                jpath = Path(tmp) / "sub" / "data.json"
                asyncio.run(ra_common.write_json_async(jpath, {"a": 1}))
                self.assertEqual(asyncio.run(ra_common.read_json_async(jpath)), {"a": 1})

                r_ok = asyncio.run(ra_common.http_request_async(f"http://127.0.0.1:{port}/ok"))
                self.assertEqual(r_ok.status, 200)
                r_404 = asyncio.run(ra_common.http_request_async(f"http://127.0.0.1:{port}/missing"))
                self.assertEqual(r_404.status, 404)
                r_post = asyncio.run(
                    ra_common.http_request_async(
                        f"http://127.0.0.1:{port}/echo",
                        method="POST",
                        json_body={"ping": True},
                    )
                )
                self.assertEqual(json.loads(r_post.body), {"ping": True})

                with self.assertRaises(ra_common.RaProviderError):
                    asyncio.run(
                        ra_common.http_request_async("http://127.0.0.1:1/fail", timeout=1.0)
                    )

                rc, out, _ = asyncio.run(
                    ra_common.run_subprocess_async([sys.executable, "-c", "print('hi')"])
                )
                self.assertEqual(rc, 0)
                self.assertEqual(out.strip(), "hi")

                with self.assertRaises(ra_common.RaConfigError):
                    asyncio.run(ra_common.run_subprocess_async([]))

                with self.assertRaises(ra_common.RaTimeoutError):
                    asyncio.run(
                        ra_common.run_subprocess_async(
                            [sys.executable, "-c", "import time; time.sleep(2)"],
                            timeout=0.05,
                        )
                    )

                db = Path(tmp) / "test.db"
                val = asyncio.run(
                    ra_common.run_sqlite_async(db, lambda c: c.execute("SELECT 7").fetchone()[0])
                )
                self.assertEqual(val, 7)

                handoff = Path(tmp) / "handoff.json"
                self.assertEqual(asyncio.run(ra_common.read_handoff_async(handoff)), {})
                saved = asyncio.run(
                    ra_common.write_handoff_async({"stage": "BUILD"}, handoff)
                )
                self.assertIn("updated_at", saved)
                self.assertEqual(
                    asyncio.run(ra_common.read_handoff_async(handoff))["stage"],
                    "BUILD",
                )
                handoff.write_text("{bad", encoding="utf-8")
                self.assertEqual(asyncio.run(ra_common.read_handoff_async(handoff)), {})

                self.assertGreaterEqual(ra_common.detect_host_ram_gib(), 0.0)
        finally:
            server.shutdown()
            server.server_close()

    def test_estimate_tokens_and_truncate_middle(self) -> None:
        self.assertEqual(ra_common.estimate_tokens(""), 0)
        self.assertEqual(ra_common.estimate_tokens("abcd"), 1)
        self.assertEqual(ra_common.estimate_tokens("abcde"), 2)
        self.assertEqual(ra_common.truncate_middle("short", max_chars=20), "short")
        self.assertEqual(ra_common.truncate_middle("short", max_chars=0), "short")
        self.assertEqual(ra_common.truncate_middle("a" * 50, max_chars=10), "a" * 10)
        mid = ra_common.truncate_middle("HEAD" + "x" * 200 + "TAIL", max_chars=40)
        self.assertIn("...[truncated]...", mid)
        self.assertTrue(mid.startswith("HEAD"))
        self.assertTrue(mid.endswith("TAIL"))

    def test_read_windows_user_env_noop_on_posix(self) -> None:
        if os.name != "nt":
            self.assertEqual(ra_common._read_windows_user_env(), {})

        class _FakeKey:
            def __enter__(self) -> _FakeKey:
                return self

            def __exit__(self, *args: Any) -> None:
                return None

        class _FakeWinreg:
            HKEY_LOCAL_MACHINE = 0
            HKEY_CURRENT_USER = 1

            def __init__(
                self,
                items_by_hive: dict[int, list[tuple[Any, Any, int]]],
                fail: bool = False,
            ) -> None:
                self._items_by_hive = items_by_hive
                self._current: list[tuple[Any, Any, int]] = []
                self._fail = fail

            def OpenKey(self, root: Any, subkey: str) -> _FakeKey:
                if self._fail:
                    raise OSError("denied")
                self._current = self._items_by_hive.get(int(root), [])
                return _FakeKey()

            def EnumValue(self, key: Any, idx: int) -> tuple[Any, Any, int]:
                if idx >= len(self._current):
                    raise OSError("done")
                return self._current[idx]

        fake_mod = _FakeWinreg(
            {
                0: [("SYS_KEY", "sys", 1), ("SHARED", "from_sys", 1)],
                1: [
                    ("WIN_KEY", "  val  ", 1),
                    ("SHARED", "from_usr", 1),
                    ("EMPTY", "  ", 1),
                    (123, "bad", 1),
                ],
            }
        )
        with (
            patch.object(ra_common.os, "name", "nt"),
            patch("importlib.import_module", return_value=fake_mod),
        ):
            self.assertEqual(
                ra_common._read_windows_user_env(),
                {"SYS_KEY": "sys", "WIN_KEY": "val", "SHARED": "from_usr"},
            )

        with (
            patch.object(ra_common.os, "name", "nt"),
            patch("importlib.import_module", return_value=_FakeWinreg({}, fail=True)),
        ):
            self.assertEqual(ra_common._read_windows_user_env(), {})

        with (
            patch.object(ra_common.os, "name", "nt"),
            patch("importlib.import_module", side_effect=ImportError("no winreg")),
        ):
            self.assertEqual(ra_common._read_windows_user_env(), {})

        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text("FROM_FILE=1\nOVERRIDE=file\n", encoding="utf-8")
            with (
                patch.object(
                    ra_common,
                    "_read_windows_user_env",
                    return_value={"FROM_REG": "reg", "OVERRIDE": "reg"},
                ),
                patch.dict(os.environ, {"FROM_PROC": "proc"}, clear=False),
            ):
                merged = ra_common.load_env_with_defaults(env_path)
            self.assertEqual(merged["FROM_REG"], "reg")
            self.assertEqual(merged["FROM_FILE"], "1")
            self.assertEqual(merged["OVERRIDE"], "file")
            self.assertEqual(merged["FROM_PROC"], "proc")


if __name__ == "__main__":
    unittest.main()
