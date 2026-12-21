from __future__ import annotations

import asyncio
import http.server
import json
import sys
import threading
import unittest
from pathlib import Path
from typing import Any, ClassVar
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import ra_common  # noqa: E402
import ra_router  # noqa: E402


class _MockLLMHandler(http.server.BaseHTTPRequestHandler):
    routes: ClassVar[dict[str, tuple[int, str]]] = {}

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        _ = self.rfile.read(length)
        status, body = self.routes.get(self.path, (404, '{"error":"missing"}'))
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))

    def log_message(self, format: str, *args: Any) -> None:
        return


class TestRouter(unittest.TestCase):
    def setUp(self) -> None:
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _MockLLMHandler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        _MockLLMHandler.routes = {}

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def _url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def test_ollama_ram_selection(self) -> None:
        self.assertEqual(ra_router.select_ollama_model_for_ram(4.0), "qwen3:8b")
        self.assertEqual(ra_router.select_ollama_model_for_ram(12.0), "gpt-oss:20b")
        self.assertEqual(ra_router.select_ollama_model_for_ram(32.0), "qwen3-coder:30b")

    def test_openrouter_requires_free_suffix(self) -> None:
        spec = ra_router.PROVIDERS["openrouter"]
        with self.assertRaises(ra_common.RaConfigError):
            ra_router._model_for(spec, {}, "openai/gpt-4o")
        self.assertEqual(
            ra_router._model_for(spec, {}, "qwen/qwen3-coder:free"),
            "qwen/qwen3-coder:free",
        )

    def test_extract_completion_text_variants(self) -> None:
        self.assertEqual(ra_router.extract_completion_text({}), ("", False))
        self.assertEqual(ra_router.extract_completion_text({"choices": ["bad"]}), ("", False))
        self.assertEqual(
            ra_router.extract_completion_text({"choices": [{"finish_reason": "length"}]}),
            ("", True),
        )
        self.assertEqual(
            ra_router.extract_completion_text(
                {"choices": [{"message": {"content": "  hi  "}, "finish_reason": "stop"}]}
            ),
            ("hi", False),
        )
        self.assertEqual(
            ra_router.extract_completion_text(
                {
                    "choices": [
                        {
                            "message": {"content": "", "reasoning_content": "thought"},
                            "finish_reason": "length",
                        }
                    ]
                }
            ),
            ("thought", True),
        )
        self.assertEqual(
            ra_router.extract_completion_text({"choices": [{"message": {"content": "  "}}]}),
            ("", False),
        )

    def test_endpoint_and_candidate_resolution(self) -> None:
        cf = ra_router.PROVIDERS["cloudflare"]
        with self.assertRaises(ra_common.RaConfigError):
            ra_router._endpoint_for(cf, {})
        self.assertIn("acct123", ra_router._endpoint_for(cf, {"CLOUDFLARE_ACCOUNT_ID": "acct123"}))

        ol = ra_router.PROVIDERS["ollama"]
        self.assertTrue(ra_router._endpoint_for(ol, {}).endswith("/v1/chat/completions"))

        env = {
            "NVIDIA_API_KEY": "k1",
            "GROQ_API_KEY": "k2",
            "GEMINI_API_KEY": "k3",
            "RA_PROVIDER_ORDER": "groq,nvidia,google,unknown",
            "RA_MAX_PROVIDERS": "2",
        }
        self.assertEqual(ra_router.resolve_candidate_providers(env), ["groq", "nvidia"])
        self.assertEqual(ra_router.resolve_candidate_providers(env, requested="google"), ["google"])
        with self.assertRaises(ra_common.RaConfigError):
            ra_router.resolve_candidate_providers(env, requested="nope")

        cfg_order = ra_router.resolve_candidate_providers(
            {"NVIDIA_API_KEY": "k1", "GROQ_API_KEY": "k2"},
            config_data={"provider_order": ["groq", "nvidia"], "max_providers": 1},
        )
        self.assertEqual(cfg_order, ["groq"])

    def test_chunk_lines(self) -> None:
        self.assertEqual(ra_router.chunk_lines("a\nb\nc", 2), ["a\nb", "c"])
        self.assertEqual(ra_router.chunk_lines("", 2), [])
        self.assertEqual(ra_router.chunk_lines("abc", 0), ["abc"])

    def test_call_failover_and_probe_via_loopback(self) -> None:
        _MockLLMHandler.routes = {
            "/fail503": (503, '{"error":"DEGRADED"}'),
            "/fail_empty": (200, '{"choices":[{"message":{"content":""}}]}'),
            "/fail_json": (200, "not-json"),
            "/fail_nonobj": (200, "[]"),
            "/fail_400": (400, '{"error":"bad"}'),
            "/fail_degraded": (418, '{"error":"DEGRADED"}'),
            "/ok": (
                200,
                json.dumps(
                    {
                        "model": "mock-m",
                        "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}],
                    }
                ),
            ),
        }
        p_empty = ra_router.ProviderSpec(
            name="p1",
            env_key="P1_KEY",
            endpoint=self._url("/fail_empty"),
            default_model="m1",
            fallback_models=(),
            signup_url="https://example.com",
        )
        p_ok = ra_router.ProviderSpec(
            name="p2",
            env_key="P2_KEY",
            endpoint=self._url("/ok"),
            default_model="m2",
            fallback_models=("m2b",),
            signup_url="https://example.com",
        )
        p_503 = ra_router.ProviderSpec(
            name="p3",
            env_key="P3_KEY",
            endpoint=self._url("/fail503"),
            default_model="m3",
            fallback_models=(),
            signup_url="https://example.com",
        )
        p_json = ra_router.ProviderSpec(
            name="p4",
            env_key="P4_KEY",
            endpoint=self._url("/fail_json"),
            default_model="m4",
            fallback_models=(),
            signup_url="https://example.com",
        )
        p_nonobj = ra_router.ProviderSpec(
            name="p5",
            env_key="P5_KEY",
            endpoint=self._url("/fail_nonobj"),
            default_model="m5",
            fallback_models=(),
            signup_url="https://example.com",
        )
        p_400 = ra_router.ProviderSpec(
            name="p6",
            env_key="P6_KEY",
            endpoint=self._url("/fail_400"),
            default_model="m6",
            fallback_models=(),
            signup_url="https://example.com",
        )
        p_deg = ra_router.ProviderSpec(
            name="p7",
            env_key="P7_KEY",
            endpoint=self._url("/fail_degraded"),
            default_model="m7",
            fallback_models=(),
            signup_url="https://example.com",
        )

        with self.assertRaises(ra_common.RaConfigError):
            asyncio.run(ra_router.call_provider_async(p_ok, prompt="hi", env={}))

        for spec in (p_empty, p_503, p_json, p_nonobj, p_400, p_deg):
            with self.assertRaises(ra_common.RaProviderError):
                asyncio.run(
                    ra_router.call_provider_async(
                        spec,
                        prompt="hi",
                        env={spec.env_key: "k"},
                        policy=ra_common.RetryPolicy(attempts=1, base_delay=0.0, max_delay=0.0),
                    )
                )

        patched = {"p1": p_empty, "p2": p_ok}
        with patch.dict(ra_router.PROVIDERS, patched, clear=True), patch.object(
            ra_router, "DEFAULT_ORDER", ("p1", "p2")
        ):
            res = asyncio.run(
                ra_router.route_prompt_async(
                    "Reply OK",
                    env={"P1_KEY": "k1", "P2_KEY": "k2"},
                    system="sys",
                )
            )
            self.assertEqual(res["provider"], "p2")
            self.assertEqual(res["text"], "OK")

            probe = asyncio.run(ra_router.probe_provider_async("p2", env={"P2_KEY": "k2"}))
            self.assertTrue(probe["ok"])
            self.assertEqual(probe["model"], "mock-m")

            probe_fail = asyncio.run(ra_router.probe_provider_async("p1", env={"P1_KEY": "k1"}))
            self.assertFalse(probe_fail["ok"])

            with self.assertRaises(ra_common.RaConfigError):
                asyncio.run(ra_router.probe_provider_async("unknown", env={}))

            with self.assertRaises(ra_common.RaProviderError):
                asyncio.run(ra_router.route_prompt_async("hi", env={}))

            with self.assertRaises(ra_common.RaProviderError):
                asyncio.run(ra_router.route_prompt_async("hi", env={"P1_KEY": "k1"}))

    def test_cli_list_and_errors(self) -> None:
        self.assertEqual(ra_router.main(["--list-providers"]), 0)
        self.assertEqual(ra_router.main(["--list-providers", "--json"]), 0)
        self.assertEqual(ra_router.main([]), 1)
        self.assertEqual(ra_router.main(["--probe", "nonexistent"]), 1)

        async def _fake_route(*args: object, **kwargs: object) -> dict[str, object]:
            return {"provider": "nvidia", "model": "m", "text": "OK", "truncated": True}

        with patch.object(ra_router, "route_prompt_async", side_effect=_fake_route):
            self.assertEqual(ra_router.main(["--prompt", "hi"]), 0)
            self.assertEqual(ra_router.main(["--prompt", "hi", "--json"]), 0)

        with patch.object(
            ra_router,
            "route_prompt_async",
            side_effect=ra_common.RaProviderError("boom"),
        ):
            self.assertEqual(ra_router.main(["--prompt", "hi"]), 1)


if __name__ == "__main__":
    unittest.main()
