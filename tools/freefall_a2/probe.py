"""Guest-only Freefall discovery exercise. No HTTP listener or native session."""
import asyncio
import errno
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import sys
import tempfile
import time

ROOT = Path("/run/hx")
RUN = ("freefall_run_task", "freefall_task_status", "freefall_tasks", "freefall_stop",
       "freefall_observe", "freefall_act", "freefall_point", "freefall_decide", "freefall_set_mode")
REQUIRED = ("text", "id", "", "", "", "lines", "instruction", "questions", "mode")
ENDPOINT = "http://127.0.0.1:4000/v1"
SPEC = "openai-compatible:hive-local"


def check(ok):
    if not ok:
        raise PermissionError("guest probe refused")


def guarded():
    check(sys.platform == "linux" and sys.version_info[:2] == (3, 14)
          and sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize
          and os.geteuid() != 0 and Path(__file__).resolve() == ROOT / "probe.py")
    check('ID=fedora' in Path("/etc/os-release").read_text().splitlines())
    check("NoNewPrivs:\t1" in Path("/proc/self/status").read_text().splitlines())
    check(not any(Path(p).exists() for p in ("/dev/input", "/dev/dri", "/dev/snd", "/dev/video0")))
    check({p.name for p in Path("/sys/class/net").iterdir()} <= {"lo"})
    for family in (socket.AF_INET, socket.AF_INET6):
        try:
            with socket.socket(family, socket.SOCK_STREAM):
                raise PermissionError("network allowed")
        except OSError as e:
            check(e.errno in (errno.EAFNOSUPPORT, errno.EPERM, errno.EACCES))


def schema(tools):
    check(set(tools) == set(RUN))
    for key, field in zip(RUN, REQUIRED, strict=True):
        s = tools[key]
        check(s["type"] == "object" and s.get("required", []) == ([field] if field else []))
        allowed = {"text", "mode", "provider", "decider"} if field == "text" else ({field} if field else set())
        check(set(s.get("properties", {})) == allowed)
    check(tools["freefall_act"]["properties"]["lines"]["items"]["type"] == "string")
    check(tools["freefall_task_status"]["properties"]["id"]["type"] == "integer")
    check(set(tools["freefall_set_mode"]["properties"]["mode"]["enum"]) ==
          {"background", "dry-run", "drive", "guide"})


async def run(result, d):
    sys.path.insert(0, str(ROOT))
    from hive_discovery import Discovery
    env = dict(PATH="/usr/bin", HOME=d, TMPDIR=d, LANG="C.UTF-8",
               FREEFALL_PROVIDER=SPEC, FREEFALL_DECIDER=SPEC, FREEFALL_STT="whisper-local",
               FREEFALL_STT_LANGUAGE="en", FREEFALL_RUNS_DIR=d, FREEFALL_APP_NOTES="false",
               FREEFALL_OPENAI_COMPATIBLE_BASE_URL=ENDPOINT, FREEFALL_LMSTUDIO_BASE_URL=ENDPOINT,
               FREEFALL_VLLM_BASE_URL=ENDPOINT, FREEFALL_OLLAMA_BASE_URL=ENDPOINT,
               FREEFALL_WHISPER_LOCAL_BASE_URL="http://127.0.0.1:8178/v1")
    options = dict(env=env, cwd=d, stderr=asyncio.subprocess.PIPE,
                   stdout=asyncio.subprocess.PIPE, stdin=asyncio.subprocess.PIPE,
                   start_new_session=True)
    for op in ("tests", "doctor", "mcp"):
        command = [sys.executable, "-IBS", str(ROOT / "child.py"), op]
        proc = await asyncio.create_subprocess_exec(*command, **options)

        def abort():
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

        try:
            if op == "mcp":
                start = time.monotonic()
                peer = Discovery(proc.stdout, proc.stdin, abort)
                tools = await peer.run("discover")
                result["discover_ms"] = round(1000 * (time.monotonic() - start))
                result["tools"] = len(tools)
                schema(tools)
                result["schemas"] = True
                start = time.monotonic()
                await peer.run("stop")
                result["stop_ms"] = round(1000 * (time.monotonic() - start))
                result["stop_ack"] = peer.state == "stopped"
                proc.stdin.close()
                await asyncio.wait_for(proc.wait(), 2)
                result["mcp_exit"] = proc.returncode
            else:
                stdout, stderr = await asyncio.wait_for(proc.communicate(), 30)
                result[op + "_exit"] = proc.returncode
                if op == "doctor":
                    result["doctor_local"] = f"provider={SPEC} decider={SPEC} stt=whisper-local".encode() in stdout
                    result["doctor_fixes"] = b"To fix (" in stdout
                else:
                    result["offline_cases"] = int(stdout.strip()) if stdout.strip().isdigit() else 0
                result[op + "_import_failure"] = b"ImportError" in stderr or b"ModuleNotFoundError" in stderr
        except Exception as exc:
            result[op + "_timeout"] = isinstance(exc, TimeoutError)
            result[op + "_error"] = True
        finally:
            if proc.returncode is None:
                abort()
                await proc.wait()
            if op == "mcp":
                data = await proc.stderr.read()
                result["mcp_import_failure"] = b"ImportError" in data or b"ModuleNotFoundError" in data


if __name__ == "__main__":
    report = {"guard": False, "native": False, "input": False, "live": False,
              "cpython": 100 * sys.version_info.major + sys.version_info.minor}
    try:
        guarded()
        report.update(guard=True, ip_blocked=True)
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            asyncio.run(run(report, d))
    except Exception:
        report["refused"] = True
    print(json.dumps(report, sort_keys=True))
