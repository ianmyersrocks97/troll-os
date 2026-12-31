"""V4 Ruflo adapter + Jev advisor (Spec v4 §0.2 / §5.2, Phase 5).

Speaks MCP over stdio to one pinned Ruflo install (pins.yaml `ruflo`) and offers one bounded operation,
`run_swarm`: a lead plans, up to 3 workers answer in parallel on local gpt-oss, their results pass through
staging memory, the lead merges. One round, text only: no shell, file or browser tool is ever called.

Charter §12 annotations:
- 3A (On-device state): Ruflo runs with its cwd, home and memory inside the staging folder. The live
  `.swarm/memory.db` is never opened, written or passed to it.
- 3B (Graceful degradation): with no pinned install the adapter says so honestly and does nothing; with the
  GPU busy it answers "busy" and never makes LM Studio load a model.
- 5A (Inspectable triggers): every refusal and result names its rule id; the allowlist is checked first.
- M1 (One door): an unlisted tool is refused before anything is spawned. Jev only advises; the firewall verdict
  decides, and advice can only tighten it, never loosen it.

ponytail: JevAdvisor runs its transport in a daemon thread; a hung transport is abandoned (Python cannot kill a
thread), not stopped. Move it behind the sandbox runner if a real transport ever blocks.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import queue
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes
from pathlib import Path
from typing import Any, Callable, ContextManager, Iterable

HANDSFREE_LEVEL = "H0"  # no voice path; adapters run only behind a gated Proposal
DATA_CLASS_MAX = "P1"   # staging memory may hold local paths; nothing leaves the machine

DEFAULT_APPS_YAML = Path(__file__).resolve().parents[1] / "config" / "apps.yaml"
STAGING_DB_NAME = "ruflo_staging_memory.db"
SWARM_DB_NAME = "memory.db"  # Ruflo stores at <memory root>/memory.db, so its DB path must be that file
MAX_TIMEOUT_S = 60.0
JEV_TIMEOUT_CEILING_S = 2.0
RUFLO_VERSION = "3.88.1"
DEFAULT_INSTALL_DIR = Path(r"D:\Plans\hexGenieOS\runtime\tools\ruflo") / RUFLO_VERSION
DEFAULT_PINS = Path(__file__).resolve().parents[2] / "pins.yaml"
CLI_ENTRY = Path("node_modules/@claude-flow/cli/bin/cli.js")
NETGUARD = Path(__file__).resolve().with_name("ruflo_netguard.cjs")
MODEL = "openai/gpt-oss-20b"
BASE_URL = "http://127.0.0.1:1234"
# Allowlist for run_swarm: coordination, one text-only model call, and staging memory. Nothing else.
SWARM_TOOLS = frozenset({"swarm_init", "agent_spawn", "agent_execute", "memory_store", "memory_retrieve", "swarm_shutdown"})
MAX_WORKERS = 3
MAX_WALL_S = 900.0
DEFAULT_WALL_S = 600.0  # a cold Ruflo start plus its first memory call took over 400 s on this disk
# gpt-oss is loaded with an 8192 context shared by 4 slots: these keep lead + 3 workers inside it.
MAX_GOAL_CHARS, MAX_ROLE_CHARS, PLAN_CHARS, RESULT_CHARS = 1500, 200, 1200, 1800
PLAN_TOKENS, WORKER_TOKENS, MERGE_TOKENS = 700, 900, 900
_SYSTEM = "You are one agent in a small team. Answer in plain text. You have no tools, files, shell or web access."
_TOOL_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,80}$")


def _load_app_tools(apps_yaml_path: Path | None, app_id: str) -> frozenset[str]:
    import yaml  # lazy: only needed when an app allowlist is read

    data = yaml.safe_load(Path(apps_yaml_path or DEFAULT_APPS_YAML).read_text(encoding="utf-8")) or {}
    app = (data.get("apps") or {}).get(app_id)
    if app is None:
        raise ValueError(f"ruflo_app_not_found: {app_id}")
    return frozenset(str(t) for t in app.get("tools") or [])


class RufloAdapter:
    """Allowlisted, staging-only bridge to the pinned Ruflo MCP server. Deny by default."""

    def __init__(
        self,
        staging_dir: Path,
        *,
        allowed_tools: Iterable[str] | None = None,
        apps_yaml_path: Path | None = None,
        app_id: str | None = None,
        install_dir: Path | None = None,
        pins_path: Path | None = None,
        command: list[str] | None = None,
        base_url: str = BASE_URL,
        model_loaded: Callable[[str], bool] | None = None,
        timeout_s: float = 30.0,
    ) -> None:
        staging = Path(staging_dir)
        if any(p.lower() == ".swarm" for p in staging.resolve().parts):
            raise PermissionError("ruflo_live_memory_refused")
        from scaffold.v4_runtime.router import validate_local_endpoint  # lazy

        self.base_url = validate_local_endpoint(base_url).rstrip("/")  # loopback only, before anything exists
        staging.mkdir(parents=True, exist_ok=True)
        self.staging_dir = staging.resolve()
        if self.staging_dir.parent == self.staging_dir:
            raise PermissionError("ruflo_staging_is_a_drive_root")  # Ruflo ignores a project folder that is a root
        tools = frozenset(allowed_tools) if allowed_tools is not None else None
        if app_id is not None:
            app_tools = _load_app_tools(apps_yaml_path, app_id)
            tools = app_tools if tools is None else tools & app_tools
        self.allowed_tools: frozenset[str] = tools if tools is not None else frozenset()  # no source = deny all
        self.install_dir = Path(install_dir) if install_dir is not None else None
        self.pins_path = Path(pins_path or DEFAULT_PINS)
        self._command = list(command) if command is not None else None  # tests: a fake Ruflo process
        self._model_loaded = model_loaded or self._lmstudio_loaded
        self.timeout_s = max(0.1, min(float(timeout_s), MAX_TIMEOUT_S))

    def command(self) -> list[str] | None:
        """argv of the pinned Ruflo MCP server, or None unless node, lock, versions and entry file match pins.yaml.

        Starts @claude-flow/cli directly: the `ruflo` wrapper only searches parent folders for that same file.
        ponytail: the lock and entry file are hashed, not all 743 packages; hash the tree if this folder is ever shared.
        """
        if self._command is not None:
            return self._command
        if self.install_dir is None:
            return None
        root, entry = self.install_dir.resolve(), (self.install_dir / CLI_ENTRY).resolve()
        try:
            pin = json.loads(self.pins_path.read_text(encoding="utf-8"))["tools"]["ruflo"]
            node = Path(pin["node"]["path"])
            ok = (
                pin["version"] == RUFLO_VERSION
                and entry.is_relative_to(root)
                and all(json.loads((root / "node_modules" / p / "package.json").read_text(encoding="utf-8"))["version"]
                        == RUFLO_VERSION for p in ("ruflo", "@claude-flow/cli"))
                and _sha256((root / "package-lock.json").read_bytes().replace(b"\r\n", b"\n")) == pin["lock"]["sha256_lf"]
                and _sha256(entry.read_bytes()) == pin["entry_sha256"]
                and _sha256(node.read_bytes()) == pin["node"]["sha256"]
            )
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return [str(node), str(entry), "mcp", "start"] if ok else None

    # -- memory isolation -------------------------------------------------------------------------
    def validate_memory_path(self, memory_db_path: str | Path | None = None) -> Path:
        """Return the staging memory path, or raise PermissionError for the live store / anything outside staging."""
        raw = (self.staging_dir / STAGING_DB_NAME) if memory_db_path is None else Path(memory_db_path)
        if any(part.lower() == ".swarm" for part in raw.parts):
            raise PermissionError("ruflo_live_memory_refused")
        candidate = raw if raw.is_absolute() else (self.staging_dir / raw)
        check_paths = [candidate]
        p_cur = candidate.parent
        while p_cur != p_cur.parent and p_cur != self.staging_dir and self.staging_dir in p_cur.parents:
            check_paths.append(p_cur)
            p_cur = p_cur.parent
        for item in check_paths:
            try:
                st = os.lstat(item)
            except OSError:
                st = None
            if st is not None and (item.is_symlink() or bool(getattr(st, "st_file_attributes", 0) & 0x400)):
                raise PermissionError("ruflo_live_memory_refused")
        resolved = candidate.resolve()
        if any(part.lower() == ".swarm" for part in resolved.parts):
            raise PermissionError("ruflo_live_memory_refused")
        if resolved.parent != self.staging_dir and self.staging_dir not in resolved.parents:
            raise PermissionError("ruflo_memory_outside_staging")
        return resolved

    # -- call -------------------------------------------------------------------------------------
    def check(self, tool: str, *, memory_db_path: str | Path | None = None) -> dict[str, Any]:
        """Allowlist, staging and presence only. Spawns nothing."""
        if tool not in self.allowed_tools:  # first gate: nothing is validated or spawned for an unlisted tool
            raise PermissionError("ruflo_tool_not_in_allowlist")
        if not _TOOL_RE.match(tool):
            raise ValueError("ruflo_tool_name_invalid")
        db = self.validate_memory_path(memory_db_path)
        present = self.command() is not None
        out = {"tool": tool, "allowlist_checked": True, "memory_isolated": True, "memory_db": str(db),
               "binary_present": present, "ok": present}
        if not present:
            out["reason"] = "ruflo_binary_not_installed"
        return out

    def environment(self) -> dict[str, str]:
        """Sandbox-scrubbed environment (no inherited keys) plus the four provider variables, forced to loopback."""
        from scaffold.sandbox.runner import SandboxPolicy, scrubbed_env  # lazy

        ws, home = str(self.staging_dir), self.staging_dir / "home"
        # Ruflo ignores CLAUDE_FLOW_CWD when it equals the home folder and then adopts the nearest parent project,
        # so home is a subfolder, and staging carries its own project marker for any lookup that walks up.
        # Its own policy switch then refuses the shell, network and file-write tools this adapter never calls.
        for name, text in ((".claude-flow/config.json", "{}"), (".harness/mcp-policy.json", json.dumps(
                {"allowShell": False, "allowNetwork": False, "allowFileWrite": False}))):
            path = self.validate_memory_path(name)
            path.parent.mkdir(exist_ok=True)
            path.write_text(text, encoding="utf-8")
        home.mkdir(exist_ok=True)
        env = scrubbed_env(SandboxPolicy(workspace=self.staging_dir))
        env.update({
            "RUFLO_PROVIDER": "ollama", "OLLAMA_BASE_URL": self.base_url, "OLLAMA_DEFAULT_MODEL": MODEL,
            "OLLAMA_API_KEY": "local",  # not a secret: Ruflo's marker for "send no Authorization header"
            "CLAUDE_FLOW_DB_PATH": str(self.validate_memory_path(SWARM_DB_NAME)), "CLAUDE_FLOW_MEMORY_PATH": ws,
            "CLAUDE_FLOW_SWARM_DIR": ws, "CLAUDE_FLOW_CWD": ws, "CLAUDE_FLOW_MODE": "v3",
            "HOME": str(home), "USERPROFILE": str(home), "APPDATA": str(home), "LOCALAPPDATA": str(home),
            "RUFLO_MCP_ENFORCE_POLICY": "1",
            "NODE_OPTIONS": '--require "%s"' % str(NETGUARD).replace("\\", "/"),
        })
        return env

    def _lmstudio_loaded(self, model: str) -> bool:
        """Read-only LM Studio state. Anything unclear is "not loaded", so no request can trigger a load."""
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(f"{self.base_url}/api/v0/models/{model}", timeout=5) as r:  # noqa: S310 - loopback only
                return json.load(r).get("state") == "loaded"
        except (OSError, ValueError, AttributeError):
            return False

    # -- swarm ------------------------------------------------------------------------------------
    def run_swarm(
        self,
        goal: str,
        roles: list[str],
        *,
        gpu_guard: Callable[[], ContextManager[dict[str, Any]]] | None = None,
        cancel: threading.Event | None = None,
        wall_s: float = DEFAULT_WALL_S,
        record: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Lead plans, 1-3 workers run in parallel, the lead merges. `record` is filled live for status reads."""
        missing = SWARM_TOOLS - self.allowed_tools
        if missing:
            raise PermissionError("ruflo_tool_not_in_allowlist")
        validate_swarm_request(goal, roles)
        rec: dict[str, Any] = record if record is not None else {}
        rec.update({"state": "running", "reason": "", "goal": goal, "roles": list(roles), "calls": [], "answer": None,
                    "started_at": time.time(), "process": None})
        cancel = cancel or threading.Event()
        deadline = time.monotonic() + max(0.1, min(float(wall_s), MAX_WALL_S))

        def end(state: str, reason: str = "") -> dict[str, Any]:
            rec.update({"state": state, "reason": reason, "finished_at": time.time()})
            return rec

        command = self.command()
        if command is None:
            return end("failed", "ruflo_binary_not_installed")
        if gpu_guard is None:
            return end("busy", "gpu_guard_missing")
        try:
            with gpu_guard() as choice:  # held for the whole run: no model swap can start under it
                if choice.get("model") != MODEL or not self._model_loaded(MODEL):
                    return end("busy", str(choice.get("reason") or "gpt_oss_not_loaded") if choice.get("model") != MODEL
                               else "gpt_oss_not_loaded")
                state, reason = self._swarm(command, goal, roles, rec, cancel, deadline)
        except _Stop as exc:
            return end(exc.state, exc.reason)
        except Exception as exc:  # noqa: BLE001 - the result says what happened; the session is already closed
            logging.getLogger(__name__).warning("ruflo swarm failed", exc_info=True)
            return end("failed", f"ruflo_internal_error: {type(exc).__name__}")  # the text may hold local paths
        return end(state, reason)

    def _swarm(self, command: list[str], goal: str, roles: list[str], rec: dict[str, Any],
               cancel: threading.Event, deadline: float) -> tuple[str, str]:
        session = _McpSession(command, self.environment(), self.staging_dir, self.allowed_tools, cancel, deadline)
        swarm_id = None
        rec["process"] = {"pid": session.pid, "closed": False}
        try:
            session.initialize()
            swarm_id = session.tool("swarm_init", topology="hierarchical", maxAgents=MAX_WORKERS + 1,
                                    strategy="specialized").get("swarmId")
            if not swarm_id:
                return "failed", "ruflo_swarm_init_failed"
            rec["swarm_id"] = swarm_id
            workers = [(f"w{i}", role) for i, role in enumerate(roles, 1)]
            for agent, _ in [("lead", ""), *workers]:
                kind = "coordinator" if agent == "lead" else "researcher"
                if not session.tool("agent_spawn", agentType=kind, agentId=agent, swarmId=swarm_id, model=MODEL).get("success"):
                    return "failed", f"ruflo_agent_spawn_failed: {agent}"

            def execute(agent: str, role: str, phase: str, prompt: str, max_tokens: int) -> str | None:
                call = {"agent": agent, "role": role, "phase": phase, "max_tokens": max_tokens, "model": None,
                        "input_tokens": None, "output_tokens": None, "started_at": time.time(), "ok": False, "error": ""}
                rec["calls"].append(call)
                try:
                    r = session.tool("agent_execute", agentId=agent, prompt=prompt, systemPrompt=_SYSTEM,
                                     maxTokens=max_tokens, timeoutMs=max(1000, int(session.left() * 1000)))
                except BaseException:
                    call["error"] = "interrupted"
                    raise
                finally:
                    call["finished_at"] = time.time()
                    call["seconds"] = round(call["finished_at"] - call["started_at"], 3)
                usage = r.get("usage") or {}
                call.update(model=r.get("model"), input_tokens=usage.get("inputTokens"), output_tokens=usage.get("outputTokens"))
                text = str(r.get("output") or "").strip()
                if not r.get("success"):
                    call["error"] = str(r.get("error") or "call_failed")[:300]
                elif r.get("model") != MODEL:
                    call["error"] = "unexpected_model"
                elif not text:
                    call["error"] = "empty_output"
                else:
                    call.update(ok=True, output=text)
                    return text
                return None

            team = "\n".join(f"{a}: {role}" for a, role in workers)
            plan = execute("lead", "lead", "plan",
                           f"Goal: {goal}\nWorkers:\n{team}\nGive each worker one short job, one line each, as 'w1: ...'.",
                           PLAN_TOKENS)
            if plan is None:
                return "failed", "lead_plan_failed"

            def work(item: tuple[str, str]) -> str | None:
                agent, role = item
                return execute(agent, role, "work",
                               f"Goal: {goal}\nTeam plan:\n{plan[:PLAN_CHARS]}\nYou are {agent} ({role}). "
                               "Do only your own job. Be brief.", WORKER_TOKENS)

            with ThreadPoolExecutor(max_workers=len(workers)) as pool:
                outputs = list(pool.map(work, workers))
            session.alive_or_stop()
            # Stored only after every worker replied: Ruflo's first memory call blocks its one JS thread for
            # minutes on a cold disk, which would stall the replies still in flight.
            for (agent, _), out in zip(workers, outputs):
                if out is not None:
                    session.tool("memory_store", key=f"{swarm_id}-{agent}", value=out[:RESULT_CHARS],
                                 namespace="hive_swarm", upsert=True)
            results = []
            for agent, role in workers:
                if any(c["agent"] == agent and c["ok"] for c in rec["calls"]):
                    got = session.tool("memory_retrieve", key=f"{swarm_id}-{agent}", namespace="hive_swarm").get("value")
                    if not got:
                        return "failed", f"staging_memory_lost_result: {agent}"
                    results.append(f"{agent} ({role}):\n{got}")
                else:
                    results.append(f"{agent} ({role}): FAILED, no result")
            failed = [c["agent"] for c in rec["calls"] if not c["ok"]]
            if len(failed) == len(workers):
                return "failed", "all_workers_failed"
            answer = execute("lead", "lead", "merge",
                             f"Goal: {goal}\nWorker results:\n" + "\n\n".join(results)
                             + "\nMerge these into one final answer. Say what is missing if a worker failed.", MERGE_TOKENS)
            if answer is None:
                return "failed", "lead_merge_failed"
            rec["answer"] = answer
            return "done", f"workers_failed: {','.join(failed)}" if failed else ""
        finally:
            if swarm_id:
                with contextlib.suppress(Exception):
                    session.tool("swarm_shutdown", swarmId=swarm_id, _cleanup_s=20.0)
            rec["process"]["closed"] = session.close()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_swarm_request(goal: Any, roles: Any) -> None:
    if not isinstance(goal, str) or not goal.strip() or len(goal) > MAX_GOAL_CHARS:
        raise ValueError(f"goal must be 1-{MAX_GOAL_CHARS} characters")
    if (not isinstance(roles, list) or not 1 <= len(roles) <= MAX_WORKERS
            or not all(isinstance(r, str) and r.strip() and len(r) <= MAX_ROLE_CHARS for r in roles)):
        raise ValueError(f"roles must be 1-{MAX_WORKERS} strings of at most {MAX_ROLE_CHARS} characters")


