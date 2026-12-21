#!/usr/bin/env python3
"""Ra.ai Task-Aware On-Demand Module Manager (isolated venvs + policy gate).

Commands:
  list
  match "<task description>"
  install <module> [--dry-run]
  verify <module>
  uninstall <module>
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
REGISTRY_PATH = ROOT / "modules" / "registry.json"
POLICY_PATH = ROOT / "modules" / "security_policy.json"
VENVS_DIR = ROOT / "tools" / "venvs"
PACKS_DIR = ROOT / "tools" / "packs"


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def has_gpu() -> bool:
    return shutil.which("nvidia-smi") is not None


def check_security_policy(spec: dict[str, Any], policy: dict[str, Any]) -> tuple[bool, str]:
    lic = str(spec.get("license") or "").strip()
    if lic in policy.get("blocked_licenses", []):
        return False, f"Blocked license: {lic}"
    if lic not in policy.get("allowed_osi_licenses", []):
        return False, f"License not in allowlist: {lic}"

    serialized = json.dumps(spec).lower()
    for pat in policy.get("blocked_patterns", []):
        if pat.lower() in serialized:
            return False, f"Matched blocked pattern: {pat}"

    if spec.get("requires_gpu") and not has_gpu():
        return False, "Module requires GPU, but no GPU was detected on this host."
    return True, "OK"


def match_modules(query: str, registry: dict[str, Any]) -> list[tuple[int, str, dict[str, Any]]]:
    q_tokens = set(query.lower().split())
    scored: list[tuple[int, str, dict[str, Any]]] = []
    for name, spec in registry.get("modules", {}).items():
        kws = set(k.lower() for k in spec.get("keywords", []))
        hits = len(q_tokens & kws) + (1 if name.lower() in query.lower() else 0)
        if hits > 0:
            scored.append((hits, name, spec))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return scored


def venv_python(name: str) -> Path:
    unix_py = VENVS_DIR / name / "bin" / "python"
    win_py = VENVS_DIR / name / "Scripts" / "python.exe"
    return win_py if win_py.exists() else unix_py


def install_module(name: str, dry_run: bool = False) -> int:
    registry = load_json(REGISTRY_PATH)
    policy = load_json(POLICY_PATH)
    modules = registry.get("modules", {})
    if name not in modules:
        print(f"Error: unknown module '{name}'. Run 'list' to see available packs.", file=sys.stderr)
        return 2

    spec = modules[name]
    ok, reason = check_security_policy(spec, policy)
    if not ok:
        print(f"POLICY REJECT [{name}]: {reason}", file=sys.stderr)
        return 1

    install_type = spec.get("install_type")
    if install_type == "builtin":
        print(f"[OK] '{name}' is built into Ra.ai ({spec['package']}); no install needed.")
        return 0
    if install_type == "system_check":
        binary = spec["package"]
        found = shutil.which(binary)
        print(f"[{'OK' if found else 'MISSING'}] system binary '{binary}': {found or 'not found'}")
        return 0 if (found or dry_run) else 1

    if install_type == "uv_venv":
        target = VENVS_DIR / name
        pkg = spec["package"]
        if dry_run:
            print(f"[DRY-RUN] Would create isolated venv: {target}")
            print(f"[DRY-RUN] Would run: uv pip install --python {target}/bin/python {pkg}")
            return 0
        uv = shutil.which("uv")
        if not uv:
            print("Error: 'uv' is required for isolated venv module installs.", file=sys.stderr)
            return 1
        target.mkdir(parents=True, exist_ok=True)
        venv_cmd = [uv, "venv", "--clear", "--python", "3.12", str(target)]
        r1 = subprocess.run(venv_cmd, check=False)
        if r1.returncode != 0:
            r1 = subprocess.run([uv, "venv", "--clear", str(target)], check=False)
            if r1.returncode != 0:
                return r1.returncode
        py = venv_python(name)
        r2 = subprocess.run([uv, "pip", "install", "--python", str(py), pkg], check=False)
        if r2.returncode != 0:
            return r2.returncode
        print(f"[INSTALLED] {name} ({pkg}) -> {target}")
        return 0

    print(f"Error: unsupported install_type '{install_type}'", file=sys.stderr)
    return 1


def verify_module(name: str) -> int:
    registry = load_json(REGISTRY_PATH)
    spec = registry.get("modules", {}).get(name)
    if not spec:
        print(f"Error: unknown module '{name}'", file=sys.stderr)
        return 2
    cmd = spec.get("verify_cmd", "")
    if not cmd:
        print(f"[SKIP] No verify_cmd for '{name}'")
        return 0

    if spec.get("install_type") == "uv_venv":
        py = venv_python(name)
        if not py.exists():
            print(f"[NOT INSTALLED] {name} (missing {py})", file=sys.stderr)
            return 1
        cmd = cmd.replace("python ", f'"{py}" ', 1)

    res = subprocess.run(cmd, shell=True, cwd=str(ROOT), check=False)
    print(f"[{'PASS' if res.returncode == 0 else 'FAIL'}] verify {name} (exit={res.returncode})")
    return res.returncode


def uninstall_module(name: str) -> int:
    removed = False
    for base in (VENVS_DIR / name, PACKS_DIR / name):
        if base.exists():
            shutil.rmtree(base)
            print(f"[REMOVED] {base}")
            removed = True
    if not removed:
        print(f"[OK] No isolated artifacts found for '{name}'.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ra.ai on-demand module manager.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    p_m = sub.add_parser("match")
    p_m.add_argument("query")
    p_i = sub.add_parser("install")
    p_i.add_argument("name")
    p_i.add_argument("--dry-run", action="store_true")
    p_v = sub.add_parser("verify")
    p_v.add_argument("name")
    p_u = sub.add_parser("uninstall")
    p_u.add_argument("name")

    args = parser.parse_args(argv)
    if args.cmd == "list":
        reg = load_json(REGISTRY_PATH)
        for name, spec in reg.get("modules", {}).items():
            print(f"{name:14s} [{spec['license']:10s}] ({spec['install_type']:12s}) — {spec['description']}")
        return 0
    if args.cmd == "match":
        reg = load_json(REGISTRY_PATH)
        hits = match_modules(args.query, reg)
        print(json.dumps([{"module": n, "score": s, "license": sp["license"]} for s, n, sp in hits], indent=2))
        return 0
    if args.cmd == "install":
        return install_module(args.name, dry_run=args.dry_run)
    if args.cmd == "verify":
        return verify_module(args.name)
    if args.cmd == "uninstall":
        return uninstall_module(args.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
