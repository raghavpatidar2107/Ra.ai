#!/usr/bin/env python3
"""Ra.ai Local SQLite FTS5/BM25 Project Memory (stdlib-only).

Commands:
  add --topic <t> --text <txt> [--source <s>]
  search <query> [--limit 5]
  export-md [--out .ra/decisions.md]
  clear
"""

from __future__ import annotations

import argparse
import datetime
import json
import sqlite3
import sys
from pathlib import Path

DEFAULT_DB = Path(".ra/memory.db")


def connect_db(db_path: Path = DEFAULT_DB) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            topic TEXT NOT NULL,
            text TEXT NOT NULL,
            source TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
            topic, text, source, content='memories', content_rowid='id'
        )
        """
    )
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
            INSERT INTO memories_fts(rowid, topic, text, source)
            VALUES (new.id, new.topic, new.text, new.source);
        END;
        """
    )
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
            INSERT INTO memories_fts(memories_fts, rowid, topic, text, source)
            VALUES ('delete', old.id, old.topic, old.text, old.source);
        END;
        """
    )
    conn.commit()
    return conn


def add_memory(topic: str, text: str, source: str = "session", db_path: Path = DEFAULT_DB) -> int:
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with connect_db(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO memories (ts, topic, text, source) VALUES (?, ?, ?, ?)",
            (ts, topic.strip(), text.strip(), source.strip()),
        )
        return int(cur.lastrowid)


def search_memory(query: str, limit: int = 5, db_path: Path = DEFAULT_DB) -> list[dict[str, object]]:
    with connect_db(db_path) as conn:
        rows = conn.execute(
            """
            SELECT m.id, m.ts, m.topic, m.text, m.source, bm25(memories_fts) AS score
            FROM memories_fts
            JOIN memories m ON m.id = memories_fts.rowid
            WHERE memories_fts MATCH ?
            ORDER BY score
            LIMIT ?
            """,
            (query, limit),
        ).fetchall()
    return [
        {"id": r[0], "ts": r[1], "topic": r[2], "text": r[3], "source": r[4], "bm25": round(float(r[5]), 4)}
        for r in rows
    ]


def export_markdown(out_path: Path, db_path: Path = DEFAULT_DB) -> Path:
    with connect_db(db_path) as conn:
        rows = conn.execute("SELECT id, ts, topic, text, source FROM memories ORDER BY id ASC").fetchall()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Ra.ai Project Decisions & Memory", ""]
    if not rows:
        lines.append("_No memory entries recorded yet._")
    else:
        for r in rows:
            lines.append(f"- **[{r[0]}] {r[2]}** (`{r[1]}`, source: `{r[4]}`): {r[3]}")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


def clear_memory(db_path: Path = DEFAULT_DB) -> None:
    with connect_db(db_path) as conn:
        conn.execute("DELETE FROM memories")
        conn.commit()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ra.ai local SQLite FTS5/BM25 project memory.")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="Path to SQLite memory DB.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_add = sub.add_parser("add", help="Add a memory entry.")
    p_add.add_argument("--topic", required=True)
    p_add.add_argument("--text", required=True)
    p_add.add_argument("--source", default="session")

    p_srch = sub.add_parser("search", help="BM25 full-text search over memories.")
    p_srch.add_argument("query")
    p_srch.add_argument("--limit", type=int, default=5)

    p_exp = sub.add_parser("export-md", help="Export memory entries to Markdown.")
    p_exp.add_argument("--out", default=".ra/decisions.md")

    sub.add_parser("clear", help="Clear all memory entries.")

    args = parser.parse_args(argv)
    db_path = Path(args.db)

    if args.cmd == "add":
        row_id = add_memory(args.topic, args.text, args.source, db_path)
        print(json.dumps({"id": row_id, "status": "added"}))
    elif args.cmd == "search":
        try:
            hits = search_memory(args.query, args.limit, db_path)
        except sqlite3.OperationalError as exc:
            print(f"Error: invalid FTS5 query ({exc})", file=sys.stderr)
            return 1
        print(json.dumps(hits, indent=2))
    elif args.cmd == "export-md":
        out = export_markdown(Path(args.out), db_path)
        print(f"Exported to {out}")
    elif args.cmd == "clear":
        clear_memory(db_path)
        print("Memory cleared.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
