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

    def test_context_stats_and_diff_summary(self) -> None:
        src = "def alpha():\n    return 1\n\ndef beta():\n    return 2\n"
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "mod.py"
            p.write_text(src, encoding="utf-8")
            stats = ra_context.compute_file_stats(p, src)
            self.assertEqual(stats["lines"], 5)
            self.assertGreaterEqual(int(stats["est_tokens"]), 1)
            self.assertEqual(ra_context.main(["stats", str(p)]), 0)
            self.assertEqual(ra_context.main(["stats", str(Path(tmp) / "nope.py")]), 1)

            diff_text = (
                "diff --git a/a.py b/a.py\n"
                "--- a/a.py\n"
                "+++ b/a.py\n"
                "@@ -1 +1,2 @@\n"
                "-old\n"
                "+new\n"
                "+extra\n"
            )
            summary = ra_context.summarize_diff_text(diff_text)
            self.assertIn("a.py", summary)
            self.assertIn("+2", summary)
            self.assertIn("-1", summary)
            self.assertIn("Empty diff", ra_context.summarize_diff_text(""))
            diff_file = Path(tmp) / "changes.diff"
            diff_file.write_text(diff_text, encoding="utf-8")
            self.assertEqual(ra_context.main(["diff-summary", str(diff_file)]), 0)
            self.assertEqual(ra_context.main(["diff-summary", str(Path(tmp) / "nope.diff")]), 1)
            self.assertEqual(ra_context.main(["pack", str(p)]), 0)
            import io
            from unittest.mock import patch

            with patch.object(sys, "stdin", io.StringIO(diff_text)):
                self.assertEqual(ra_context.main(["diff-summary", "-"]), 0)

    def test_memory_compact_and_sync_handoff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "mem.db"
            handoff = Path(tmp) / "handoff.json"
            self.assertEqual(
                asyncio.run(ra_memory.sync_from_handoff_async(handoff_path=handoff, db_path=db)),
                0,
            )
            handoff.write_text(
                json.dumps(
                    {
                        "bound_repo": "owner/repo",
                        "decisions": ["Use stdlib only", "", "Cache router responses"],
                    }
                ),
                encoding="utf-8",
            )
            synced = asyncio.run(
                ra_memory.sync_from_handoff_async(handoff_path=handoff, db_path=db)
            )
            self.assertEqual(synced, 3)
            self.assertEqual(
                ra_memory.main(["--db", str(db), "sync-handoff", "--handoff", str(handoff)]),
                0,
            )
            self.assertEqual(
                ra_memory.main(["--db", str(db), "compact", "--keep", "1"]),
                0,
            )
            remaining = asyncio.run(ra_memory.search_memory_async("", limit=10, db_path=db))
            self.assertEqual(len(remaining), 1)
            self.assertEqual(
                asyncio.run(ra_memory.compact_memory_async(keep=5, db_path=db)),
                0,
            )


if __name__ == "__main__":
    unittest.main()
