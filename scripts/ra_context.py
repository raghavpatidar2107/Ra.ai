#!/usr/bin/env python3
"""Ra.ai async deterministic context compressor (outline, slice, log, json)."""

from __future__ import annotations

import argparse
import ast
import asyncio
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from ra_common import estimate_tokens, read_text_async

TIMESTAMP_PAT = re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?\b")
HEX_PAT = re.compile(r"\b0x[0-9a-fA-F]+\b")


def extract_python_outline(source: str) -> list[str]:
    """Extract classes, functions, and async functions with line numbers via AST."""
    tree = ast.parse(source)
    entries: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            entries.append(f"L{node.lineno}: class {node.name}")
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    prefix = "async def" if isinstance(item, ast.AsyncFunctionDef) else "def"
                    entries.append(f"  L{item.lineno}: {prefix} {item.name}()")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
            entries.append(f"L{node.lineno}: {prefix} {node.name}()")
    return entries


def extract_heading_outline(source: str) -> list[str]:
    """Extract markdown headings or top-level code declarations."""
    entries: list[str] = []
    for idx, line in enumerate(source.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("#"):
            entries.append(f"L{idx}: {stripped}")
        elif stripped.startswith(("export function ", "function ", "class ", "struct ")):
            entries.append(f"L{idx}: {stripped[:80]}")
    return entries


def outline_text(path: Path, source: str) -> str:
    """Return compact structural outline for a file."""
    if path.suffix == ".py":
        try:
            entries = extract_python_outline(source)
        except SyntaxError:
            entries = extract_heading_outline(source)
    else:
        entries = extract_heading_outline(source)
    if not entries:
        line_count = len(source.splitlines())
        return f"{path.name}: {line_count} lines (no top-level symbols/headings)"
    return "\n".join(entries)


def slice_text(source: str, start: int, end: int) -> str:
    """Return numbered lines in the inclusive range [start, end]."""
    lines = source.splitlines()
    if not lines:
        return ""
    lo = max(1, start)
    hi = min(len(lines), end if end > 0 else len(lines))
    if lo > hi:
        return ""
    return "\n".join(f"{idx}: {lines[idx - 1]}" for idx in range(lo, hi + 1))


def compress_log_text(source: str, *, max_entries: int = 50) -> str:
    """Deduplicate noisy log lines by normalizing timestamps and hex addresses."""
    counts: Counter[str] = Counter()
    samples: dict[str, str] = {}
    for raw in source.splitlines():
        line = raw.strip()
        if not line:
            continue
        key = TIMESTAMP_PAT.sub("<TS>", line)
        key = HEX_PAT.sub("<HEX>", key)
        counts[key] += 1
        samples.setdefault(key, line)

    ranked = counts.most_common(max_entries)
    out = [f"{cnt}x | {samples[key]}" for key, cnt in ranked]
    total = sum(counts.values())
    header = f"# Deduplicated {total} lines -> {len(counts)} unique (showing top {len(out)})"
    return "\n".join([header, *out])


def _summarize_value(val: Any, depth: int = 0) -> Any:
    if depth >= 3:
        return type(val).__name__
    if isinstance(val, dict):
        return {str(k): _summarize_value(v, depth + 1) for k, v in list(val.items())[:25]}
    if isinstance(val, list):
        if not val:
            return []
        return {"_type": "list", "len": len(val), "sample": _summarize_value(val[0], depth + 1)}
    return type(val).__name__


def compress_json_text(source: str) -> str:
    """Compress JSON or JSONL into a compact structural schema summary."""
    stripped = source.strip()
    if not stripped:
        return "{}"
    try:
        parsed = json.loads(stripped)
        return json.dumps(_summarize_value(parsed), indent=2)
    except json.JSONDecodeError:
        records: list[Any] = []
        for line in stripped.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        if not records:
            return json.dumps({"error": "invalid JSON/JSONL"}, indent=2)
        summary = {"_type": "jsonl", "rows": len(records), "sample": _summarize_value(records[0])}
        return json.dumps(summary, indent=2)


def compute_file_stats(path: Path, source: str) -> dict[str, Any]:
    """Return compact line, char, and estimated token budget stats for a file."""
    lines = source.splitlines()
    return {
        "file": path.name,
        "lines": len(lines),
        "chars": len(source),
        "est_tokens": estimate_tokens(source),
    }


def summarize_diff_text(diff_text: str) -> str:
    """Compress a unified git diff into file deltas and hunk headers only."""
    if not diff_text.strip():
        return "Empty diff (0 files changed)"
    files: list[str] = []
    added = 0
    removed = 0
    hunks: list[str] = []
    current = ""
    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            parts = line.split()
            current = parts[-1].removeprefix("b/") if len(parts) >= 4 else line
            files.append(current)
        elif line.startswith("@@"):
            tag = f"{current}: {line}" if current else line
            hunks.append(tag)
        elif line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
    header = f"# Diff summary: {len(files)} files, +{added}/-{removed} lines"
    shown_hunks = hunks[:20]
    return "\n".join([header, *(f"file: {f}" for f in files), *shown_hunks])


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ra.ai deterministic context compressor")
    sub = parser.add_subparsers(dest="command", required=True)

    p_out = sub.add_parser("outline", help="Print AST or heading outline")
    p_out.add_argument("path")

    p_slice = sub.add_parser("slice", help="Print numbered line slice")
    p_slice.add_argument("path")
    p_slice.add_argument("start", type=int)
    p_slice.add_argument("end", type=int)

    p_log = sub.add_parser("compress-log", help="Deduplicate noisy log output")
    p_log.add_argument("path")
    p_log.add_argument("--max", type=int, default=50, dest="max_entries")

    p_json = sub.add_parser("compress-json", help="Summarize JSON/JSONL schema")
    p_json.add_argument("path")

    p_stats = sub.add_parser("stats", help="Estimate lines, chars, and tokens before reading")
    p_stats.add_argument("path")

    p_diff = sub.add_parser("diff-summary", help="Compress a unified git diff file")
    p_diff.add_argument("path")

    p_pack = sub.add_parser("pack", help="Return stats and outline in one compact JSON call")
    p_pack.add_argument("path")
    return parser


async def _async_main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.path == "-":
        path = Path("stdin")
        content = await asyncio.to_thread(sys.stdin.read)
    else:
        path = Path(args.path)
        if not path.is_file():
            print(f"ERROR: file not found: {path}", file=sys.stderr)
            return 1
        content = await read_text_async(path)
    if args.command == "outline":
        print(outline_text(path, content))
    elif args.command == "slice":
        print(slice_text(content, args.start, args.end))
    elif args.command == "compress-log":
        print(compress_log_text(content, max_entries=args.max_entries))
    elif args.command == "compress-json":
        print(compress_json_text(content))
    elif args.command == "stats":
        print(json.dumps(compute_file_stats(path, content), indent=2))
    elif args.command == "diff-summary":
        print(summarize_diff_text(content))
    elif args.command == "pack":
        stats = compute_file_stats(path, content)
        stats["outline"] = outline_text(path, content)
        print(json.dumps(stats, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    return asyncio.run(_async_main(argv))


if __name__ == "__main__":
    raise SystemExit(main())
