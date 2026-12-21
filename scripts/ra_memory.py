#!/usr/bin/env python3
"""Ra.ai v2.0 async SQLite FTS5/BM25 project memory with guaranteed close."""

from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from ra_common import REPO_ROOT, run_sqlite_async

DEFAULT_DB = REPO_ROOT / ".ra" / "memory.db"


def _init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key TEXT UNIQUE NOT NULL,
            value TEXT NOT NULL,
            tags TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
            key, value, tags, content='memories', content_rowid='id'
        )
        """
    )
    conn.commit()


async def add_memory_async(
    key: str,
    value: str,
    *,
    tags: str = "",
    db_path: Path = DEFAULT_DB,
) -> dict[str, str]:
    """Insert or update a memory entry and keep FTS5 index synchronized."""
    ts = datetime.now(UTC).isoformat()

    def _op(conn: sqlite3.Connection) -> dict[str, str]:
        _init_schema(conn)
        existing = conn.execute(
            "SELECT id, key, value, tags FROM memories WHERE key = ?",
            (key,),
        ).fetchone()
        if existing is not None:
            conn.execute(
                "INSERT INTO memories_fts(memories_fts, rowid, key, value, tags) "
                "VALUES('delete', ?, ?, ?, ?)",
                (existing["id"], existing["key"], existing["value"], existing["tags"]),
            )
            conn.execute(
                "UPDATE memories SET value = ?, tags = ?, updated_at = ? WHERE id = ?",
                (value, tags, ts, existing["id"]),
            )
            rowid = int(existing["id"])
        else:
            cur = conn.execute(
                "INSERT INTO memories(key, value, tags, updated_at) VALUES(?, ?, ?, ?)",
                (key, value, tags, ts),
            )
            rowid = int(cur.lastrowid or 0)
        conn.execute(
            "INSERT INTO memories_fts(rowid, key, value, tags) VALUES(?, ?, ?, ?)",
            (rowid, key, value, tags),
        )
        conn.commit()
        return {"key": key, "value": value, "tags": tags, "updated_at": ts}

    return await run_sqlite_async(db_path, _op)


async def search_memory_async(
    query: str,
    *,
    limit: int = 10,
    db_path: Path = DEFAULT_DB,
) -> list[dict[str, Any]]:
    """Search memories using SQLite FTS5 BM25 ranking."""

    def _op(conn: sqlite3.Connection) -> list[dict[str, Any]]:
        _init_schema(conn)
        clean_q = query.strip()
        if not clean_q:
            rows = conn.execute(
                "SELECT key, value, tags, updated_at FROM memories "
                "ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]
        rows = conn.execute(
            """
            SELECT m.key, m.value, m.tags, m.updated_at, bm25(memories_fts) AS score
            FROM memories_fts
            JOIN memories m ON m.id = memories_fts.rowid
            WHERE memories_fts MATCH ?
            ORDER BY score
            LIMIT ?
            """,
            (clean_q, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    return await run_sqlite_async(db_path, _op)


async def delete_memory_async(key: str, *, db_path: Path = DEFAULT_DB) -> bool:
    """Delete a memory entry by key and remove it from FTS5."""

    def _op(conn: sqlite3.Connection) -> bool:
        _init_schema(conn)
        existing = conn.execute(
            "SELECT id, key, value, tags FROM memories WHERE key = ?",
            (key,),
        ).fetchone()
        if existing is None:
            return False
        conn.execute(
            "INSERT INTO memories_fts(memories_fts, rowid, key, value, tags) "
            "VALUES('delete', ?, ?, ?, ?)",
            (existing["id"], existing["key"], existing["value"], existing["tags"]),
        )
        conn.execute("DELETE FROM memories WHERE id = ?", (existing["id"],))
        conn.commit()
        return True

    return await run_sqlite_async(db_path, _op)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ra.ai SQLite FTS5 project memory")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="Path to SQLite DB")
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", help="Add or update a memory entry")
    p_add.add_argument("key")
    p_add.add_argument("value")
    p_add.add_argument("--tags", default="")

    p_search = sub.add_parser("search", help="Search memory entries via FTS5")
    p_search.add_argument("query", nargs="?", default="")
    p_search.add_argument("--limit", type=int, default=10)

    p_del = sub.add_parser("delete", help="Delete a memory entry by key")
    p_del.add_argument("key")
    return parser


async def _async_main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    db_path = Path(args.db)
    if args.command == "add":
        res = await add_memory_async(args.key, args.value, tags=args.tags, db_path=db_path)
        print(json.dumps(res, indent=2))
    elif args.command == "search":
        rows = await search_memory_async(args.query, limit=args.limit, db_path=db_path)
        print(json.dumps(rows, indent=2))
    elif args.command == "delete":
        deleted = await delete_memory_async(args.key, db_path=db_path)
        print(json.dumps({"key": args.key, "deleted": deleted}))
        return 0 if deleted else 1
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    return asyncio.run(_async_main(argv))


if __name__ == "__main__":
    raise SystemExit(main())
