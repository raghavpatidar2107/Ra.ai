from __future__ import annotations

import asyncio
import http.server
import json
import sys
import tempfile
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
    routes: ClassVar[dict[str, tuple[int, str, dict[str, str]]]] = {}

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        _ = self.rfile.read(length)
        status, body, extra_headers = self.routes.get(
            self.path, (404, '{"error":"missing"}', {})
        )
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        for k, v in extra_headers.items():
            self.send_header(k, v)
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

    def test_ten_provider_catalog_and_power_token_ranking(self) -> None:
        self.assertEqual(len(ra_router.PROVIDERS), 10)
        ranked = ra_router.ranked_provider_names(include_local=True)
        self.assertEqual(ranked[-1], "ollama")
        self.assertEqual(ranked[0], "cerebras")
        self.assertEqual(ra_router.PROVIDERS["cerebras"].power_token_score, 91.2)
        self.assertEqual(ra_router.PROVIDERS["nvidia"].power_token_score, 90.2)
        self.assertEqual(ra_router.PROVIDERS["google"].power_token_score, 89.5)

    def test_ollama_ram_selection(self) -> None:
        self.assertEqual(ra_router.select_ollama_model_for_ram(4.0), "lfm3:1.7b")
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

    def test_cooldown_classification_and_health_skipping(self) -> None:
        cat_auth, cd_auth = ra_router.classify_failure(
            ra_common.RaProviderError("bad", status_code=401)
        )
        self.assertEqual((cat_auth, cd_auth), ("auth_error", 1800.0))

        cat_quota, cd_quota = ra_router.classify_failure(
            ra_common.RaProviderError("limit", status_code=429, retry_after=90.0)
        )
        self.assertEqual((cat_quota, cd_quota), ("quota_exhausted", 90.0))

        cat_to, cd_to = ra_router.classify_failure(ra_common.RaTimeoutError("timeout"))
        self.assertEqual((cat_to, cd_to), ("timeout", 120.0))

        self.assertEqual(ra_router._parse_retry_after({"retry-after": "15"}), 15.0)
        self.assertIsNone(ra_router._parse_retry_after({"retry-after": "invalid"}))
        self.assertIsNone(ra_router._parse_retry_after({}))

        env = {"CEREBRAS_API_KEY": "k1", "NVIDIA_API_KEY": "k2"}
        health = {"cerebras": {"cooldown_until": 5000.0, "category": "auth_error"}}
        ordered = ra_router.resolve_candidate_providers(env, health=health, now_ts=1000.0)
        self.assertEqual(ordered, ["nvidia", "cerebras"])

        with tempfile.TemporaryDirectory() as tmp:
            hp = Path(tmp) / "health.json"
            asyncio.run(
                ra_router.record_cooldown_async(
                    "cerebras",
                    category="auth_error",
                    cooldown_seconds=60.0,
                    reason="401",
                    health_path=hp,
                    now_ts=100.0,
                )
            )
            self.assertIn("cerebras", asyncio.run(ra_router.load_health_async(hp)))
            asyncio.run(ra_router.clear_provider_health_async("cerebras", health_path=hp))
            self.assertEqual(asyncio.run(ra_router.load_health_async(hp)), {})
            asyncio.run(ra_router.clear_provider_health_async(health_path=hp))

    def test_failover_and_parallel_tasks_via_loopback(self) -> None:
        _MockLLMHandler.routes = {
            "/fail401": (401, '{"error":"bad key"}', {}),
            "/fail429": (429, '{"error":"rate limit"}', {"Retry-After": "12"}),
            "/fail503": (503, '{"error":"DEGRADED"}', {}),
            "/fail_empty": (200, '{"choices":[{"message":{"content":""}}]}', {}),
            "/fail_json": (200, "not-json", {}),
            "/fail_nonobj": (200, "[]", {}),
            "/fail_400": (400, '{"error":"bad"}', {}),
            "/fail_degraded": (418, '{"error":"DEGRADED"}', {}),
            "/ok": (
                200,
                json.dumps(
                    {
                        "model": "mock-m",
                        "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}],
                    }
                ),
                {},
            ),
        }
        p_401 = ra_router.ProviderSpec(
            name="p1",
            env_key="P1_KEY",
            endpoint=self._url("/fail401"),
            default_model="m1",
            fallback_models=(),
            signup_url="https://example.com",
            power_score=99,
            token_score=99,
        )
        p_ok = ra_router.ProviderSpec(
            name="p2",
            env_key="P2_KEY",
            endpoint=self._url("/ok"),
            default_model="m2",
            fallback_models=("m2b",),
            signup_url="https://example.com",
            power_score=80,
            token_score=80,
        )
        extras = [
            ra_router.ProviderSpec(
                name=f"x{i}",
                env_key=f"X{i}_KEY",
                endpoint=self._url(path),
                default_model="m",
                fallback_models=(),
                signup_url="https://example.com",
                power_score=50,
                token_score=50,
            )
            for i, path in enumerate(
                ("/fail429", "/fail503", "/fail_empty", "/fail_json", "/fail_nonobj",
                 "/fail_400", "/fail_degraded")
            )
        ]

        with self.assertRaises(ra_common.RaConfigError):
            asyncio.run(ra_router.call_provider_async(p_ok, prompt="hi", env={}))

        for spec in (p_401, *extras):
            with self.assertRaises(ra_common.RaProviderError):
                asyncio.run(
                    ra_router.call_provider_async(
                        spec,
                        prompt="hi",
                        env={spec.env_key: "k"},
                        policy=ra_common.RetryPolicy(attempts=1, base_delay=0.0, max_delay=0.0),
                    )
                )

        patched = {"p1": p_401, "p2": p_ok}
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            ra_router.PROVIDERS, patched, clear=True
        ):
            hp = Path(tmp) / "provider_health.json"
            res = asyncio.run(
                ra_router.route_prompt_async(
                    "Reply OK",
                    env={"P1_KEY": "k1", "P2_KEY": "k2"},
                    system="sys",
                    health_path=hp,
                )
            )
            self.assertEqual(res["provider"], "p2")
            self.assertEqual(res["text"], "OK")
            health = asyncio.run(ra_router.load_health_async(hp))
            self.assertEqual(health["p1"]["category"], "auth_error")

            # Bounded parallel fan-out (including >4 clamp check + empty prompt)
            tasks = [
                {"id": "t1", "prompt": "a"},
                {"id": "t2", "prompt": "b"},
                {"id": "t3", "prompt": ""},
                {"id": "t4", "prompt": "c"},
                {"id": "t5", "prompt": "d"},
            ]
            summaries = asyncio.run(
                ra_router.run_parallel_tasks_async(
                    tasks,
                    max_workers=10,
                    env={"P2_KEY": "k2"},
                    health_path=hp,
                )
            )
            self.assertEqual(len(summaries), 5)
            self.assertTrue(summaries[0]["ok"])
            self.assertFalse(summaries[2]["ok"])
            self.assertEqual(
                asyncio.run(ra_router.run_parallel_tasks_async([], env={"P2_KEY": "k2"})), []
            )

            probe = asyncio.run(ra_router.probe_provider_async("p2", env={"P2_KEY": "k2"}))
            self.assertTrue(probe["ok"])
            probe_fail = asyncio.run(ra_router.probe_provider_async("p1", env={"P1_KEY": "k1"}))
            self.assertFalse(probe_fail["ok"])

    def test_cli_modes(self) -> None:
        self.assertEqual(ra_router.main(["--list-providers"]), 0)
        self.assertEqual(ra_router.main(["--list-providers", "--json"]), 0)
        self.assertEqual(ra_router.main([]), 1)
        self.assertEqual(ra_router.main(["--probe", "nonexistent"]), 1)

        with tempfile.TemporaryDirectory() as tmp:
            hp = Path(tmp) / "h.json"
            tasks_file = Path(tmp) / "tasks.json"
            tasks_file.write_text(json.dumps([{"id": "x", "prompt": "hi"}]), encoding="utf-8")

            async def _fake_route(*args: object, **kwargs: object) -> dict[str, object]:
                return {"provider": "cerebras", "model": "m", "text": "OK", "truncated": True}

            with patch.object(ra_router, "DEFAULT_HEALTH_PATH", hp):
                self.assertEqual(ra_router.main(["--reset-health"]), 0)

            with patch.object(ra_router, "route_prompt_async", side_effect=_fake_route):
                self.assertEqual(ra_router.main(["--prompt", "hi"]), 0)
                self.assertEqual(ra_router.main(["--prompt", "hi", "--json"]), 0)
                self.assertEqual(
                    ra_router.main(["--parallel-tasks", str(tasks_file), "--max-workers", "2"]),
                    0,
                )

            tasks_file.write_text("{}", encoding="utf-8")
            self.assertEqual(ra_router.main(["--parallel-tasks", str(tasks_file)]), 1)

            with patch.object(
                ra_router,
                "route_prompt_async",
                side_effect=ra_common.RaProviderError("boom"),
            ):
                self.assertEqual(ra_router.main(["--prompt", "hi"]), 1)


if __name__ == "__main__":
    unittest.main()
