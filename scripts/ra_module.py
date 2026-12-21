#!/usr/bin/env python3
"""Ra.ai v2.0 async isolated on-demand module manager (no shell=True)."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shlex
import shutil
import sys
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from ra_common import (
    REPO_ROOT,
    RaModuleError,
    RaSecurityError,
    RetryPolicy,
    read_json_async,
    retry_async,
    run_subprocess_async,
)

REGISTRY_PATH = REPO_ROOT / "modules" / "registry.json"
POLICY_PATH = REPO_ROOT / "modules" / "security_policy.json"
VENVS_DIR = REPO_ROOT / "tools" / "venvs"
SAFE_NAME_PAT = re.compile(r"^[a-z0-9][a-z0-9_-]{0,48}$")


def validate_module_name(name: str) -> str:
    """Reject empty names, path traversal characters, or unsafe symbols."""
    if not name or "\x00" in name or ".." in name or "/" in name or "\\" in name:
        raise RaSecurityError(f"Invalid module name (path traversal rejected): {name!r}")
    clean = name.strip()
    if not SAFE_NAME_PAT.match(clean):
        raise RaSecurityError(f"Unsafe module name: {name!r}")
    return clean


def check_security_policy(spec: dict[str, Any], policy: dict[str, Any]) -> None:
    """Enforce OSI license allowlist, blocked repos, and dangerous pattern checks."""
    license_id = str(spec.get("license", "")).strip()
    allowed = {str(x) for x in policy.get("allowed_osi_licenses", [])}
    blocked_licenses = {str(x).upper() for x in policy.get("blocked_licenses", [])}
    if not license_id or license_id.upper() in blocked_licenses or license_id not in allowed:
        raise RaSecurityError(f"License '{license_id}' rejected by security policy")

    combined = json.dumps(spec).lower()
    for repo in policy.get("blocked_repos", []):
        if str(repo).lower() in combined:
            raise RaSecurityError(f"Blocked repository '{repo}' rejected by security policy")
    for pattern in policy.get("blocked_patterns", []):
        if str(pattern).lower() in combined:
            raise RaSecurityError(f"Blocked pattern '{pattern}' rejected by security policy")


def _venv_python(venv_dir: Path) -> Path:
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def _resolve_verify_args(verify_cmd: str, venv_dir: Path | None) -> list[str]:
    """Parse verify_cmd safely without shell=True and substitute venv python."""
    args = shlex.split(verify_cmd)
    if not args:
        raise RaModuleError("Empty verify_cmd")
    if args[0] == "python" and venv_dir is not None:
        args[0] = str(_venv_python(venv_dir))
    elif args[0] == "python3":
        args[0] = sys.executable
    return args


def match_modules(query: str, registry: dict[str, Any]) -> list[str]:
    """Return module names whose keywords or description match query tokens."""
    tokens = {tok for tok in re.split(r"[^a-z0-9]+", query.lower()) if tok}
    if not tokens:
        return []
    modules = registry.get("modules", {})
    scored: list[tuple[int, str]] = []
    for name, spec in modules.items():
        haystack_tokens = {str(k).lower() for k in spec.get("keywords", [])}
        haystack_tokens.add(name.lower())
        desc_tokens = {
            tok for tok in re.split(r"[^a-z0-9]+", str(spec.get("description", "")).lower()) if tok
        }
        score = len(tokens & haystack_tokens) * 2 + len(tokens & desc_tokens)
        if score > 0:
            scored.append((score, name))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [name for _, name in scored]


async def _load_registry_and_policy(
    registry_path: Path = REGISTRY_PATH,
    policy_path: Path = POLICY_PATH,
) -> tuple[dict[str, Any], dict[str, Any]]:
    registry = await read_json_async(registry_path)
    policy = await read_json_async(policy_path)
    if not isinstance(registry, dict) or not isinstance(policy, dict):
        raise RaModuleError("Invalid registry or security policy JSON")
    return registry, policy


async def verify_module_async(
    name: str,
    spec: dict[str, Any],
    *,
    venvs_dir: Path = VENVS_DIR,
) -> tuple[bool, str]:
    """Run module verify_cmd safely via create_subprocess_exec (no shell=True)."""
    verify_cmd = str(spec.get("verify_cmd", "")).strip()
    if not verify_cmd:
        return False, "missing verify_cmd"
    install_type = str(spec.get("install_type", ""))
    venv_dir = (venvs_dir / name) if install_type == "uv_venv" else None
    args = _resolve_verify_args(verify_cmd, venv_dir)
    if install_type == "uv_venv" and venv_dir is not None and not _venv_python(venv_dir).is_file():
        return False, f"module venv not installed at {venv_dir}"
    try:
        rc, out, err = await run_subprocess_async(args, cwd=REPO_ROOT, timeout=30.0)
    except FileNotFoundError:
        return False, f"executable not found: {args[0]}"
    if rc == 0:
        return True, (out.strip() or "ok")[:200]
    return False, (err.strip() or out.strip() or f"exit {rc}")[:200]


async def install_module_async(
    raw_name: str,
    *,
    registry_path: Path = REGISTRY_PATH,
    policy_path: Path = POLICY_PATH,
    venvs_dir: Path = VENVS_DIR,
) -> dict[str, Any]:
    """Install and verify an allowed on-demand module in an isolated venv."""
    name = validate_module_name(raw_name)
    registry, policy = await _load_registry_and_policy(registry_path, policy_path)
    modules = registry.get("modules", {})
    if name not in modules:
        raise RaModuleError(f"Unknown module '{name}'")
    spec = modules[name]
    check_security_policy(spec, policy)

    install_type = str(spec.get("install_type", ""))
    if install_type == "uv_venv":
        pkg = str(spec.get("package", "")).strip()
        if not pkg:
            raise RaModuleError(f"Module '{name}' is missing package specification")
        venv_dir = venvs_dir / name
        venv_dir.parent.mkdir(parents=True, exist_ok=True)
        uv_bin = shutil.which("uv")
        if not uv_bin:
            raise RaModuleError("uv is required to install isolated uv_venv modules")

        rc, _, err = await run_subprocess_async(
            [uv_bin, "venv", "--python", sys.executable, str(venv_dir)],
            timeout=60.0,
        )
        if rc != 0:
            raise RaModuleError(f"Failed creating venv for '{name}': {err.strip()}")

        vpy = str(_venv_python(venv_dir))

        async def _pip_install() -> None:
            irc, _, ierr = await run_subprocess_async(
                [uv_bin, "pip", "install", "--python", vpy, pkg],
                timeout=180.0,
            )
            if irc != 0:
                raise RaModuleError(f"uv pip install failed for '{pkg}': {ierr.strip()}")

        await retry_async(
            _pip_install,
            policy=RetryPolicy(attempts=3, base_delay=0.5, max_delay=4.0),
        )
    elif install_type in {"builtin", "system_check"}:
        pass
    else:
        raise RaModuleError(f"Unsupported install_type '{install_type}' for '{name}'")

    ok, detail = await verify_module_async(name, spec, venvs_dir=venvs_dir)
    if not ok:
        raise RaModuleError(f"Verification failed for '{name}': {detail}")
    return {"module": name, "status": "installed", "verify": detail}


async def uninstall_module_async(
    raw_name: str,
    *,
    venvs_dir: Path = VENVS_DIR,
) -> dict[str, Any]:
    """Remove an installed isolated module venv."""
    name = validate_module_name(raw_name)
    venv_dir = (venvs_dir / name).resolve()
    base = venvs_dir.resolve()
    if base not in venv_dir.parents:
        raise RaSecurityError(f"Refusing to remove path outside {base}")
    if venv_dir.exists():
        await asyncio.to_thread(shutil.rmtree, venv_dir)
        return {"module": name, "status": "removed"}
    return {"module": name, "status": "not_installed"}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ra.ai on-demand isolated module manager")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="List available on-demand modules")

    p_match = sub.add_parser("match", help="Match modules by task query")
    p_match.add_argument("query")

    p_install = sub.add_parser("install", help="Install an isolated module")
    p_install.add_argument("name")

    p_verify = sub.add_parser("verify", help="Verify a module without installing")
    p_verify.add_argument("name")

    p_uninstall = sub.add_parser("uninstall", help="Uninstall an isolated module venv")
    p_uninstall.add_argument("name")
    return parser


async def _async_main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "list":
            registry, _ = await _load_registry_and_policy()
            for name, spec in registry.get("modules", {}).items():
                installed = (VENVS_DIR / name).is_dir()
                state = "installed" if installed else spec.get("install_type", "on-demand")
                lic = spec.get("license", "?")
                desc = spec.get("description", "")
                print(f"{name:<14} [{lic}] ({state}) - {desc}")
            return 0
        if args.command == "match":
            registry, _ = await _load_registry_and_policy()
            print(json.dumps(match_modules(args.query, registry)))
            return 0
        if args.command == "install":
            res = await install_module_async(args.name)
            print(json.dumps(res, indent=2))
            return 0
        if args.command == "verify":
            name = validate_module_name(args.name)
            registry, _ = await _load_registry_and_policy()
            spec = registry.get("modules", {}).get(name)
            if not spec:
                raise RaModuleError(f"Unknown module '{name}'")
            ok, detail = await verify_module_async(name, spec)
            print(json.dumps({"module": name, "ok": ok, "detail": detail}, indent=2))
            return 0 if ok else 1
        if args.command == "uninstall":
            res = await uninstall_module_async(args.name)
            print(json.dumps(res, indent=2))
            return 0
    except (RaModuleError, RaSecurityError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    return asyncio.run(_async_main(argv))


if __name__ == "__main__":
    raise SystemExit(main())
