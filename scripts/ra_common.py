#!/usr/bin/env python3
"""Ra.ai shared stdlib-only async core utilities."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import re
import sqlite3
import stat
import sys
import tempfile
import urllib.error
import urllib.request
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT: Path = Path(__file__).resolve().parent.parent
HANDOFF_DEFAULT: Path = REPO_ROOT / ".ra" / "handoff.json"

SECRET_PAT: re.Pattern[str] = re.compile(
    r"(?:nvapi-[A-Za-z0-9_-]{10,}"
    r"|csk-[A-Za-z0-9_-]{10,}"
    r"|ghp_[A-Za-z0-9]{10,}"
    r"|github_pat_[A-Za-z0-9_]{10,}"
    r"|sk-or-[A-Za-z0-9_-]{10,}"
    r"|sk-[A-Za-z0-9_-]{10,}"
    r"|AIza[A-Za-z0-9_-]{10,}"
    r"|gsk_[A-Za-z0-9_-]{10,}"
    r"|Bearer\s+[A-Za-z0-9._-]{10,})"
)

BRAND_VERSION_PAT: re.Pattern[str] = re.compile(
    r"(?:Ra\.ai\s+v2(?:\.\d+)?|\bv2\.0(?:\.\d+)?\b|\bv2\.1\b)",
    re.IGNORECASE,
)

REDACTED = "[REDACTED]"


class RaError(Exception):
    """Base exception for all Ra.ai runtime errors."""


class RaConfigError(RaError):
    """Raised when configuration, manifests, or user input is invalid."""


class RaProviderError(RaError):
    """Raised when an LLM provider request fails or returns empty output."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retryable: bool = False,
        category: str = "transient",
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable
        self.category = category
        self.retry_after = retry_after


class RaSecurityError(RaError):
    """Raised when a security, license, or path-safety policy is violated."""


class RaModuleError(RaError):
    """Raised when installing, verifying, or removing a module fails."""


class RaTimeoutError(RaError):
    """Raised when an operation exceeds its timeout budget."""


def redact_secrets(text: str) -> str:
    """Replace any recognized secret or bearer token with [REDACTED]."""
    return SECRET_PAT.sub(REDACTED, text)


def estimate_tokens(text: str) -> int:
    """Deterministic ~4-chars-per-token upper estimate shared across Ra.ai."""
    return (len(text) + 3) // 4


def truncate_middle(text: str, max_chars: int = 800) -> str:
    """Keep the head and tail of long text while dropping repetitive middle content."""
    if max_chars <= 0 or len(text) <= max_chars:
        return text
    marker = "\n...[truncated]...\n"
    if max_chars <= len(marker) + 2:
        return text[:max_chars]
    budget = max_chars - len(marker)
    head = budget // 2
    tail = budget - head
    return f"{text[:head]}{marker}{text[-tail:]}"


class RedactingFilter(logging.Filter):
    """Logging filter that scrubs secrets from log messages and args."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)
        record.msg = redact_secrets(rendered)
        record.args = ()
        return True


class JsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON objects for stderr."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": redact_secrets(record.getMessage()),
        }
        if record.exc_info:
            payload["exc"] = redact_secrets(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def get_logger(name: str = "ra") -> logging.Logger:
    """Return a structured JSON logger writing to stderr with secret redaction."""
    logger = logging.getLogger(name)
    level_name = os.environ.get("RA_LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logger.setLevel(level)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(JsonFormatter())
        handler.addFilter(RedactingFilter())
        logger.addHandler(handler)
        logger.propagate = False
    return logger


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Exponential backoff configuration for retry_async."""

    attempts: int = 3
    base_delay: float = 0.25
    max_delay: float = 4.0
    jitter: float = 0.1

    def delay_for(self, attempt_index: int) -> float:
        raw: float = min(self.max_delay, self.base_delay * (2**attempt_index))
        spread = raw * self.jitter
        return max(0.0, raw + random.uniform(-spread, spread))  # noqa: S311


