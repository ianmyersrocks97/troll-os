"""V4 unified ExecutionEngine: one dispatcher over host, docker and speculative gcpu runners.

Charter §12 annotations:
- Fallback: each tool's declared chain is tried in order (default gcpu -> docker -> host).
- TDR guard: a gcpu launch must carry a timeout under 2.0 s; the engine re-checks it at launch even if the
  registry was bypassed, and an overrun falls back to the next runner.
- VRAM watermark: before any gcpu launch (or a requires_gpu tool with no gcpu stage), free VRAM must be an
  exact integer >= max(2048 MiB, tool floor); unknown/non-int readings count as below the watermark.
- Speculative-only boundary: gcpu output goes to a scratch file with admitted=False. Only `admit()` can issue
  an admitted frozen RunResult carrying a private unforgeable `_admit_token`, and only after a verifier
  registered in `ExecutionEngine.__init__` (host/docker) AND an Ed25519 signature verified against the
  engine's pinned `public_key` over `b"hive-admit-v1\\0" + tool_id + b"\\0" + digest` both pass.
  `ScratchAdmission.put` refuses anything without a valid `_admit_token`.
- No shell: every process is an argv list with shell=False and a scrubbed positive-allowlist env;
  `{arg:x}` fills one argv element, refuses leading '-' and URI schemes, and confines path/out/*_path args.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import weakref
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from .tools_registry import (
    ENTRYPOINT_PREFIX,
    GCPU_TIMEOUT_CEILING_S,
    VALID_DATA_CLASSES,
    ConfigError,
    PolicyGate,
    StopLatch,
    Tool,
    ToolRegistry,
    check_policy,
)

HANDSFREE_LEVEL = "H0"  # executor only; no voice path
DATA_CLASS_MAX = "P1"   # local tool inputs/outputs; no network (docker runs with --network=none)

MAX_OUTPUT_BYTES = 4 * 1024 * 1024
_ADMIT_DOMAIN = b"hive-admit-v1\x00"
_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
_SAFE_ENV_KEYS = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "WINDIR", "PATHEXT")


class BackendUnavailable(RuntimeError):
    """The runner is not present on this machine (no docker, no GPU process, missing binary)."""


@dataclass(frozen=True)
class Outcome:
    returncode: int
    output: bytes


Backend = Callable[[Tool, dict, float, Path], Outcome]
VerifierFn = Callable[[bytes], bool]


# ---- unforgeable admission token registry (issued ONLY by ExecutionEngine.admit) -------------------
class _AdmitToken:
    __slots__ = ("__weakref__",)


_ADMIT_REGISTRY: weakref.WeakKeyDictionary[_AdmitToken, tuple[str, str, Path]] = weakref.WeakKeyDictionary()


def _issue_admit_token(tool_id: str, digest: str, scratch_path: Path) -> _AdmitToken:
    tok = _AdmitToken()
    _ADMIT_REGISTRY[tok] = (tool_id, digest, scratch_path.resolve())
    return tok


def _verify_admit_token(token: object | None, tool_id: str, digest: str | None, scratch_path: Path | None) -> bool:
    if not isinstance(token, _AdmitToken) or digest is None or scratch_path is None:
        return False
    bound = _ADMIT_REGISTRY.get(token)
    if bound is None:
        return False
    return bound == (tool_id, digest, scratch_path.resolve())


def admit_payload(tool_id: str, digest: str) -> bytes:
    """Domain-separated Ed25519 payload for speculative scratch admission."""
    return _ADMIT_DOMAIN + tool_id.encode("utf-8") + b"\x00" + digest.encode("ascii")


def sign_admit(key: Ed25519PrivateKey, tool_id: str, digest: str) -> bytes:
    """Sign a speculative result digest for `ExecutionEngine.admit()`."""
    return key.sign(admit_payload(tool_id, digest))


@dataclass(frozen=True)
class RunResult:
    tool_id: str
    ok: bool
    runner: str | None
    returncode: int | None = None
    output: bytes = b""
    digest: str | None = None
    speculative: bool = False
    admitted: bool = False
    scratch_path: Path | None = None
    attempts: tuple[dict, ...] = ()
    why: str = ""
    _admit_token: object | None = field(default=None, repr=False, compare=False)

    def public(self) -> dict:
        text = self.output[:4096].decode("utf-8", "replace")
        return {
            "tool": self.tool_id,
            "ok": self.ok,
            "runner": self.runner,
            "returncode": self.returncode,
            "speculative": self.speculative,
            "admitted": self.admitted,
            "digest": self.digest,
            "attempts": list(self.attempts),
            "why": self.why,
            "output": text,
        }


# ---- env scrub + argv expansion -------------------------------------------------------------------
def _scrub_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Minimal positive-allowlist subprocess env so MCP tokens and API keys never leak to children."""
    env = {k: os.environ[k] for k in _SAFE_ENV_KEYS if k in os.environ}
    env["PYTHONUTF8"] = "1"
    if extra:
        env.update(extra)
    return env