class _Stop(Exception):
    def __init__(self, state: str, reason: str) -> None:
        super().__init__(reason)
        self.state, self.reason = state, reason


class _McpSession:
    """One stdio MCP server inside a sandbox Job Object: timeouts, cancel, and nothing outlives close()."""

    def __init__(self, argv: list[str], env: dict[str, str], cwd: Path, allowed: frozenset[str],
                 cancel: threading.Event, deadline: float) -> None:
        import ctypes

        from scaffold.sandbox import runner as sbx  # lazy: Win32 job objects

        self._sbx, self._allowed, self._cancel, self._deadline = sbx, allowed, cancel, deadline
        self._lock = threading.Lock()
        self._waiting: dict[int, queue.Queue] = {}
        self._next = 0
        self._k = sbx._k32()
        self._job = sbx._create_job(2048, 16)
        self._err = open(cwd / "ruflo_stderr.log", "ab")  # noqa: SIM115 - closed in close()
        self._proc = None
        try:
            self._proc = subprocess.Popen(
                argv, cwd=str(cwd), env=env, shell=False, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._err,
                creationflags=sbx.CREATE_SUSPENDED | sbx.CREATE_NO_WINDOW | sbx.CREATE_NEW_PROCESS_GROUP,
            )
            handle = int(self._proc._handle)  # type: ignore[attr-defined]
            if not self._k.AssignProcessToJobObject(self._job, handle):
                raise _Stop("failed", "ruflo_job_assign_failed")
            ctypes.windll.ntdll.NtResumeProcess(wintypes.HANDLE(handle))
        except BaseException:
            self.close()
            raise
        self.pid = self._proc.pid
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        with contextlib.suppress(OSError, ValueError):
            for line in self._proc.stdout:
                try:
                    msg = json.loads(line)
                    box = self._waiting.get(msg["id"])
                except (ValueError, KeyError, TypeError):
                    continue  # log noise on stdout
                if box is not None:
                    box.put(msg)

    def left(self) -> float:
        return self._deadline - time.monotonic()

    def alive_or_stop(self) -> None:
        if self._cancel.is_set():
            raise _Stop("cancelled", "cancelled_by_user")
        if self.left() <= 0:
            raise _Stop("timeout", "wall_time_exceeded")
        if self._proc.poll() is not None:
            raise _Stop("failed", f"ruflo_process_exited: {self._proc.returncode}")

    def _rpc(self, method: str, params: dict[str, Any], cleanup_s: float | None = None) -> dict[str, Any]:
        """One request. cleanup_s: shutdown calls still go out after a cancel or timeout, with their own bound."""
        if cleanup_s is None:
            self.alive_or_stop()
        with self._lock:
            self._next += 1
            rid = self._next
            box = self._waiting[rid] = queue.Queue()
            payload = json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}) + "\n"
            self._proc.stdin.write(payload.encode("utf-8"))
            self._proc.stdin.flush()
        until = None if cleanup_s is None else time.monotonic() + cleanup_s
        while True:
            try:
                return box.get(timeout=0.05)
            except queue.Empty:
                if until is None:
                    self.alive_or_stop()
                elif time.monotonic() > until or self._proc.poll() is not None:
                    raise _Stop("failed", "ruflo_no_reply") from None

    def initialize(self) -> None:
        self._rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                 "clientInfo": {"name": "hexgenie", "version": "1"}})

    def tool(self, name: str, *, _cleanup_s: float | None = None, **arguments: Any) -> dict[str, Any]:
        if name not in self._allowed:
            raise PermissionError("ruflo_tool_not_in_allowlist")
        reply = self._rpc("tools/call", {"name": name, "arguments": arguments}, _cleanup_s)
        try:
            data = json.loads(reply["result"]["content"][0]["text"])
        except (KeyError, IndexError, TypeError, ValueError):
            return {"success": False, "error": str(reply.get("error") or "bad_reply")[:300]}
        return data if isinstance(data, dict) else {"success": False, "error": "bad_reply"}

    def close(self) -> bool:
        """Kill the whole job. True when it is confirmed empty."""
        if self._job is None:
            return True
        self._k.TerminateJobObject(self._job, 1)
        empty = self._sbx._job_empty(self._job)
        self._k.CloseHandle(self._job)
        self._job = None
        if self._proc is not None:
            with contextlib.suppress(Exception):
                self._proc.wait(5)
            for stream in (self._proc.stdin, self._proc.stdout):
                with contextlib.suppress(OSError, ValueError):
                    stream.close()
        self._err.close()
        return empty