async def retry_async[R](
    func: Callable[[], Awaitable[R]],
    *,
    policy: RetryPolicy | None = None,
    retry_if: Callable[[BaseException], bool] | None = None,
    sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> R:
    """Execute an async callable with exponential backoff and jitter."""
    cfg = policy or RetryPolicy()
    if cfg.attempts < 1:
        raise RaConfigError("RetryPolicy.attempts must be >= 1")
    last_exc: BaseException | None = None
    for idx in range(cfg.attempts):
        try:
            return await func()
        except Exception as exc:
            last_exc = exc
            should_retry = retry_if(exc) if retry_if is not None else True
            if not should_retry or idx == cfg.attempts - 1:
                raise
            await sleep_fn(cfg.delay_for(idx))
    assert last_exc is not None
    raise last_exc


def _strip_env_quotes(value: str) -> str:
    val = value.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
        return val[1:-1]
    return val


def read_env_file(path: Path) -> dict[str, str]:
    """Read key=value pairs from a .env file, ignoring comments and blanks."""
    if not path.is_file():
        return {}
    result: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        clean_key = key.strip()
        if clean_key:
            result[clean_key] = _strip_env_quotes(value)
    return result


def write_env_file(path: Path, updates: Mapping[str, str]) -> None:
    """Update a .env file while preserving comments/unrelated vars and chmod 600."""
    path.parent.mkdir(parents=True, exist_ok=True)
    existing_lines: list[str] = (
        path.read_text(encoding="utf-8", errors="replace").splitlines()
        if path.is_file()
        else []
    )
    remaining = dict(updates)
    new_lines: list[str] = []

    for line in existing_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            new_lines.append(line)
            continue
        candidate = stripped[7:].strip() if stripped.startswith("export ") else stripped
        key = candidate.split("=", 1)[0].strip()
        if key in remaining:
            new_lines.append(f"{key}={remaining.pop(key)}")
        else:
            new_lines.append(line)

    for key, value in remaining.items():
        new_lines.append(f"{key}={value}")

    content = "\n".join(new_lines) + "\n"
    path.write_text(content, encoding="utf-8")
    if os.name == "posix":
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)


def remove_env_keys(path: Path, keys: Sequence[str]) -> list[str]:
    """Remove specified keys from a .env file while preserving comments and chmod 600."""
    if not path.is_file() or not keys:
        return []
    targets = set(keys)
    removed: list[str] = []
    new_lines: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            new_lines.append(line)
            continue
        candidate = stripped[7:].strip() if stripped.startswith("export ") else stripped
        key = candidate.split("=", 1)[0].strip()
        if key in targets:
            removed.append(key)
        else:
            new_lines.append(line)
    if removed:
        content = "\n".join(new_lines) + ("\n" if new_lines else "")
        path.write_text(content, encoding="utf-8")
        if os.name == "posix":
            os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    return removed


def _read_windows_user_env() -> dict[str, str]:
    """Read Windows System (HKLM) and User (HKCU) Environment Variables (no-op on POSIX)."""
    if os.name != "nt":
        return {}
    try:
        import importlib

        winreg: Any = importlib.import_module("winreg")
    except ImportError:
        return {}
    values: dict[str, str] = {}
    targets = (
        (
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
        ),
        (winreg.HKEY_CURRENT_USER, "Environment"),
    )
    for hive, subkey in targets:
        try:
            with winreg.OpenKey(hive, subkey) as reg_key:
                idx = 0
                while True:
                    try:
                        name, val, _ = winreg.EnumValue(reg_key, idx)
                    except OSError:
                        break
                    idx += 1
                    if isinstance(name, str) and isinstance(val, str):
                        cleaned = val.strip()
                        if cleaned:
                            values[name] = cleaned
        except OSError:
            continue
    return values


def load_env_with_defaults(env_path: Path | None = None) -> dict[str, str]:
    """Merge Windows user env < .env < os.environ (process env takes precedence)."""
    path = env_path if env_path is not None else REPO_ROOT / ".env"
    merged = _read_windows_user_env()
    merged.update(read_env_file(path))
    merged.update(os.environ)
    return merged


async def read_text_async(path: Path) -> str:
    """Read UTF-8 text from a file off the event loop."""
    return await asyncio.to_thread(path.read_text, "utf-8", "replace")


async def write_text_async(path: Path, content: str) -> None:
    """Write UTF-8 text to a file off the event loop, creating parent dirs."""

    def _write() -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    await asyncio.to_thread(_write)


async def write_json_atomic_async(path: Path, data: Any) -> None:
    """Atomically write JSON via a temp sibling file and os.replace."""
    serialized = json.dumps(data, indent=2, ensure_ascii=False) + "\n"

    def _atomic_write() -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_file.write(serialized)
            tmp_path = Path(tmp_file.name)
        os.replace(tmp_path, path)

    await asyncio.to_thread(_atomic_write)


