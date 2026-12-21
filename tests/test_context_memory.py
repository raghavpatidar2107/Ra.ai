"""Unit tests for scripts/ra_context.py and scripts/ra_memory.py."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import ra_context  # noqa: E402
import ra_memory  # noqa: E402


class TestContextAndMemory(unittest.TestCase):
    def test_outline_python(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sample.py"
            p.write_text("class Alpha:\n    def run(self):\n        pass\n\ndef helper():\n    return 1\n", encoding="utf-8")
            out = ra_context.cmd_outline(p)
            self.assertIn("class Alpha", out)
            self.assertIn("def run", out)
            self.assertIn("def helper", out)

    def test_slice_and_compress_log(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "app.log"
            lines = ["INFO ok"] * 20 + ["ERROR boom happened"] * 3 + ["INFO done"]
            p.write_text("\n".join(lines), encoding="utf-8")
            sliced = ra_context.cmd_slice(p, 21, 22)
            self.assertIn("ERROR boom happened", sliced)
            compressed = ra_context.cmd_compress_log(p, max_lines=20)
            self.assertIn("[x3] ERROR boom happened", compressed)

    def test_compress_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "data.jsonl"
            p.write_text('{"id": 1, "name": "a"}\n{"id": 2, "name": "b"}\n', encoding="utf-8")
            parsed = json.loads(ra_context.cmd_compress_json(p, sample=1))
            self.assertEqual(parsed["row_count"], 2)
            self.assertEqual(len(parsed["sample"]), 1)

    def test_memory_fts5_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "memory.db"
            md = Path(td) / "decisions.md"
            ra_memory.add_memory("router", "Use chunked prompts for reasoning models", "test", db)
            ra_memory.add_memory("storage", "Use isolated uv virtualenvs", "test", db)
            hits = ra_memory.search_memory("reasoning", limit=5, db_path=db)
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["topic"], "router")
            out = ra_memory.export_markdown(md, db_path=db)
            self.assertIn("Use chunked prompts", out.read_text(encoding="utf-8"))
            ra_memory.clear_memory(db_path=db)
            self.assertEqual(ra_memory.search_memory("reasoning", db_path=db), [])


if __name__ == "__main__":
    unittest.main()
