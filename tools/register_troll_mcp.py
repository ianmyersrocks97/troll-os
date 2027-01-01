"""Register or inspect the local `troll-os` MCP server in Claude Code and Codex CLI.

Usage:
  python tools/register_troll_mcp.py status
  python tools/register_troll_mcp.py register [--claude] [--codex]

Note: For T3 Code, always use the `t3_mcp_server_update` tool instead of editing settings.json.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SERVER_SCRIPT = REPO_ROOT / "tools" / "troll_os_mcp_server.py"


def resolve_mcp_python() -> str:
    env_py = os.environ.get("TROLL_OS_MCP_PYTHON", "").strip()
    candidates = (
        Path(env_py) if env_py else None,
        REPO_ROOT / "runtime" / "python" / "Scripts" / "python.exe",
        Path(sys.executable),
        Path.home() / "AppData" / "Local" / "Programs" / "Python" / "Python312" / "python.exe",
    )
    for cand in candidates:
        if cand is not None and cand.is_file():
            return str(cand)
    return sys.executable


def _run_cli(exe_name: str, args: list[str]) -> subprocess.CompletedProcess[str]:
    found = shutil.which(exe_name)
    if not found:
        raise FileNotFoundError(f"{exe_name} not found on PATH")
    p = Path(found)
    if p.suffix.lower() == ".ps1":
        cmd = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(p), *args]
    else:
        cmd = [str(p), *args]
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def register_claude(py_exe: str) -> dict[str, object]:
    # Remove any stale entry (e.g. old worktree path) before re-adding at user scope.
    _run_cli("claude", ["mcp", "remove", "--scope", "user", "troll-os"])
    res = _run_cli(
        "claude",
        ["mcp", "add", "--scope", "user", "--transport", "stdio", "troll-os", "--", py_exe, "-B", str(SERVER_SCRIPT)],
    )
    return {"cli": "claude", "returncode": res.returncode, "stdout": res.stdout.strip(), "stderr": res.stderr.strip()}


def register_codex(py_exe: str) -> dict[str, object]:
    _run_cli("codex", ["mcp", "remove", "troll-os"])
    res = _run_cli(
        "codex",
        ["mcp", "add", "troll-os", "--", py_exe, "-B", str(SERVER_SCRIPT)],
    )
    return {"cli": "codex", "returncode": res.returncode, "stdout": res.stdout.strip(), "stderr": res.stderr.strip()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Register local troll-os MCP server in Claude Code and Codex CLI.")
    parser.add_argument("action", choices=("status", "register"))
    parser.add_argument("--claude", action="store_true")
    parser.add_argument("--codex", action="store_true")
    args = parser.parse_args(argv)
    py_exe = resolve_mcp_python()
    if args.action == "status":
        print(f"MCP Python:    {py_exe}")
        print(f"MCP Script:    {SERVER_SCRIPT}")
        for cli in ("claude", "codex"):
            try:
                res = _run_cli(cli, ["mcp", "list"])
                present = "troll-os" in (res.stdout + res.stderr)
                print(f"{cli:14s}: {'registered' if present else 'not registered'}")
            except FileNotFoundError:
                print(f"{cli:14s}: CLI not installed")
        return 0

    do_claude = args.claude or (not args.claude and not args.codex)
    do_codex = args.codex or (not args.claude and not args.codex)
    rc = 0
    if do_claude:
        out = register_claude(py_exe)
        print("claude:", out)
        rc = rc or int(out["returncode"])
    if do_codex:
        out = register_codex(py_exe)
        print("codex:", out)
        rc = rc or int(out["returncode"])
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
