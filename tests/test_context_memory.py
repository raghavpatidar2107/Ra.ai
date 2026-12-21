from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import ra_context  # noqa: E402
import ra_memory  # noqa: E402


class TestContextAndMemory(unittest.TestCase):
    def test_context_outline_slice_log_json(self) -> None:
        py_src = "class Foo:\n    async def bar(self):\n        pass\ndef top():\n    return 1\n"
        out = ra_context.outline_text(Path("demo.py"), py_src)
        self.assertIn("class Foo", out)
        self.assertIn("async def bar()", out)
        self.assertIn("def top()", out)

        bad_py = "def broken(:\n# heading fallback\n"
        self.assertIn("heading fallback", ra_context.outline_text(Path("bad.py"), bad_py))

        md_src = "# Title\nfunction hello() {}\n"
        self.assertIn("# Title", ra_context.outline_text(Path("a.md"), md_src))
        self.assertIn(
            "no top-level symbols",
            ra_context.outline_text(Path("plain.txt"), "just text"),
        )

        self.assertEqual(ra_context.slice_text("a\nb\nc", 2, 3), "2: b\n3: c")
        self.assertEqual(ra_context.slice_text("", 1, 2), "")
        self.assertEqual(ra_context.slice_text("a\nb", 5, 6), "")

        logs = "2026-12-21T10:00:00Z err 0xabc\n2026-12-21T10:00:05Z err 0xdef\n\ninfo ok"
        dedup = ra_context.compress_log_text(logs, max_entries=10)
        self.assertIn("2x |", dedup)

        raw_j = '{"a": [1, 2], "b": [], "c": {"d": {"e": 3}}}'
        j = json.loads(ra_context.compress_json_text(raw_j))
        self.assertEqual(j["a"]["len"], 2)
        self.assertEqual(j["b"], [])
        self.assertEqual(ra_context.compress_json_text(""), "{}")
        jl = json.loads(ra_context.compress_json_text('{"x": 1}\n\nbad\n{"x": 2}'))
        self.assertEqual(jl["_type"], "jsonl")
        self.assertEqual(jl["rows"], 2)
        bad_j = json.loads(ra_context.compress_json_text("not json at all"))
        self.assertIn("error", bad_j)

    def test_context_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "s.py"
            p.write_text("def x():\n    return 1\n", encoding="utf-8")
            self.assertEqual(ra_context.main(["outline", str(p)]), 0)
            self.assertEqual(ra_context.main(["slice", str(p), "1", "2"]), 0)
            self.assertEqual(ra_context.main(["compress-log", str(p)]), 0)
            self.assertEqual(ra_context.main(["compress-json", str(p)]), 0)
            self.assertEqual(ra_context.main(["outline", str(Path(tmp) / "missing.py")]), 1)

    def test_memory_crud_and_connection_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "memory.db"
            asyncio.run(
                ra_memory.add_memory_async("arch", "Use stdlib only", tags="core", db_path=db)
            )
            asyncio.run(
                ra_memory.add_memory_async(
                    "arch", "Use Python 3.12 stdlib", tags="core", db_path=db
                )
            )

            hits = asyncio.run(ra_memory.search_memory_async("stdlib", db_path=db))
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["value"], "Use Python 3.12 stdlib")

            all_rows = asyncio.run(ra_memory.search_memory_async("", db_path=db))
            self.assertEqual(len(all_rows), 1)

            self.assertTrue(asyncio.run(ra_memory.delete_memory_async("arch", db_path=db)))
            self.assertFalse(asyncio.run(ra_memory.delete_memory_async("arch", db_path=db)))

            # Verify no lingering write lock / DB is cleanly readable
            conn = sqlite3.connect(str(db))
            try:
                count = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
                self.assertEqual(count, 0)
            finally:
                conn.close()

            self.assertEqual(ra_memory.main(["--db", str(db), "add", "k", "v"]), 0)
            self.assertEqual(ra_memory.main(["--db", str(db), "search", "v"]), 0)
            self.assertEqual(ra_memory.main(["--db", str(db), "delete", "k"]), 0)
            self.assertEqual(ra_memory.main(["--db", str(db), "delete", "k"]), 1)


if __name__ == "__main__":
    unittest.main()