_ALLOW, _ESCALATE, _BLOCK = "ALLOW", "ESCALATE", "BLOCK"
LAYA_DEFAULT_BASE = "http://127.0.0.1:8791"


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


_LAYA_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirectHandler())


_LAYA_EFFECT_KINDS = frozenset({"read", "local_write", "exec", "net_read", "net_write"})
_LAYA_RISK_TIERS = frozenset({0, 1, 2, 3})
_LAYA_DEFAULT_TOOLS = SWARM_TOOLS | frozenset({"status", "swarm_run"})


def make_laya_transport(
    base: str | None = None,
    *,
    timeout_s: float = 1.5,
    min_score: float = 0.6,
    allowed_tools: Iterable[str] | None = None,
) -> Callable[[dict], dict[str, Any]]:
    """Loopback-only transport connecting JevAdvisor to local laya-serve (/v1/systemone).

    Sends only strictly allowlisted non-PII enum metadata (tool name in `allowed_tools`,
    effect_kind, risk_tier) to numeric loopback http://127.0.0.1[:port] or http://[::1][:port].
    Refuses hostnames (including localhost), non-loopback URLs, proxies, and redirects, and maps
    the noul safety score to an advisory verdict (`allow` or `escalate`). Any network/parse/
    validation error raises so JevAdvisor gracefully records `abstain` (never loosening the
    firewall verdict).
    """
    raw_base = (base or os.environ.get("HIVE_LAYA_ROUTE_URL") or LAYA_DEFAULT_BASE).strip().rstrip("/")
    parsed = urllib.parse.urlsplit(raw_base)
    host = parsed.hostname
    if (
        parsed.scheme != "http"
        or host not in ("127.0.0.1", "::1")
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise PermissionError(f"Jev/Laya transport must be numeric loopback http only (127.0.0.1 or [::1]), got {raw_base!r}")
    port = parsed.port or 8791
    if not (1 <= port <= 65535):
        raise PermissionError(f"Jev/Laya port out of range: {port!r}")
    host_wire = "[::1]" if host == "::1" else "127.0.0.1"
    url = f"http://{host_wire}:{port}/v1/systemone"
    bound_timeout = min(max(0.1, float(timeout_s)), JEV_TIMEOUT_CEILING_S)
    threshold = float(min_score)
    tool_allowlist = frozenset(str(t).strip() for t in allowed_tools) if allowed_tools is not None else _LAYA_DEFAULT_TOOLS

    def _transport(proposal: dict) -> dict[str, Any]:
        if not isinstance(proposal, dict):
            raise ValueError("laya_proposal_not_dict")
        tool = str(proposal.get("tool") or "").strip()
        if tool not in tool_allowlist or not _TOOL_RE.fullmatch(tool):
            raise ValueError("laya_tool_not_allowlisted")
        effect = str(proposal.get("effect_kind") or "local_write").strip()
        if effect not in _LAYA_EFFECT_KINDS:
            raise ValueError("laya_invalid_effect_kind")
        raw_risk = proposal.get("risk_tier", 1)
        if type(raw_risk) is not int or raw_risk not in _LAYA_RISK_TIERS:
            raise ValueError("laya_invalid_risk_tier")
        payload = {
            "state": f"tool={tool} effect={effect} risk_tier={raw_risk}",
            "questions": {
                "safe": {
                    "type": "noul",
                    "instructions": "Is this bounded local tool call safe to run under owner policy?",
                }
            },
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with _LAYA_NO_PROXY_OPENER.open(req, timeout=bound_timeout) as resp:
            doc = json.loads(resp.read(64 * 1024).decode("utf-8"))
        score = float(doc["answers"]["safe"]["noul"])
        if not (0.0 <= score <= 1.0):
            raise ValueError("laya_score_out_of_range")
        return {
            "advisory": "allow" if score >= threshold else "escalate",
            "score": round(score, 4),
            "threshold": threshold,
            "source": "laya",
        }

    return _transport


class JevAdvisor:
    """Advisory-only second opinion. It can ask for a tighter verdict; it can never loosen one."""

    def __init__(self, *, timeout_s: float = 1.5, transport_fn: Callable[[dict], Any] | None = None) -> None:
        t = float(timeout_s)
        self.timeout_s = min(t, JEV_TIMEOUT_CEILING_S) if t > 0 else 0.0  # also catches NaN
        self._transport = transport_fn

    @staticmethod
    def _abstain(reason: str) -> dict[str, Any]:
        return {"advisory": "abstain", "available": False, "can_override_gate": False, "reason": reason}

    def advise(self, proposal: dict) -> dict[str, Any]:
        if self._transport is None:
            return self._abstain("jev_transport_missing")
        box: dict[str, Any] = {}

        def work() -> None:
            try:
                box["value"] = self._transport(proposal)
            except Exception as exc:  # noqa: BLE001 - any transport failure fails closed
                box["error"] = type(exc).__name__

        th = threading.Thread(target=work, daemon=True)
        th.start()
        th.join(self.timeout_s)
        if th.is_alive():
            return self._abstain("jev_timeout")
        if "error" in box:
            return self._abstain(f"jev_error:{box['error']}")
        val = box.get("value")
        if not isinstance(val, dict) or not isinstance(val.get("advisory"), str):
            return self._abstain("jev_bad_response")
        return {**val, "advisory": val["advisory"].strip().lower(), "available": True, "can_override_gate": False}

    @staticmethod
    def apply_advisory(firewall_verdict: str, advice: dict) -> str:
        """Monotonic: BLOCK and ESCALATE never change; ALLOW may tighten to ESCALATE; unknown verdicts become BLOCK."""
        v = firewall_verdict.strip().upper() if isinstance(firewall_verdict, str) else ""
        if v in (_BLOCK, _ESCALATE):
            return v
        if v != _ALLOW:
            return _BLOCK
        adv = advice.get("advisory") if isinstance(advice, dict) else None
        if isinstance(adv, str) and adv.strip().lower() in ("escalate", "block"):
            return _ESCALATE
        return _ALLOW