def _is_path_arg(name: str) -> bool:
    return name in ("path", "out") or name.endswith("_path")


def expand_argv(
    tool: Tool,
    args: dict,
    *,
    cwd: Path,
    python: str = sys.executable,
    relative_to_cwd: bool = False,
) -> list[str]:
    out = []
    root = Path(cwd).resolve()
    for item in tool.command.argv or []:
        if item == "{python}":
            out.append(python)
        elif item.startswith("{arg:") and item.endswith("}"):
            name = item[5:-1]
            if name not in args:
                raise ConfigError(f"the tool '{tool.id}' needs the argument '{name}'")
            value = str(args[name])
            if "\x00" in value:
                raise ConfigError(f"the argument '{name}' contains a NUL byte")
            if value.startswith("-"):
                raise ConfigError(f"the argument '{name}' may not start with '-'")
            if _SCHEME_RE.match(value):
                raise ConfigError(f"the argument '{name}' may not contain a scheme prefix")
            if _is_path_arg(name):
                confined = _inside(root, value)
                value = confined.relative_to(root).as_posix() if relative_to_cwd else str(confined)
            out.append(value)
        else:
            out.append(item)
    return out


def _proc(argv: list[str], timeout: float, cwd: Path, extra_env: dict[str, str] | None = None) -> Outcome:
    if os.name == "nt":
        # A2: Win32 Job Object (KILL_ON_JOB_CLOSE) + scrubbed env + path/symlink confinement.
        from scaffold.sandbox.runner import SandboxPolicy, run_sandboxed

        env_extra = {"PYTHONUTF8": "1", **(extra_env or {})}
        res = run_sandboxed(argv, SandboxPolicy(workspace=Path(cwd), timeout_s=timeout,
                                                max_output_bytes=MAX_OUTPUT_BYTES, env_extra=env_extra), cwd=cwd)
        if res.timed_out:
            raise subprocess.TimeoutExpired(argv, timeout)
        if res.refused:
            if res.rule_id == "sandbox.spawn_failed":
                raise BackendUnavailable(f"'{Path(argv[0]).name}' is not installed")
            if res.rule_id == "sandbox.bad_argv":
                raise ConfigError(res.why_plain)
            raise PermissionError(f"{res.rule_id}: {res.why_plain}")
        return Outcome(res.returncode, (res.stdout + res.stderr).encode("utf-8")[:MAX_OUTPUT_BYTES])
    try:  # POSIX (Debian 13): no Job Objects; scrubbed env + argv-only, no shell
        p = subprocess.run(
            argv,
            shell=False,
            capture_output=True,
            timeout=timeout,
            cwd=cwd,
            env=_scrub_env(extra_env),
            stdin=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        raise BackendUnavailable(f"'{Path(argv[0]).name}' is not installed") from None
    return Outcome(p.returncode, (p.stdout + p.stderr)[:MAX_OUTPUT_BYTES])


# ---- default backends ------------------------------------------------------------------------------
def host_backend(tool: Tool, args: dict, timeout: float, cwd: Path) -> Outcome:
    if tool.command.entrypoint:
        mod_name, fn_name = tool.command.entrypoint.split(":")
        if not mod_name.startswith(ENTRYPOINT_PREFIX):
            raise ConfigError("entrypoints must live in the scaffold tree")
        fn = getattr(importlib.import_module(mod_name), fn_name)
        value = fn(root=cwd, **args)
        return Outcome(0, json.dumps(value, sort_keys=True).encode())
    return _proc(expand_argv(tool, args, cwd=cwd), timeout, cwd)


def docker_backend(tool: Tool, args: dict, timeout: float, cwd: Path) -> Outcome:
    exe = shutil.which("docker")
    if exe is None:
        raise BackendUnavailable("docker is not installed")
    inner = expand_argv(tool, args, cwd=cwd, python="python", relative_to_cwd=True)
    argv = [
        exe, "run", "--rm", "--network=none", "--read-only", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "-v", f"{cwd}:/work", "-w", "/work",
        tool.command.image, *inner,
    ]
    return _proc(argv, timeout, cwd)


def gcpu_backend(tool: Tool, args: dict, timeout: float, cwd: Path) -> Outcome:
    # The process itself is killed at `timeout`; the engine's thread deadline is the second guard.
    return _proc(expand_argv(tool, args, cwd=cwd), timeout, cwd, extra_env={"HIVE_GCPU": "1"})


def nvidia_free_vram_mib(*, device_index: int | None = None) -> int | None:
    exe = shutil.which("nvidia-smi")
    if exe is None:
        return None
    try:
        p = subprocess.run(
            [exe, "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            shell=False,
            capture_output=True,
            text=True,
            timeout=5,
            env=_scrub_env(),
            stdin=subprocess.DEVNULL,
        )
        values = [int(x) for x in p.stdout.split()]
        if not values:
            return None
        if device_index is not None:
            return values[device_index] if 0 <= device_index < len(values) else None
        return min(values)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


# ---- engine ----------------------------------------------------------------------------------------
class ExecutionEngine:
    def __init__(
        self,
        registry: ToolRegistry,
        *,
        backends: dict[str, Backend] | None = None,
        vram_probe: Callable[[], int | None] = nvidia_free_vram_mib,
        scratch_dir: str | Path | None = None,
        cwd: str | Path | None = None,
        public_key: Ed25519PublicKey | None = None,
        verifiers: dict[str, tuple[str, VerifierFn]] | None = None,
        policy_gate: PolicyGate | None = None,
        is_stopped: StopLatch | None = None,
    ):
        if public_key is not None and not isinstance(public_key, Ed25519PublicKey):
            raise ConfigError("public_key must be an Ed25519PublicKey")
        reg_verifiers: dict[str, tuple[str, VerifierFn]] = {}
        for name, spec in (verifiers or {}).items():
            if not (isinstance(spec, tuple) and len(spec) == 2 and spec[0] in ("host", "docker") and callable(spec[1])):
                raise ConfigError(f"verifier '{name}' must be ('host' | 'docker', callable)")
            reg_verifiers[name] = spec

        self.registry = registry
        self.backends = {"host": host_backend, "docker": docker_backend, "gcpu": gcpu_backend, **(backends or {})}
        self._custom_host_backend = bool(backends and "host" in backends)
        self.vram_probe = vram_probe
        self.scratch_dir = Path(scratch_dir or tempfile.mkdtemp(prefix="hive-gcpu-scratch-"))
        self.cwd = Path(cwd or os.getcwd()).resolve()
        self.public_key = public_key
        self._verifiers = reg_verifiers
        self.policy_gate = policy_gate
        self.is_stopped = is_stopped

    def _vram_ok(self, tool: Tool) -> tuple[bool, str]:
        try:
            free = self.vram_probe()
        except Exception:  # noqa: BLE001
            free = None
        if type(free) is not int:
            return False, "free VRAM is unknown, so the GPU launch was declined"
        if free < tool.vram_floor_mib:
            return False, f"only {free} MiB VRAM free, {tool.vram_floor_mib} MiB needed"
        return True, f"{free} MiB VRAM free"

    def _gcpu_call(self, tool: Tool, args: dict, timeout: float) -> Outcome:
        box: dict[str, Any] = {}

        def work():
            try:
                box["out"] = self.backends["gcpu"](tool, args, timeout, self.cwd)
            except BaseException as e:  # noqa: BLE001 - re-raised on the caller thread
                box["err"] = e

        # ponytail: a Python thread cannot be killed; the default gcpu backend kills its own process at
        # `timeout`. A custom backend that ignores `timeout` leaks a daemon thread, never a wrong result.
        t = threading.Thread(target=work, daemon=True, name=f"gcpu-{tool.id}")
        t.start()
        t.join(timeout)
        if t.is_alive():
            raise subprocess.TimeoutExpired(tool.id, timeout)
        if "err" in box:
            raise box["err"]
        return box["out"]

    def _run_backend(self, runner: str, tool: Tool, args: dict, timeout: float) -> Outcome:
        if runner == "gcpu":
            return self._gcpu_call(tool, args, timeout)
        if (
            runner == "host"
            and not self._custom_host_backend
            and tool.command.entrypoint == "scaffold.v4_forge.execution_engine:vram_probe_tool"
            and "vram_probe" not in args
        ):
            value = vram_probe_tool(root=self.cwd, vram_probe=self.vram_probe)
            return Outcome(0, json.dumps(value, sort_keys=True).encode())
        return self.backends[runner](tool, args, timeout, self.cwd)

    def run(self, tool_id: str, args: dict | None = None) -> RunResult:
        tool = self.registry.get(tool_id)
        args = dict(args or {})

        # Defense-in-depth validation of policy metadata even if registry validation was bypassed.
        if (
            type(tool.risk_tier) is not int
            or not (0 <= tool.risk_tier <= 3)
            or tool.data_class_max not in VALID_DATA_CLASSES
            or type(tool.reversible) is not bool
        ):
            raise ConfigError(f"tool '{tool.id}' has invalid policy metadata")

        targets = [str(v) for k, v in args.items() if _is_path_arg(k)]
        allowed, policy_why = check_policy(
            "tool.run",
            {
                "tool_id": tool.id,
                "runner": tool.runner,
                "risk_tier": tool.risk_tier,
                "data_class_max": tool.data_class_max,
                "reversible": tool.reversible,
                "targets": targets,
            },
            policy_gate=self.policy_gate,
            is_stopped=self.is_stopped,
        )
        if not allowed:
            return RunResult(
                tool_id=tool.id,
                ok=False,
                runner=None,
                attempts=({"runner": "policy", "outcome": "blocked", "why": policy_why},),
                why=policy_why,
            )

        attempts: list[dict] = []
        for runner in tool.chain:
            # gcpu always checks; a gcpu tool's docker/host fallbacks are its CPU path and don't.
            if runner == "gcpu" or (tool.requires_gpu and "gcpu" not in tool.chain):
                ok, why = self._vram_ok(tool)
                if not ok:
                    attempts.append({"runner": runner, "outcome": "declined", "why": why})
                    continue
            if runner == "gcpu":
                timeout = tool.gcpu_timeout_s
                if timeout is None or not 0 < timeout < GCPU_TIMEOUT_CEILING_S:
                    attempts.append({
                        "runner": runner,
                        "outcome": "refused",
                        "why": f"gcpu timeout must be under {GCPU_TIMEOUT_CEILING_S} s",
                    })
                    continue
            else:
                timeout = tool.timeout_s
            try:
                out = self._run_backend(runner, tool, args, timeout)
            except BackendUnavailable as e:
                attempts.append({"runner": runner, "outcome": "unavailable", "why": str(e)})
                continue
            except subprocess.TimeoutExpired:
                attempts.append({"runner": runner, "outcome": "timeout", "why": f"did not finish in {timeout} s"})
                continue
            except ConfigError:
                raise
            except Exception as e:  # noqa: BLE001 - a crashed runner is a fallback reason, not a crash of HIVE
                attempts.append({"runner": runner, "outcome": "error", "why": type(e).__name__})
                if runner == "host" and runner == tool.chain[-1]:
                    return RunResult(
                        tool_id=tool.id,
                        ok=False,
                        runner=None,
                        attempts=tuple(attempts),
                        why=f"the tool failed on the host ({type(e).__name__})",
                    )
                continue

            attempts.append({"runner": runner, "outcome": "ran", "why": f"exit {out.returncode}"})
            digest = hashlib.sha256(out.output).hexdigest()
            ok_run = out.returncode == 0
            if runner == "gcpu":
                # Speculative: scratch only. Never admitted here, whatever the exit code says.
                self.scratch_dir.mkdir(parents=True, exist_ok=True)
                scratch_path = self.scratch_dir / f"{tool.id}-{digest[:16]}.spec"
                scratch_path.write_bytes(out.output)
                return RunResult(
                    tool_id=tool.id,
                    ok=ok_run,
                    runner=runner,
                    returncode=out.returncode,
                    output=out.output,
                    digest=digest,
                    speculative=True,
                    admitted=False,
                    scratch_path=scratch_path,
                    attempts=tuple(attempts),
                    why="speculative result in scratch; needs independent verification before ScratchAdmission",
                )
            return RunResult(
                tool_id=tool.id,
                ok=ok_run,
                runner=runner,
                returncode=out.returncode,
                output=out.output,
                digest=digest,
                speculative=False,
                admitted=ok_run,
                scratch_path=None,
                attempts=tuple(attempts),
                why="ran" if ok_run else f"the tool exited with code {out.returncode}",
            )

        why = "no runner could take this tool: " + "; ".join(f"{a['runner']} {a['outcome']}" for a in attempts)
        return RunResult(tool_id=tool.id, ok=False, runner=None, attempts=tuple(attempts), why=why)

    def admit(
        self,
        res: RunResult,
        *,
        signature: bytes,
        verifier_name: str | None = None,
    ) -> tuple[bool, str, RunResult | None]:
        """Promote a speculative gcpu result using a pinned key and a registered host/docker verifier.

        Returns `(ok, message, admitted_result)`. The input `res` is frozen and never mutated.
        """
        tool_meta = self.registry.tools.get(res.tool_id)
        allowed, policy_why = check_policy(
            "scratch.admit",
            {
                "tool_id": res.tool_id,
                "digest": res.digest,
                "risk_tier": tool_meta.risk_tier if tool_meta else 2,
                "data_class_max": tool_meta.data_class_max if tool_meta else "P0",
                "reversible": tool_meta.reversible if tool_meta else False,
                "targets": [str(res.scratch_path)] if res.scratch_path else [],
            },
            policy_gate=self.policy_gate,
            is_stopped=self.is_stopped,
        )
        if not allowed:
            return False, policy_why, None
        if not res.speculative or res.scratch_path is None or res.digest is None:
            return False, "only speculative gcpu results go through admission", None
        vkey = verifier_name if verifier_name is not None else res.tool_id
        spec = self._verifiers.get(vkey)
        if spec is None:
            return False, f"no trusted verifier is registered for '{vkey}'", None
        verifier_runner, verifier = spec
        if verifier_runner not in ("host", "docker"):
            return False, "the verifier must run independently on the host or in docker, never on gcpu", None
        if not isinstance(self.public_key, Ed25519PublicKey):
            return False, "no trusted Ed25519 public key is pinned on the engine", None
        if not isinstance(signature, bytes):
            return False, "an Ed25519 signature is required", None
        try:
            data = res.scratch_path.read_bytes()
        except OSError:
            return False, "the scratch result is missing", None
        digest = hashlib.sha256(data).hexdigest()
        if digest != res.digest:
            return False, "the scratch result changed after the run", None
        try:
            verified = verifier(data) is True
        except Exception:  # noqa: BLE001
            verified = False
        if not verified:
            return False, "the independent verifier did not confirm the result", None
        try:
            self.public_key.verify(signature, admit_payload(res.tool_id, digest))
        except InvalidSignature:
            return False, "the Ed25519 signature does not match the result", None
        token = _issue_admit_token(res.tool_id, digest, res.scratch_path)
        admitted_res = replace(res, admitted=True, _admit_token=token)
        return True, "verified and signed; admitted", admitted_res


class ScratchAdmission:
    """Content-addressed admission sink for speculative scratch results.

    Accepts ONLY frozen RunResult instances carrying an unforgeable `_admit_token` issued by
    `ExecutionEngine.admit()`. Manually setting `admitted=True` is refused.
    """

    def __init__(
        self,
        root: str | Path,
        *,
        policy_gate: PolicyGate | None = None,
        is_stopped: StopLatch | None = None,
    ):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.policy_gate = policy_gate
        self.is_stopped = is_stopped

    def put(self, res: RunResult) -> Path:
        allowed, policy_why = check_policy(
            "scratch.put",
            {
                "tool_id": getattr(res, "tool_id", ""),
                "digest": getattr(res, "digest", None),
                "risk_tier": 1,
                "data_class_max": "P1",
                "reversible": False,
                "targets": [str(self.root / f"{res.digest}.bin")] if getattr(res, "digest", None) else [],
            },
            policy_gate=self.policy_gate,
            is_stopped=self.is_stopped,
        )
        if not allowed:
            raise PermissionError(policy_why)
        if not isinstance(res, RunResult) or not res.admitted or not res.speculative or res.scratch_path is None:
            raise PermissionError(f"'{getattr(res, 'tool_id', '?')}' result is not admitted to ScratchAdmission")
        if not _verify_admit_token(res._admit_token, res.tool_id, res.digest, res.scratch_path):
            raise PermissionError(f"'{res.tool_id}' result does not carry a valid admission token from admit()")
        data = res.scratch_path.read_bytes()
        if hashlib.sha256(data).hexdigest() != res.digest:
            raise PermissionError("the result changed after admission")
        path = self.root / f"{res.digest}.bin"
        if not path.exists():
            path.write_bytes(data)
        return path


# ---- built-in host entrypoints (each receives root= and is confined to it) ------------------------
def _inside(root: Path, path: str) -> Path:
    p = (Path(root) / path).resolve()
    if not p.is_relative_to(Path(root).resolve()):
        raise ConfigError("that path is outside the working folder")
    return p


def file_digest(*, root: Path, path: str) -> dict:
    p = _inside(root, path)
    return {"path": path, "bytes": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}


def file_list(*, root: Path, path: str = ".") -> dict:
    p = _inside(root, path)
    entries = sorted(p.iterdir())[:500]
    return {
        "path": path,
        "entries": [
            {"name": e.name, "kind": "dir" if e.is_dir() else "file", "bytes": e.stat().st_size if e.is_file() else None}
            for e in entries
        ],
    }


def image_info(*, root: Path, path: str) -> dict:
    from PIL import Image
    with Image.open(_inside(root, path)) as im:
        return {"path": path, "width": im.width, "height": im.height, "mode": im.mode}


def vram_probe_tool(*, root: Path, vram_probe: Callable[[], int | None] | None = None) -> dict:
    probe = vram_probe or nvidia_free_vram_mib
    try:
        free = probe()
    except Exception:  # noqa: BLE001
        free = None
    return {"free_vram_mib": free if type(free) is int else None}


def selftest(*, root: Path) -> dict:
    reg = ToolRegistry()
    return {"ok": True, "revision": reg.revision, "tools": len(reg.tools), "runners": ["host", "docker", "gcpu"]}


# ---- process entry for gcpu/docker/host argv tools (CPU reference implementations) ---------------
def _embed(text: str, dim: int = 64) -> list[float]:
    import numpy as np
    v = np.zeros(dim)
    for tok in text.lower().split():
        h = int.from_bytes(hashlib.sha256(tok.encode()).digest()[:8], "little")
        v[h % dim] += 1.0 if h >> 63 else -1.0
    n = float(np.linalg.norm(v))
    return [round(float(x / n), 6) if n else 0.0 for x in v]


def _cli(argv: list[str]) -> int:
    if argv[:1] == ["embed"] and len(argv) == 2:
        print(json.dumps({"dim": 64, "vector": _embed(argv[1])}))
        return 0
    if argv[:1] == ["upscale"] and len(argv) == 3:
        from PIL import Image
        with Image.open(argv[1]) as im:
            im.resize((im.width * 2, im.height * 2), Image.Resampling.LANCZOS).save(argv[2])
        print(json.dumps({"out": argv[2]}))
        return 0
    print("usage: embed TEXT | upscale IN OUT", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(_cli(sys.argv[1:]))
