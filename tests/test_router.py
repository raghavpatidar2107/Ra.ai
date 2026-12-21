"""Unit tests for scripts/ra_router.py (failover, reasoning_content, empty output, chunking)."""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import ra_router  # noqa: E402


class TestRaRouter(unittest.TestCase):
    def test_extract_content_preferred(self) -> None:
        body = {
            "choices": [{
                "finish_reason": "stop",
                "message": {"content": "hello", "reasoning_content": "thinking"},
            }]
        }
        text, truncated, field = ra_router.extract_text_from_response(body)
        self.assertEqual(text, "hello")
        self.assertFalse(truncated)
        self.assertEqual(field, "content")

    def test_extract_reasoning_content_fallback(self) -> None:
        body = {
            "choices": [{
                "finish_reason": "length",
                "message": {"content": "", "reasoning_content": "partial reasoning"},
            }]
        }
        text, truncated, field = ra_router.extract_text_from_response(body)
        self.assertEqual(text, "partial reasoning")
        self.assertTrue(truncated)
        self.assertEqual(field, "reasoning_content")

    def test_chunk_text(self) -> None:
        raw = "".join(f"line {i}\n" for i in range(10))
        chunks = ra_router.chunk_text(raw, max_lines=4)
        self.assertEqual(len(chunks), 3)
        self.assertEqual("".join(chunks), raw)

    def test_failover_on_degraded_and_empty(self) -> None:
        env = {"NVIDIA_API_KEY": "dummy1", "GROQ_API_KEY": "dummy2"}
        calls = []

        def fake_post(url: str, headers: dict, payload: dict, timeout: int) -> tuple[int, str]:
            calls.append(url)
            if "nvidia" in url:
                return 400, '{"detail":"DEGRADED function cannot be invoked"}'
            return 200, json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": "FAILOVER_OK"}}]})

        with mock.patch.dict(os.environ, env, clear=True):
            res = ra_router.call_with_failover(
                [{"role": "user", "content": "hi"}],
                http_post=fake_post,
            )
        self.assertEqual(res["provider"], "groq")
        self.assertEqual(res["text"], "FAILOVER_OK")
        self.assertEqual(len(calls), 2)

    def test_all_empty_raises_runtime_error(self) -> None:
        env = {"NVIDIA_API_KEY": "dummy1"}

        def empty_post(url: str, headers: dict, payload: dict, timeout: int) -> tuple[int, str]:
            return 200, json.dumps({"choices": [{"finish_reason": "length", "message": {"content": ""}}]})

        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(RuntimeError):
                ra_router.call_with_failover([{"role": "user", "content": "hi"}], http_post=empty_post)

    def test_openrouter_forces_free_suffix(self) -> None:
        spec = ra_router.ProviderSpec("openrouter", "https://openrouter.ai", "foo/bar", "OPENROUTER_API_KEY")
        self.assertEqual(ra_router.enforce_free_openrouter(spec, "foo/bar"), "foo/bar:free")
        self.assertEqual(ra_router.enforce_free_openrouter(spec, "foo/bar:free"), "foo/bar:free")


if __name__ == "__main__":
    unittest.main()