async def read_json_async(path: Path) -> Any:
    """Read and parse a JSON file off the event loop."""
    text = await read_text_async(path)
    return json.loads(text)


async def write_json_async(path: Path, data: Any) -> None:
    """Serialize and write JSON off the event loop."""
    await write_text_async(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


async def read_handoff_async(path: Path = HANDOFF_DEFAULT) -> dict[str, Any]:
    """Read compact .ra/handoff.json state, returning empty dict if missing."""
    if not path.is_file():
        return {}
    try:
        data = await read_json_async(path)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


async def write_handoff_async(
    state: Mapping[str, Any],
    path: Path = HANDOFF_DEFAULT,
) -> dict[str, Any]:
    """Persist .ra/handoff.json atomically with an updated UTC timestamp."""
    payload = dict(state)
    payload["updated_at"] = datetime.now(UTC).isoformat()
    await write_json_atomic_async(path, payload)
    return payload


@dataclass(frozen=True, slots=True)
class HttpResponse:
    """Simple HTTP response container."""

    status: int
    body: str
    headers: dict[str, str]


def _http_request_sync(
    url: str,
    *,
    method: str,
    headers: Mapping[str, str] | None,
    data: bytes | None,
    timeout: float,
) -> HttpResponse:
    req = urllib.request.Request(
        url,
        data=data,
        headers=dict(headers or {}),
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return HttpResponse(status=int(resp.status), body=raw, headers=resp_headers)
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            err_body = str(exc.reason)
        resp_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        return HttpResponse(status=int(exc.code), body=err_body, headers=resp_headers)
    except TimeoutError as exc:
        raise RaTimeoutError(f"HTTP timeout for {url}: {exc}") from exc
    except urllib.error.URLError as exc:
        raise RaProviderError(
            f"HTTP connection error for {url}: {exc.reason}",
            retryable=True,
            category="transient",
        ) from exc


async def http_request_async(
    url: str,
    *,
    method: str = "GET",
    headers: Mapping[str, str] | None = None,
    json_body: Any | None = None,
    timeout: float = 30.0,
) -> HttpResponse:
    """Perform a proxy-safe async HTTP request using stdlib urllib in a thread."""
    req_headers = dict(headers or {})
    data: bytes | None = None
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    return await asyncio.to_thread(
        _http_request_sync,
        url,
        method=method,
        headers=req_headers,
        data=data,
        timeout=timeout,
    )


async def run_subprocess_async(
    args: Sequence[str],
    *,
    cwd: Path | None = None,
    timeout: float = 60.0,
    env: Mapping[str, str] | None = None,
) -> tuple[int, str, str]:
    """Execute a subprocess without shell=True and return (rc, stdout, stderr)."""
    if not args:
        raise RaConfigError("Subprocess command args cannot be empty")
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            cwd=str(cwd) if cwd is not None else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=dict(env) if env is not None else None,
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError as exc:
        raise RaTimeoutError(f"Command timed out after {timeout}s: {args[0]}") from exc
    rc = proc.returncode if proc.returncode is not None else -1
    return (
        rc,
        stdout_b.decode("utf-8", errors="replace"),
        stderr_b.decode("utf-8", errors="replace"),
    )


async def run_sqlite_async[R](db_path: Path, fn: Callable[[sqlite3.Connection], R]) -> R:
    """Run a sqlite3 callback in a worker thread with guaranteed connection closing."""

    def _run() -> R:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path))
        try:
            conn.row_factory = sqlite3.Row
            return fn(conn)
        finally:
            conn.close()

    return await asyncio.to_thread(_run)


def detect_host_ram_gib() -> float:
    """Best-effort total host RAM detection in GiB using stdlib only."""
    try:
        if hasattr(os, "sysconf"):
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            valid_pages = isinstance(pages, int) and pages > 0
            valid_size = isinstance(page_size, int) and page_size > 0
            if valid_pages and valid_size:
                return (pages * page_size) / (1024**3)
    except (ValueError, OSError):
        pass
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        for line in meminfo.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("MemTotal:"):
                parts = line.split()
                if len(parts) >= 2 and parts[1].isdigit():
                    return int(parts[1]) / (1024**2)
    return 0.0
