#!/usr/bin/env python3
"""Ra.ai Deterministic Zero-Token Context Compressor (stdlib-only).

Commands:
  outline <path>                          Extract AST/heading/symbol outline with line numbers
  slice <path> --start N --end M          Emit exact numbered line range
  compress-log <path> [--max-lines 80]    Deduplicate repeated log lines, keep errors/tail
  compress-json <path> [--sample 3]       Emit compact schema + sample items
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any


def cmd_outline(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")
    suffix = path.suffix.lower()
    out: list[str] = [f"# Outline: {path}"]

    if suffix == ".py":
        try:
            tree = ast.parse(text, filename=str(path))
        except SyntaxError as exc:
            return f"# Outline: {path}\n[SyntaxError line {exc.lineno}: {exc.msg}]"
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out.append(f"L{node.lineno}: def {node.name}(...)")
            elif isinstance(node, ast.ClassDef):
                out.append(f"L{node.lineno}: class {node.name}")
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        out.append(f"  L{item.lineno}: def {item.name}(...)")
    elif suffix in (".md", ".markdown"):
        for idx, line in enumerate(text.splitlines(), start=1):
            if re.match(r"^#{1,6}\s+", line):
                out.append(f"L{idx}: {line.strip()}")
    else:
        pattern = re.compile(
            r"^\s*(export\s+)?(async\s+)?(function|class|interface|type|const\s+\w+\s*=\s*\(|def\s+|fn\s+)\s*([A-Za-z0-9_]+)"
        )
        for idx, line in enumerate(text.splitlines(), start=1):
            if pattern.match(line):
                out.append(f"L{idx}: {line.strip()[:120]}")

    if len(out) == 1:
        total = len(text.splitlines())
        out.append(f"(no structural symbols matched; total lines={total})")
    return "\n".join(out)


def cmd_slice(path: Path, start: int, end: int) -> str:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    start_idx = max(1, start)
    end_idx = min(len(lines), end if end > 0 else len(lines))
    out = [f"{i:5d}: {lines[i - 1]}" for i in range(start_idx, end_idx + 1)]
    return "\n".join(out)


def cmd_compress_log(path: Path, max_lines: int = 80) -> str:
    raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not raw_lines:
        return "(empty log)"

    err_pat = re.compile(r"(error|exception|traceback|fatal|fail|critical|warn)", re.I)
    counts = Counter(raw_lines)
    seen: set[str] = set()
    kept_errors: list[str] = []
    for line in raw_lines:
        if err_pat.search(line) and line not in seen:
            seen.add(line)
            c = counts[line]
            kept_errors.append(f"[x{c}] {line}" if c > 1 else line)

    tail_count = max(10, max_lines // 2)
    tail = raw_lines[-tail_count:]
    out = [
        f"# Log Summary: {path} (total_lines={len(raw_lines)}, unique={len(counts)})",
        "## Error / Warning Highlights (deduplicated)",
    ]
    out.extend(kept_errors[: max(10, max_lines - tail_count)])
    out.append(f"## Tail (last {len(tail)} lines)")
    out.extend(tail)
    return "\n".join(out[: max_lines + 4])


def describe_schema(obj: Any, depth: int = 0) -> Any:
    if depth >= 3:
        return type(obj).__name__
    if isinstance(obj, dict):
        return {str(k): describe_schema(v, depth + 1) for k, v in list(obj.items())[:25]}
    if isinstance(obj, list):
        if not obj:
            return []
        return [describe_schema(obj[0], depth + 1), f"...len={len(obj)}"]
    return type(obj).__name__


def cmd_compress_json(path: Path, sample: int = 2) -> str:
    raw = path.read_text(encoding="utf-8", errors="replace").strip()
    if not raw:
        return "{}"
    if path.suffix.lower() == ".jsonl":
        items = [json.loads(ln) for ln in raw.splitlines() if ln.strip()]
        summary = {
            "format": "jsonl",
            "row_count": len(items),
            "schema": describe_schema(items[0]) if items else None,
            "sample": items[:sample],
        }
    else:
        data = json.loads(raw)
        if isinstance(data, list):
            summary = {
                "format": "json_array",
                "row_count": len(data),
                "schema": describe_schema(data[0]) if data else None,
                "sample": data[:sample],
            }
        else:
            summary = {
                "format": "json_object",
                "top_keys": list(data.keys())[:40] if isinstance(data, dict) else [],
                "schema": describe_schema(data),
            }
    return json.dumps(summary, indent=2)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ra.ai deterministic context compressor.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_out = sub.add_parser("outline", help="Extract AST/heading outline with line numbers.")
    p_out.add_argument("path")

    p_sl = sub.add_parser("slice", help="Emit numbered line range.")
    p_sl.add_argument("path")
    p_sl.add_argument("--start", type=int, default=1)
    p_sl.add_argument("--end", type=int, default=0)

    p_log = sub.add_parser("compress-log", help="Deduplicate log lines and preserve errors/tail.")
    p_log.add_argument("path")
    p_log.add_argument("--max-lines", type=int, default=80)

    p_json = sub.add_parser("compress-json", help="Emit compact JSON/JSONL schema and sample.")
    p_json.add_argument("path")
    p_json.add_argument("--sample", type=int, default=2)

    args = parser.parse_args(argv)
    path = Path(args.path)
    if not path.is_file():
        print(f"Error: file not found: {path}", file=sys.stderr)
        return 1

    if args.cmd == "outline":
        print(cmd_outline(path))
    elif args.cmd == "slice":
        print(cmd_slice(path, args.start, args.end))
    elif args.cmd == "compress-log":
        print(cmd_compress_log(path, args.max_lines))
    elif args.cmd == "compress-json":
        print(cmd_compress_json(path, args.sample))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
