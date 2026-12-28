from __future__ import annotations

import asyncio
import contextlib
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
    get_routes: ClassVar[dict[str, tuple[int, str]]] = {}

    def do_GET(self) -> None:
        status, body = self.get_routes.get(self.path, (404, "{}"))
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8", errors="ignore")
        model = ""
        with contextlib.suppress(json.JSONDecodeError):
            model = str(json.loads(raw).get("model", ""))
        key = f"{self.path}?model={model}"
        status, body, extra_headers = self.routes.get(
            key, self.routes.get(self.path, (404, '{"error":"missing"}', {}))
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
        _MockLLMHandler.get_routes = {}

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def _url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def test_ten_provider_catalog_and_refreshed_slugs(self) -> None:
        self.assertEqual(len(ra_router.PROVIDERS), 10)
        catalog = ra_router.catalog_provider_names(include_local=True)
        self.assertEqual(catalog[-1], "ollama")
        self.assertEqual(catalog[0], "cerebras")
        self.assertNotIn(
            "meta/llama-3.3-70b-instruct",
            ra_router.PROVIDERS["nvidia"].fallback_models,
        )
        self.assertEqual(ra_router.PROVIDERS["mistral"].default_model, "mistral-small-latest")
        self.assertEqual(ra_router.PROVIDERS["openrouter"].default_model, "openrouter/free")
        self.assertEqual(
            ra_router.PROVIDERS["cloudflare"].default_model,
            "@cf/deepseek-ai/deepseek-v4.1-flash-1214",
        )

    def test_endpoint_model_and_config_helpers(self) -> None:
        cf = ra_router.PROVIDERS["cloudflare"]
        with self.assertRaises(ra_common.RaConfigError):
            ra_router._endpoint_for(cf, {})
        self.assertIn("acct1", ra_router._endpoint_for(cf, {"CLOUDFLARE_ACCOUNT_ID": "acct1"}))

        ol = ra_router.PROVIDERS["ollama"]
        self.assertTrue(ra_router._endpoint_for(ol, {}).endswith("/v1/chat/completions"))
        self.assertIn(
            ra_router._model_for(ol, {}, None),
            {"lfm3:1.7b", "gpt-oss:20b", "qwen3-coder:30b"},
        )
        self.assertEqual(
            ra_router._model_for(cf, {"RA_MODEL_CLOUDFLARE": "custom"}, None),
            "custom",
        )

        or_spec = ra_router.PROVIDERS["openrouter"]
        self.assertEqual(ra_router._model_for(or_spec, {}, "openrouter/free"), "openrouter/free")
        self.assertEqual(
            ra_router._model_for(or_spec, {}, "google/gemma-4-31b-it:free"),
            "google/gemma-4-31b-it:free",
        )
        with self.assertRaises(ra_common.RaConfigError):
            ra_router._model_for(or_spec, {}, "openai/gpt-4o")

        self.assertTrue(ra_router._is_provider_configured(ol, {"OLLAMA_HOST": "http://x"}))
        self.assertFalse(ra_router._is_provider_configured(cf, {}))
        self.assertFalse(ra_router._is_provider_configured(cf, {"CLOUDFLARE_API_TOKEN": "t"}))

        order_env, max_env = ra_router._load_provider_config(
            {"RA_PROVIDER_ORDER": "groq,nvidia", "RA_MAX_PROVIDERS": "3"}
        )
        self.assertEqual(order_env[:2], ["groq", "nvidia"])
        self.assertEqual(max_env, 3)

        order_cfg, max_cfg = ra_router._load_provider_config(
            {},
            {"provider_order": ["google", "mistral"], "max_providers": 2},
        )
        self.assertEqual(order_cfg[:2], ["google", "mistral"])
        self.assertEqual(max_cfg, 2)

        self.assertEqual(
            ra_router.resolve_candidate_providers({}, requested="nvidia"),
            ["nvidia"],
        )
        with self.assertRaises(ra_common.RaConfigError):
            ra_router.resolve_candidate_providers({}, requested="unknown")

    def test_ollama_ram_and_chunking_and_extract(self) -> None:
        self.assertEqual(ra_router.select_ollama_model_for_ram(4.0), "lfm3:1.7b")
        self.assertEqual(ra_router.select_ollama_model_for_ram(12.0), "gpt-oss:20b")
        self.assertEqual(ra_router.select_ollama_model_for_ram(32.0), "qwen3-coder:30b")
        self.assertEqual(ra_router.chunk_lines("a\nb\nc", 2), ["a\nb", "c"])
        self.assertEqual(ra_router.chunk_lines("", 2), [])
        self.assertEqual(ra_router.chunk_lines("abc", 0), ["abc"])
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

    def test_model_retired_410_404_and_health(self) -> None:
        cat_410, cd_410 = ra_router.classify_failure(
            ra_common.RaProviderError("gone", status_code=410)
        )
        self.assertEqual((cat_410, cd_410), ("model_retired", 86400.0))
        cat_404, cd_404 = ra_router.classify_failure(
            ra_common.RaProviderError("missing", status_code=404)
        )
        self.assertEqual((cat_404, cd_404), ("model_retired", 86400.0))
        cat_auth, cd_auth = ra_router.classify_failure(
            ra_common.RaProviderError("bad", status_code=401)
        )
        self.assertEqual((cat_auth, cd_auth), ("auth_error", 1800.0))
        cat_quota, cd_quota = ra_router.classify_failure(
            ra_common.RaProviderError("limit", status_code=429, retry_after=90.0)
        )
        self.assertEqual((cat_quota, cd_quota), ("quota_exhausted", 90.0))
        self.assertEqual(
            ra_router.classify_failure(ra_common.RaTimeoutError("to")),
            ("timeout", 120.0),
        )
        self.assertEqual(
            ra_router.classify_failure(RuntimeError("misc")),
            ("transient", 120.0),
        )
        self.assertEqual(ra_router._parse_retry_after({"retry-after": "15"}), 15.0)
        self.assertIsNone(ra_router._parse_retry_after({"retry-after": "bad"}))
        self.assertIsNone(ra_router._parse_retry_after({}))

        with tempfile.TemporaryDirectory() as tmp:
            hp = Path(tmp) / "health.json"
            self.assertEqual(asyncio.run(ra_router.load_health_async(hp)), {})
            hp.write_text("{corrupt", encoding="utf-8")
            self.assertEqual(asyncio.run(ra_router.load_health_async(hp)), {})
            asyncio.run(
                ra_router.record_cooldown_async(
                    "nvidia:old",
                    category="model_retired",
                    cooldown_seconds=86400.0,
                    reason="410",
                    health_path=hp,
                    now_ts=100.0,
                )
            )
            asyncio.run(ra_router.clear_provider_health_async("missing-key", health_path=hp))
            asyncio.run(ra_router.clear_provider_health_async("nvidia:old", health_path=hp))
            self.assertEqual(asyncio.run(ra_router.load_health_async(hp)), {})
            asyncio.run(ra_router.clear_provider_health_async(health_path=hp))

    def test_in_provider_fallback_and_live_discovery(self) -> None:
        _MockLLMHandler.routes = {
            "/chat?model=dead-1": (410, '{"error":"gone"}', {}),
            "/chat?model=dead-2": (404, '{"error":"missing"}', {}),
            "/chat?model=live-ok": (
                200,
                json.dumps(
                    {
                        "model": "live-ok",
                        "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}],
                    }
                ),
                {},
            ),
        }
        _MockLLMHandler.get_routes = {
            "/models": (
                200,
                json.dumps(
                    {
                        "data": [
                            {"id": "vendor/embed-1b"},
                            {"id": "vendor/paid-model"},
                            {"id": "live-ok:free"},
                        ]
                    }
                ),
            ),
            "/models_plain": (
                200,
                json.dumps(
                    {
                        "data": [
                            {"id": "nvidia/embed-qa-4"},
                            {"id": "live-ok"},
                        ]
                    }
                ),
            ),
            "/models_bad": (500, "{}"),
        }
        spec_plain = ra_router.ProviderSpec(
            name="pdisc",
            env_key="PD_KEY",
            endpoint=self._url("/chat"),
            models_endpoint=self._url("/models_plain"),
            default_model="dead-1",
            fallback_models=("dead-2",),
            signup_url="https://example.com",
        )
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            ra_router.PROVIDERS, {"pdisc": spec_plain}, clear=True
        ):
            hp = Path(tmp) / "h.json"
            res = asyncio.run(
                ra_router.route_prompt_async(
                    "Reply OK",
                    env={"PD_KEY": "k"},
                    health_path=hp,
                )
            )
            self.assertEqual(res["model"], "live-ok")
            health = asyncio.run(ra_router.load_health_async(hp))
            # Both dead slugs recorded for 24h; provider itself NOT cooled down!
            self.assertEqual(health["pdisc:dead-1"]["category"], "model_retired")
            self.assertEqual(health["pdisc:dead-2"]["category"], "model_retired")
            self.assertNotIn("pdisc", health)

        # OpenRouter :free filtering in discovery
        spec_or = ra_router.ProviderSpec(
            name="por",
            env_key="PO_KEY",
            endpoint=self._url("/chat"),
            models_endpoint=self._url("/models"),
            default_model="dead-1:free",
            fallback_models=(),
            signup_url="https://example.com",
            requires_free_suffix=True,
        )
        found = asyncio.run(
            ra_router.discover_live_models_async(spec_or, env={"PO_KEY": "k"}, exclude=set())
        )
        self.assertEqual(found, ["live-ok:free"])

        spec_bad = ra_router.ProviderSpec(
            name="pbad",
            env_key="PB_KEY",
            endpoint=self._url("/chat"),
            models_endpoint=self._url("/models_bad"),
            default_model="m",
            fallback_models=(),
            signup_url="https://example.com",
        )
        self.assertEqual(
            asyncio.run(
                ra_router.discover_live_models_async(spec_bad, env={"PB_KEY": "k"}, exclude=set())
            ),
            [],
        )
        spec_nomodels = ra_router.ProviderSpec(
            name="pnm",
            env_key="PN_KEY",
            endpoint=self._url("/chat"),
            default_model="m",
            fallback_models=(),
            signup_url="https://example.com",
        )
        self.assertEqual(
            asyncio.run(
                ra_router.discover_live_models_async(
                    spec_nomodels, env={"PN_KEY": "k"}, exclude=set()
                )
            ),
            [],
        )

    def test_cross_provider_failover_errors_and_parallel(self) -> None:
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
        )
        p_ok = ra_router.ProviderSpec(
            name="p2",
            env_key="P2_KEY",
            endpoint=self._url("/ok"),
            default_model="m2",
            fallback_models=("m2b",),
            signup_url="https://example.com",
        )
        extras = [
            ra_router.ProviderSpec(
                name=f"x{i}",
                env_key=f"X{i}_KEY",
                endpoint=self._url(path),
                default_model="m",
                fallback_models=(),
                signup_url="https://example.com",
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
            self.assertEqual(
                asyncio.run(ra_router.run_parallel_tasks_async([], env={})), []
            )
            summaries = asyncio.run(
                ra_router.run_parallel_tasks_async(
                    [
                        {"id": "t1", "prompt": "a"},
                        {"id": "t2", "prompt": ""},
                        {"id": "t3", "prompt": "b"},
                        {"id": "t4", "prompt": "c"},
                        {"id": "t5", "prompt": "d"},
                    ],
                    max_workers=10,
                    env={"P2_KEY": "k2"},
                    health_path=hp,
                )
            )
            self.assertEqual(len(summaries), 5)
            self.assertTrue(summaries[0]["ok"])
            self.assertFalse(summaries[1]["ok"])

            # Error path inside parallel worker
            err_sum = asyncio.run(
                ra_router.run_parallel_tasks_async(
                    [{"id": "te", "prompt": "hi"}],
                    env={"P1_KEY": "k1"},
                    health_path=hp,
                )
            )
            self.assertFalse(err_sum[0]["ok"])

            probe_ok = asyncio.run(ra_router.probe_provider_async("p2", env={"P2_KEY": "k2"}))
            self.assertTrue(probe_ok["ok"])
            probe_fail = asyncio.run(ra_router.probe_provider_async("p1", env={"P1_KEY": "k1"}))
            self.assertFalse(probe_fail["ok"])
            with self.assertRaises(ra_common.RaConfigError):
                asyncio.run(ra_router.probe_provider_async("missing", env={}))
            with self.assertRaises(ra_common.RaProviderError):
                asyncio.run(ra_router.route_prompt_async("hi", env={}, health_path=hp))

    def test_cli_modes_and_file_prompt(self) -> None:
        self.assertEqual(ra_router.main(["--list-providers"]), 0)
        self.assertEqual(ra_router.main(["--list-providers", "--json"]), 0)
        self.assertEqual(ra_router.main([]), 1)
        self.assertEqual(ra_router.main(["--probe", "nonexistent"]), 1)

        with tempfile.TemporaryDirectory() as tmp:
            hp = Path(tmp) / "h.json"
            tasks_file = Path(tmp) / "tasks.json"
            prompt_file = Path(tmp) / "p.txt"
            prompt_file.write_text("line1\nline2\nline3\n", encoding="utf-8")
            tasks_file.write_text(json.dumps([{"id": "x", "prompt": "hi"}]), encoding="utf-8")

            async def _fake_route(*args: object, **kwargs: object) -> dict[str, object]:
                return {"provider": "cerebras", "model": "m", "text": "OK", "truncated": True}

            async def _fake_probe(*args: object, **kwargs: object) -> dict[str, object]:
                return {"provider": "cerebras", "ok": True, "model": "m", "latency_ms": 5}

            with patch.object(ra_router, "DEFAULT_HEALTH_PATH", hp):
                self.assertEqual(ra_router.main(["--reset-health"]), 0)

            with patch.object(ra_router, "probe_provider_async", side_effect=_fake_probe):
                self.assertEqual(ra_router.main(["--probe", "cerebras"]), 0)

            with patch.object(ra_router, "route_prompt_async", side_effect=_fake_route):
                self.assertEqual(ra_router.main(["--prompt", "hi"]), 0)
                self.assertEqual(ra_router.main(["--prompt", "hi", "--json"]), 0)
                self.assertEqual(
                    ra_router.main(["--file", str(prompt_file), "--chunk-lines", "2", "--json"]),
                    0,
                )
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

    def test_thinking_resolution_and_provider_mapping(self) -> None:
        self.assertEqual(ra_router._resolve_thinking_mode("auto", is_parallel=True), "off")
        self.assertEqual(
            ra_router._resolve_thinking_mode("auto", max_tokens=512),
            "off",
        )
        self.assertEqual(
            ra_router._resolve_thinking_mode("auto", max_tokens=1024),
            "default",
        )
        self.assertEqual(ra_router._resolve_thinking_mode("high", is_parallel=True), "high")
        with self.assertRaises(ra_common.RaConfigError):
            ra_router._resolve_thinking_mode("invalid")

        # NVIDIA mappings
        self.assertEqual(
            ra_router._build_reasoning_params("nvidia", "m", "off"),
            {"chat_template_kwargs": {"enable_thinking": False}},
        )
        self.assertEqual(
            ra_router._build_reasoning_params("nvidia", "m", "low"),
            {"chat_template_kwargs": {"enable_thinking": True, "low_effort": True}},
        )
        self.assertEqual(
            ra_router._build_reasoning_params("nvidia", "m", "medium"),
            {"chat_template_kwargs": {"enable_thinking": True}},
        )
        self.assertEqual(
            ra_router._build_reasoning_params("nvidia", "m", "high"),
            {"chat_template_kwargs": {"enable_thinking": True}},
        )
        self.assertEqual(ra_router._build_reasoning_params("nvidia", "m", "default"), {})
        self.assertEqual(ra_router._build_reasoning_params("nvidia", "m", "bogus"), {})

        # OpenRouter mappings
        self.assertEqual(
            ra_router._build_reasoning_params("openrouter", "openrouter/free", "off"),
            {"reasoning": {"effort": "none"}},
        )
        self.assertEqual(
            ra_router._build_reasoning_params("openrouter", "openrouter/free", "high"),
            {"reasoning": {"effort": "high"}},
        )
        self.assertEqual(
            ra_router._build_reasoning_params("openrouter", "openrouter/free", "bogus"),
            {},
        )

        # Groq, Cerebras, Google, Ollama mappings + Gemini 3/4 & GPT-OSS clamp
        self.assertEqual(
            ra_router._build_reasoning_params("groq", "qwen/qwen3.8-27b", "off"),
            {"reasoning_effort": "none"},
        )
        self.assertEqual(
            ra_router._build_reasoning_params("groq", "openai/gpt-oss-120b", "off"),
            {"reasoning_effort": "low"},
        )
        self.assertEqual(
            ra_router._build_reasoning_params("cerebras", "gpt-oss-120b", "off"),
            {"reasoning_effort": "low"},
        )
        self.assertEqual(
            ra_router._build_reasoning_params("google", "gemini-3.8-flash", "off"),
            {"reasoning_effort": "low"},
        )
        self.assertEqual(
            ra_router._build_reasoning_params("ollama", "gpt-oss:20b", "off"),
            {"reasoning_effort": "low"},
        )
        self.assertEqual(
            ra_router._build_reasoning_params("google", "gemini-3.8-flash", "medium"),
            {"reasoning_effort": "medium"},
        )

        # Other providers omit completely
        self.assertEqual(ra_router._build_reasoning_params("mistral", "m", "high"), {})
        self.assertEqual(ra_router._build_reasoning_params("cloudflare", "m", "off"), {})

    def test_http_400_strips_reasoning_and_retries_once(self) -> None:
        calls: list[dict[str, Any]] = []

        async def _fake_http(
            url: str,
            *,
            method: str = "GET",
            headers: dict[str, str] | None = None,
            json_body: dict[str, Any] | None = None,
            timeout: float = 30.0,
        ) -> ra_common.HttpResponse:
            body_copy = dict(json_body or {})
            calls.append(body_copy)
            if "chat_template_kwargs" in body_copy:
                return ra_common.HttpResponse(
                    status=400,
                    body='{"error":"unsupported"}',
                    headers={},
                )
            return ra_common.HttpResponse(
                status=200,
                body=json.dumps(
                    {
                        "model": "m",
                        "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}],
                    }
                ),
                headers={},
            )

        spec = ra_router.PROVIDERS["nvidia"]
        with patch.object(ra_router, "http_request_async", side_effect=_fake_http):
            res = asyncio.run(
                ra_router.call_provider_async(
                    spec,
                    prompt="Reply OK",
                    env={"NVIDIA_API_KEY": "k"},
                    thinking="off",
                )
            )
        self.assertEqual(res["text"], "OK")
        self.assertEqual(len(calls), 2)
        self.assertIn("chat_template_kwargs", calls[0])
        self.assertNotIn("chat_template_kwargs", calls[1])

    def test_parallel_tasks_reasoning_max_tokens_floor(self) -> None:
        captured: list[dict[str, Any]] = []

        async def _fake_route(prompt: str, **kwargs: Any) -> dict[str, Any]:
            captured.append(kwargs)
            return {"provider": "nvidia", "model": "m", "text": "OK"}

        with patch.object(ra_router, "route_prompt_async", side_effect=_fake_route):
            summaries = asyncio.run(
                ra_router.run_parallel_tasks_async(
                    [
                        {"id": "fast", "prompt": "hi", "max_tokens": 64},
                        {"id": "deep", "prompt": "plan", "thinking": "high", "max_tokens": 64},
                    ],
                    env={"NVIDIA_API_KEY": "k"},
                )
            )
        self.assertEqual(len(summaries), 2)
        self.assertEqual(captured[0]["thinking"], "off")
        self.assertEqual(captured[0]["max_tokens"], 64)
        self.assertEqual(captured[1]["thinking"], "high")
        self.assertEqual(captured[1]["max_tokens"], 256)

    def test_router_cache_eviction_and_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "cache.json"
            metrics_path = Path(tmp) / "metrics.json"
            health_path = Path(tmp) / "health.json"

            # Corrupt cache/metrics handled gracefully
            cache_path.write_text("{bad", encoding="utf-8")
            metrics_path.write_text("[]", encoding="utf-8")
            self.assertEqual(asyncio.run(ra_router.load_cache_async(cache_path)), {})
            self.assertEqual(
                asyncio.run(ra_router.load_metrics_async(metrics_path))["cache_hits"], 0
            )
            metrics_path.write_text("{bad", encoding="utf-8")
            self.assertEqual(
                asyncio.run(ra_router.load_metrics_async(metrics_path))["cache_misses"], 0
            )

            # Secret refusal in cache
            fake_secret = "nvapi-" + "Z" * 20
            self.assertFalse(
                asyncio.run(
                    ra_router.save_cache_entry_async(
                        "sec",
                        {"provider": "nvidia", "model": "m", "text": fake_secret},
                        cache_path=cache_path,
                    )
                )
            )
            self.assertFalse(
                asyncio.run(
                    ra_router.save_cache_entry_async(
                        "empty",
                        {"provider": "nvidia", "model": "m", "text": ""},
                        cache_path=cache_path,
                    )
                )
            )

            # Cache miss then hit + failover metric + --no-cache bypass
            calls = {"n": 0}

            async def _fake_try(spec: Any, **kwargs: Any) -> Any:
                calls["n"] += 1
                return (
                    {"provider": spec.name, "model": "m", "text": "CACHED_OK", "truncated": False},
                    [],
                    "",
                    0.0,
                )

            with patch.object(ra_router, "_try_provider_models_async", side_effect=_fake_try):
                r1 = asyncio.run(
                    ra_router.route_prompt_async(
                        "hello cache",
                        env={"NVIDIA_API_KEY": "k"},
                        health_path=health_path,
                        cache_path=cache_path,
                        metrics_path=metrics_path,
                    )
                )
                r2 = asyncio.run(
                    ra_router.route_prompt_async(
                        "hello cache",
                        env={"NVIDIA_API_KEY": "k"},
                        health_path=health_path,
                        cache_path=cache_path,
                        metrics_path=metrics_path,
                    )
                )
                r3 = asyncio.run(
                    ra_router.route_prompt_async(
                        "hello cache",
                        env={"NVIDIA_API_KEY": "k"},
                        health_path=health_path,
                        cache_path=cache_path,
                        metrics_path=metrics_path,
                        use_cache=False,
                    )
                )
            self.assertFalse(r1["cached"])
            self.assertTrue(r2["cached"])
            self.assertFalse(r3["cached"])
            self.assertEqual(calls["n"], 2)

            metrics = asyncio.run(ra_router.load_metrics_async(metrics_path))
            self.assertEqual(metrics["cache_hits"], 1)
            self.assertEqual(metrics["cache_misses"], 2)
            self.assertGreater(metrics["est_tokens_saved"], 0)

            # Eviction past MAX_CACHE_ENTRIES
            with patch.object(ra_router, "MAX_CACHE_ENTRIES", 2):
                for i in range(4):
                    asyncio.run(
                        ra_router.save_cache_entry_async(
                            f"k{i}",
                            {"provider": "nvidia", "model": "m", "text": f"v{i}"},
                            cache_path=cache_path,
                        )
                    )
            final_cache = asyncio.run(ra_router.load_cache_async(cache_path))
            self.assertEqual(len(final_cache), 2)

            # Record failover metric branch
            m2 = asyncio.run(
                ra_router.record_metrics_async(failover=True, metrics_path=metrics_path)
            )
            self.assertEqual(m2["failovers"], 1)

    def test_router_cli_stats_and_handoff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            handoff_path = Path(tmp) / "handoff.json"
            cache_path = Path(tmp) / "cache.json"
            metrics_path = Path(tmp) / "metrics.json"
            with (
                patch.object(ra_router, "HANDOFF_DEFAULT", handoff_path),
                patch.object(ra_router, "DEFAULT_CACHE_PATH", cache_path),
                patch.object(ra_router, "DEFAULT_METRICS_PATH", metrics_path),
                patch.object(
                    ra_router,
                    "route_prompt_async",
                    return_value={
                        "provider": "nvidia",
                        "model": "m",
                        "text": "DONE",
                        "cached": False,
                        "truncated": False,
                    },
                ),
            ):
                self.assertEqual(ra_router.main(["--stats"]), 0)
                self.assertEqual(
                    ra_router.main(["--prompt", "hi", "--handoff", "--no-cache"]),
                    0,
                )
            saved = json.loads(handoff_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["last_router_result"]["summary"], "DONE")

            tasks_file = Path(tmp) / "tasks.json"
            tasks_file.write_text(
                json.dumps([{"id": "t1", "prompt": "check"}]),
                encoding="utf-8",
            )
            with (
                patch.object(ra_router, "HANDOFF_DEFAULT", handoff_path),
                patch.object(
                    ra_router,
                    "run_parallel_tasks_async",
                    return_value=[{"id": "t1", "ok": True, "summary": "PAR_OK"}],
                ),
            ):
                self.assertEqual(
                    ra_router.main(["--parallel-tasks", str(tasks_file), "--handoff"]),
                    0,
                )
            saved2 = json.loads(handoff_path.read_text(encoding="utf-8"))
            self.assertEqual(saved2["last_parallel_result"]["ok"], 1)
            self.assertIn("PAR_OK", saved2["last_parallel_result"]["summary"])


if __name__ == "__main__":
    unittest.main()
