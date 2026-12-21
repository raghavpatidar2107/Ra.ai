from __future__ import annotations

import asyncio
import http.server
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import ra_doctor  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


class _FccHandler(http.server.BaseHTTPRequestHandler):
    status_code = 200

    def do_GET(self) -> None:
        self.send_response(self.status_code)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, format: str, *args: Any) -> None:
        return


class TestDoctor(unittest.TestCase):
    def test_fcc_probe_and_doctor_report(self) -> None:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FccHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            _FccHandler.status_code = 200
            report = asyncio.run(
                ra_doctor.run_doctor_async(
                    REPO_ROOT,
                    fcc_url=f"http://127.0.0.1:{port}/admin",
                    env={"NVIDIA_API_KEY": "k"},
                )
            )
            self.assertTrue(report["ok"])
            self.assertTrue(report["fcc_server"]["ok"])
            self.assertTrue(report["secret_scan"]["ok"])
            text = ra_doctor._format_human_report(report)
            self.assertIn("UP (200)", text)

            _FccHandler.status_code = 500
            bad_probe = asyncio.run(ra_doctor.probe_fcc_server_async(f"http://127.0.0.1:{port}/admin"))
            self.assertFalse(bad_probe["ok"])
        finally:
            server.shutdown()
            server.server_close()

        down_probe = asyncio.run(ra_doctor.probe_fcc_server_async("http://127.0.0.1:1/admin"))
        self.assertFalse(down_probe["ok"])

    def test_secret_scan_detects_leak_and_ignores_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_key = "nvapi-" + "Z" * 20
            (root / ".env").write_text(f"NVIDIA_API_KEY={fake_key}\n", encoding="utf-8")
            self.assertEqual(ra_doctor.scan_repo_secrets(root), [])
            (root / "leak.py").write_text(f'K = "{fake_key}"\n', encoding="utf-8")
            self.assertEqual(ra_doctor.scan_repo_secrets(root), ["leak.py"])

    def test_cli(self) -> None:
        self.assertEqual(ra_doctor.main(["--root", str(REPO_ROOT)]), 0)
        self.assertEqual(ra_doctor.main(["--root", str(REPO_ROOT), "--json"]), 0)


if __name__ == "__main__":
    unittest.main()
