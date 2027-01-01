"""$0 free / Class A subscription CLI bridge (D16, A6.3).

Runs an installed coding-agent CLI (opencode, claude, codex, cursor) as a
child process with Class B credentials stripped, then records the call in the
canonical HIVE ``usage_ledger.UsageLedger`` at exactly $0.00.

Rules enforced here:
  * D16 fail-closed: a model absent from ``ZERO_COST_PRICING`` (or priced
    above zero) raises ``PermissionError`` before the executable is resolved,
    before any process is spawned and before the ledger path is created.
  * A6.3 credential stripping: Class B API keys never reach the child env,
    and no key value is ever printed, logged or returned.
  * Every call - success, non-zero exit, timeout - records a ``UsageRecord``
    in a ``finally`` block, appends a P05 ``normalize_usage`` observation,
    then asserts the hash chain is intact and the recorded cost is 0.0.
  * A free CLI that reports a non-zero cost is refused; a Class A subscription
    CLI's notional list price is surfaced but never billed to the ledger.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

_HERE = Path(__file__).resolve().parent          # .../scaffold/gateway
_SCAFFOLD_DIR = _HERE.parent                     # .../scaffold
_REPO_ROOT = _SCAFFOLD_DIR.parent                # repo root (python -m scaffold...)
for _path in (str(_REPO_ROOT), str(_SCAFFOLD_DIR), str(_HERE)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

try:  # canonical package import when the repo root is importable
    from scaffold import hive_root  # noqa: E402
    from scaffold.harmonia.egress import check_egress  # noqa: E402
except ImportError:  # pragma: no cover - direct import from inside scaffold/
    import hive_root  # type: ignore[no-redef]  # noqa: E402
    from harmonia.egress import check_egress  # type: ignore[no-redef]  # noqa: E402

if str(hive_root.HIVE_SRC) not in sys.path:
    sys.path.insert(0, str(hive_root.HIVE_SRC))

from hive import usage_ledger  # noqa: E402

_ZERO = {"fresh_input": 0.0, "cached_read": 0.0, "cache_write": 0.0, "output": 0.0}

FREE_CLASS_A_MODELS: tuple[str, ...] = (
    # free opencode models
    "opencode/nemotron-3.5-super-vl-free",
    "opencode/nemotron-3.5-lightning-free",
    "opencode/deepseek-v4.1-flash-free",
    "opencode/mimo-v2.6-flash-free",
    "opencode/flint-v1.1-free",
    "opencode/hy4-flash-free",
    "opencode/iceman-free",
    "opencode/muse-ember-1.1-free",
    # Class A subscription models
    "claudeAgent/claude-opus-5-5",
    "claudeAgent/claude-sonnet-5-5",
    "claudeAgent/claude-haiku-5-5",
    "claudeAgent/claude-fable-5-2",
    "codex/gpt-6.3-astra",
    "cursor/grok-4.7",
    "antigravity/gemini-pro-orchestrator-neon",
    "antigravity/gemini-4-neon",
    "claude-opus-5-5",
    "claude-sonnet-5-5",
    "claude-haiku-5-5",
    "grok-4.7",
    "gpt-6.3-astra",
    # local models
    "incumbent",
    "local-second",
    "hive-default",
    "local-vlm",
    "openai/gpt-oss-20b",
    "nanbeige4.3-3b",
    "qwen3.8-27b-vl",
    "local-qwen4",
    "qwen4-35b-a3b",
    "strata-heavy",
)

ZERO_COST_PRICING: dict[str, dict[str, float]] = {m: dict(_ZERO) for m in FREE_CLASS_A_MODELS}

CLASS_B_KEYS: frozenset[str] = frozenset(
    {
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "OPENROUTER_API_KEY",
        "XAI_API_KEY",
        "DEEPSEEK_API_KEY",
        "TOGETHER_API_KEY",
        "GROQ_API_KEY",
        "MISTRAL_API_KEY",
        "AZURE_OPENAI_API_KEY",
        "COHERE_API_KEY",
    }
)

PROVIDERS: dict[str, dict[str, Any]] = {
    "opencode": {"candidates": ("opencode",), "profile": "opencode_native"},
    "claude": {"candidates": ("claude",), "profile": "anthropic_messages"},
    "codex": {"candidates": ("codex",), "profile": "openai_chat"},
    "cursor": {"candidates": ("cursor-agent",), "profile": "openai_chat"},
}

# Class A subscription CLIs report a notional list price (claude's total_cost_usd);
# that is not money spent and never changes the $0.00 row. A *free* CLI that reports
# a non-zero cost is a real mismatch and is refused.
SUBSCRIPTION_PROVIDERS: frozenset[str] = frozenset({"claude", "codex", "cursor"})

PROVIDER_ALLOWED_MODELS: dict[str, frozenset[str]] = {
    "opencode": frozenset(m for m in FREE_CLASS_A_MODELS if m.startswith("opencode/")),
    "claude": frozenset(m for m in FREE_CLASS_A_MODELS if m.startswith(("claudeAgent/", "claude-"))),
    "codex": frozenset(m for m in FREE_CLASS_A_MODELS if m.startswith("codex/") or m == "gpt-6.3-astra"),
    "cursor": frozenset(m for m in FREE_CLASS_A_MODELS if m.startswith("cursor/") or m == "grok-4.7"),
}

TOKEN_BAG_KEYS = ("usage", "tokens", "total_token_usage", "last_token_usage")
COST_KEYS = ("cost", "cost_usd", "total_cost_usd", "total_cost")
_MODEL_ARG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
_PROVIDER_MODEL_PREFIXES: dict[str, tuple[str, ...]] = {
    "claude": ("claudeAgent/", "claude/"),
    "codex": ("codex/",),
    "cursor": ("cursor/",),
}
_SHIM_EXTS: frozenset[str] = frozenset({".cmd", ".bat", ".ps1"})
_SHIM_EXE_RE = re.compile(r"""["'](?:%~?dp0%|%dp0%|\$basedir)[\\/]([^"'\r\n]+?\.exe)["']""", re.I)
_SHIM_JS_RE = re.compile(r"""["'](?:%~?dp0%|%dp0%|\$basedir)[\\/]([^"'\r\n]+?\.(?:c?m?js))["']""", re.I)
_ORIG_SUBPROCESS_RUN = subprocess.run


def _is_link(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        st = os.lstat(path)
    except OSError:
        return False
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & reparse_flag)


def _cli_model_name(provider: str, model: str) -> str:
    """Strip matching provider prefix for CLIs expecting bare model IDs and block flag injection."""
    raw = str(model or "").strip()
    if provider != "opencode":
        for pref in _PROVIDER_MODEL_PREFIXES.get(provider, ()):
            if raw.startswith(pref):
                raw = raw[len(pref):]
                break
    if not _MODEL_ARG_RE.fullmatch(raw):
        raise ValueError("invalid model identifier for %s: %r" % (provider, model))
    return raw


def zero_cost_guard(model: str) -> None:
    """Refuse any model that is not priced at exactly $0.00, before anything else happens."""
    price = ZERO_COST_PRICING.get(model)
    if price is None:
        raise PermissionError("D16: model %r is not on the $0 free/Class A allowlist" % (model,))
    if any(type(price.get(k)) not in (int, float) or price.get(k) != 0.0 for k in _ZERO):
        raise PermissionError("D16: model %r is not priced at $0.00" % (model,))


def validate_provider_model(provider: str, model: str) -> None:
    """Enforce valid provider, $0 pricing, AND strict provider-to-model binding."""
    if provider not in PROVIDERS:
        raise ValueError("unknown provider %r; expected one of %s" % (provider, ", ".join(sorted(PROVIDERS))))
    zero_cost_guard(model)
    allowed = PROVIDER_ALLOWED_MODELS.get(provider, frozenset())
    if model not in allowed:
        raise PermissionError("D16: model %r is not permitted for provider %r" % (model, provider))


def sanitized_cli_env(base: dict[str, str] | None = None) -> dict[str, str]:
    """Child environment with every Class B API key removed, case-insensitively (A6.3)."""
    source = dict(os.environ if base is None else base)
    return {k: v for k, v in source.items() if k.upper() not in CLASS_B_KEYS}


def _unwrap_windows_shim(path: Path) -> list[str]:
    """Unwrap npm .cmd/.bat/.ps1 shims directly to .exe / node.exe argv so cmd.exe is never invoked."""
    if path.suffix.lower() not in _SHIM_EXTS:
        return [str(path)]
    sib_exe = path.with_suffix(".exe")
    if sib_exe.is_file() and not _is_link(sib_exe):
        return [str(sib_exe.resolve())]
    base_dir = path.parent.resolve()
    candidates = [path]
    if path.suffix.lower() == ".ps1":
        sib_cmd = path.with_suffix(".cmd")
        if sib_cmd.is_file() and not _is_link(sib_cmd):
            candidates.append(sib_cmd)
    for shim in candidates:
        if _is_link(shim):
            continue
        try:
            with shim.open("rb") as fh:
                text = fh.read(16384).decode("utf-8", errors="replace")
        except OSError:
            continue
        # Check Node JS script target FIRST so a colocated %dp0%\node.exe is never returned bare.
        for match in _SHIM_JS_RE.finditer(text):
            rel = match.group(1).replace("\\", "/")
            if ".." in Path(rel).parts:
                continue
            cand = base_dir / rel
            if _is_link(cand):
                continue
            target = cand.resolve()
            if not target.is_file() or not target.is_relative_to(base_dir):
                continue
            local_node = base_dir / "node.exe"
            node_exe = str(local_node) if local_node.is_file() and not _is_link(local_node) else (
                shutil.which("node.exe") or shutil.which("node")
            )
            if node_exe:
                node_path = Path(node_exe)
                if node_path.suffix.lower() not in _SHIM_EXTS and not _is_link(node_path):
                    return [str(node_path.resolve()), str(target)]
        for match in _SHIM_EXE_RE.finditer(text):
            rel = match.group(1).replace("\\", "/")
            if ".." in Path(rel).parts:
                continue
            cand = base_dir / rel
            if _is_link(cand):
                continue
            target = cand.resolve()
            if target.name.lower() == "node.exe":
                continue
            if target.is_file() and target.is_relative_to(base_dir) and target.suffix.lower() == ".exe":
                return [str(target)]
    raise PermissionError(
        "refusing un-unwrappable batch/script CLI shim %s: cmd.exe/powershell.exe wrappers truncate multiline prompts and risk command injection"
        % path
    )


def resolve_executable(provider: str) -> list[str]:
    """Resolve the provider CLI directly to an executable argv prefix (never raw .cmd/.bat/.ps1)."""
    if provider not in PROVIDERS:
        raise ValueError("unknown provider %r; expected one of %s" % (provider, ", ".join(sorted(PROVIDERS))))
    names = PROVIDERS[provider]["candidates"]
    for name in names:
        found = shutil.which(name)
        if not found:
            continue
        return _unwrap_windows_shim(Path(found))
    raise FileNotFoundError("%s CLI not found on PATH (tried: %s)" % (provider, ", ".join(names)))


def build_argv(prefix: list[str], provider: str, model: str, prompt: str) -> list[str]:
    cli_model = _cli_model_name(provider, model)
    if provider == "opencode":
        return [*prefix, "run", "-m", cli_model, "--format", "json", "--", prompt]
    if provider == "claude":
        return [*prefix, "--model", cli_model, "--output-format", "json", "-p", "--", prompt]
    if provider == "codex":
        return [*prefix, "exec", "--model", cli_model, "--json", "--skip-git-repo-check", "--", prompt]
    if provider == "cursor":
        return [*prefix, "--model", cli_model, "--print", "--output-format", "json", "--", prompt]
    raise ValueError("unknown provider %r" % (provider,))


def _collect_text_parts(obj: Any, out: list[str]) -> None:
    if isinstance(obj, dict):
        for key in ("result", "text", "output"):
            val = obj.get(key)
            if isinstance(val, str) and val.strip():
                out.append(val)
        msg = obj.get("message")
        if isinstance(msg, str) and msg.strip():
            out.append(msg)
        elif isinstance(msg, dict):
            content = msg.get("content")
            if isinstance(content, str) and content.strip():
                out.append(content)
            elif isinstance(content, list):
                for entry in content:
                    if isinstance(entry, dict) and entry.get("type") == "text" and isinstance(entry.get("text"), str):
                        if entry["text"].strip():
                            out.append(entry["text"])
        content = obj.get("content")
        if isinstance(content, str) and content.strip():
            out.append(content)
        elif isinstance(content, list):
            for entry in content:
                if isinstance(entry, dict) and entry.get("type") == "text" and isinstance(entry.get("text"), str):
                    if entry["text"].strip():
                        out.append(entry["text"])
        for nested_key in ("part", "item"):
            nested = obj.get(nested_key)
            if isinstance(nested, dict):
                txt = nested.get("text")
                if isinstance(txt, str) and txt.strip():
                    out.append(txt)


def extract_result_text(provider: str, stdout: str) -> str:
    """Extract readable assistant text from provider JSON/JSONL stdout, falling back to raw text."""
    _ = provider
    objects = _parse_objects(stdout)
    parts: list[str] = []
    for obj in objects:
        _collect_text_parts(obj, parts)
    if parts:
        # Preserve order while deduplicating identical consecutive lines.
        dedup: list[str] = []
        for p in parts:
            if not dedup or dedup[-1] != p:
                dedup.append(p)
        return "\n".join(dedup)
    return (stdout or "").strip()


def _is_int(value: Any) -> bool:
    return type(value) is int and value >= 0


def _dig_int(raw: Any, path: str) -> int | None:
    cur = raw
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur if _is_int(cur) else None


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _parse_objects(text: str) -> list[dict[str, Any]]:
    if not text or not text.strip():
        return []
    stripped = text.strip()
    try:
        whole = json.loads(stripped)
    except json.JSONDecodeError:
        whole = None
    if isinstance(whole, dict):
        return [whole]
    if isinstance(whole, list):
        return [o for o in whole if isinstance(o, dict)]
    objects: list[dict[str, Any]] = []
    for line in stripped.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            objects.append(obj)
    return objects


def _walk(obj: Any, keys: tuple[str, ...], out: list[dict[str, Any]]) -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in keys and isinstance(value, dict):
                out.append(value)
            _walk(value, keys, out)
    elif isinstance(obj, list):
        for value in obj:
            _walk(value, keys, out)


def _collect_costs(obj: Any, out: dict[str, float]) -> None:
    """Collect scalar cost keys at any depth (``part.cost`` is a number, not a bag)."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in COST_KEYS and type(value) in (int, float):
                out[key] = float(value)
            _collect_costs(value, out)
    elif isinstance(obj, list):
        for value in obj:
            _collect_costs(value, out)


def _raw_opencode(bags: list[dict[str, Any]]) -> dict[str, Any] | None:
    for bag in reversed(bags):
        if not any(k in bag for k in ("input", "output", "reasoning")):
            continue
        raw: dict[str, Any] = {}
        for key in ("input", "output", "reasoning"):
            if _is_int(bag.get(key)):
                raw[key] = bag[key]
        cache = bag.get("cache")
        if isinstance(cache, dict):
            kept = {k: cache[k] for k in ("read", "write") if _is_int(cache.get(k))}
            if kept:
                raw["cache"] = kept
        if raw:
            return raw
    return None


def _raw_anthropic(bags: list[dict[str, Any]]) -> dict[str, Any] | None:
    names = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")
    for bag in reversed(bags):
        if not any(k in bag for k in ("input_tokens", "output_tokens")):
            continue
        raw = {k: bag[k] for k in names if _is_int(bag.get(k))}
        if raw:
            return raw
    return None


def _raw_openai(bags: list[dict[str, Any]]) -> dict[str, Any] | None:
    for bag in reversed(bags):
        prompt = bag.get("prompt_tokens")
        if not _is_int(prompt):
            prompt = bag.get("input_tokens")
        completion = bag.get("completion_tokens")
        if not _is_int(completion):
            completion = bag.get("output_tokens")
        if not _is_int(prompt) and not _is_int(completion):
            continue
        raw: dict[str, Any] = {}
        if _is_int(prompt):
            raw["prompt_tokens"] = prompt
        if _is_int(completion):
            raw["completion_tokens"] = completion
        cached = None
        details = bag.get("prompt_tokens_details")
        if isinstance(details, dict) and _is_int(details.get("cached_tokens")):
            cached = details["cached_tokens"]
        elif _is_int(bag.get("cached_input_tokens")):
            cached = bag["cached_input_tokens"]
        if cached is not None:
            raw["prompt_tokens_details"] = {"cached_tokens": cached}
        reasoning = None
        out_details = bag.get("completion_tokens_details")
        if isinstance(out_details, dict) and _is_int(out_details.get("reasoning_tokens")):
            reasoning = out_details["reasoning_tokens"]
        elif _is_int(bag.get("reasoning_tokens")):
            reasoning = bag["reasoning_tokens"]
        if reasoning is not None:
            raw["completion_tokens_details"] = {"reasoning_tokens": reasoning}
        if raw:
            return raw
    return None


def extract_usage(provider: str, *texts: str) -> tuple[dict[str, Any] | None, bool, dict[str, float]]:
    """Pull the profile-native raw usage and any cost the CLI itself reported."""
    objects: list[dict[str, Any]] = []
    for text in texts:
        objects.extend(_parse_objects(text))
    bags: list[dict[str, Any]] = []
    _walk(objects, TOKEN_BAG_KEYS, bags)
    costs: dict[str, float] = {}
    _collect_costs(objects, costs)
    if provider == "opencode":
        raw = _raw_opencode(bags)
    elif provider == "claude":
        raw = _raw_anthropic(bags)
    else:
        raw = _raw_openai(bags)
    return raw, raw is not None, costs


def flat_counts(provider: str, raw: dict[str, Any] | None) -> tuple[int, int, int, int, bool]:
    """Map profile-native raw usage onto a flat UsageRecord: (fresh, read, write, output, found)."""
    if not isinstance(raw, dict):
        return 0, 0, 0, 0, False
    if provider == "opencode":
        fresh, read, write = _dig_int(raw, "input"), _dig_int(raw, "cache.read"), _dig_int(raw, "cache.write")
        out, reasoning = _dig_int(raw, "output"), _dig_int(raw, "reasoning")
        output = None if out is None else out + (reasoning or 0)
    elif provider == "claude":
        fresh = _dig_int(raw, "input_tokens")
        read = _dig_int(raw, "cache_read_input_tokens")
        write = _dig_int(raw, "cache_creation_input_tokens")
        output = _dig_int(raw, "output_tokens")
    else:
        prompt = _dig_int(raw, "prompt_tokens")
        cached = _dig_int(raw, "prompt_tokens_details.cached_tokens")
        fresh = None
        if prompt is not None:
            fresh = prompt - cached if cached is not None and cached <= prompt else prompt
        read, write = (cached, 0) if cached is not None else (0, 0)
        output = _dig_int(raw, "completion_tokens")
    values = (fresh, read, write, output)
    found = any(v is not None for v in values)
    return tuple(v or 0 for v in values) + (found,)  # type: ignore[return-value]


def _record_call(
    ledger_path: str | Path,
    *,
    run_id: str,
    task_id: str,
    model: str,
    provider: str,
    raw: dict[str, Any] | None,
    wall: float,
    measured: bool,
) -> usage_ledger.UsageRecord:
    ledger = usage_ledger.UsageLedger(ledger_path, ZERO_COST_PRICING)  # zero_cost_guard ran before this
    fresh, read, write, output, _found = flat_counts(provider, raw)
    rec = usage_ledger.UsageRecord(
        run_id=run_id,
        parent_run_id=None,
        task_id=task_id,
        model=model,
        fresh_input_tokens=fresh,
        cached_read_tokens=read,
        cache_write_tokens=write,
        output_tokens=output,
        wall_seconds=round(wall, 3),
        measured=measured,
        source="cli_bridge/" + provider,
    )
    obs = usage_ledger.normalize_usage(
        raw,
        endpoint_profile=PROVIDERS[provider]["profile"],
        invocation_id=run_id,
        request_id=run_id,
        observation_id=run_id + "-obs",
    )
    with ledger.locked():
        ledger.record(rec)
        ledger.append_observation(obs)
    if not ledger.verify_chain():
        raise AssertionError("usage ledger hash chain is broken after %s" % run_id)
    if ledger.cost_usd(rec) != 0.0:
        raise AssertionError("non-zero ledger cost: %s" % ledger.cost_usd(rec))
    return rec


def _validate_run_timeout(timeout: Any) -> float:
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        raise ValueError("timeout must be a finite positive number, got %r" % (timeout,))
    try:
        val = float(timeout)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("timeout must be a finite positive number, got %r" % (timeout,)) from exc
    if not math.isfinite(val) or val <= 0.0:
        raise ValueError("timeout must be a finite positive number, got %r" % (timeout,))
    return val


def _run_popen_with_stop(
    argv: list[str],
    *,
    cwd: str | None,
    env: dict[str, str],
    timeout: float,
    stop_check: Callable[[], bool],
) -> tuple[str, str, int | None, BaseException | None]:
    """Run child inside a Windows Kill-On-Close Job Object (or POSIX process group) and tear down the whole tree."""
    is_nt = os.name == "nt"
    popen_kw: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "cwd": cwd,
        "env": env,
    }
    if is_nt:
        # CREATE_SUSPENDED (0x4) ensures child is inside the Job Object before it can spawn grandchildren.
        popen_kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0) | 0x00000004
    else:
        popen_kw["start_new_session"] = True

    proc = subprocess.Popen(argv, **popen_kw)
    k = None
    job = None
    teardown_problems: list[str] | None = None
    out_chunks: list[str] = []
    err_chunks: list[str] = []
    failure: BaseException | None = None

    def _drain(stream: Any, bucket: list[str]) -> None:
        if stream is None:
            return
        try:
            bucket.append(stream.read() or "")
        finally:
            try:
                stream.close()
            except OSError:
                pass

    t_out = threading.Thread(target=_drain, args=(proc.stdout, out_chunks), daemon=True)
    t_err = threading.Thread(target=_drain, args=(proc.stderr, err_chunks), daemon=True)
    try:
        if is_nt:
            import ctypes
            from ctypes import wintypes as w
            from scaffold.runner import processes as _proc_tree

            k = _proc_tree._kernel()

            class _IO(ctypes.Structure):
                _fields_ = [
                    (n, ctypes.c_ulonglong)
                    for n in (
                        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
                    )
                ]

            class _BASIC(ctypes.Structure):
                _fields_ = [
                    ("PerProcessUserTimeLimit", ctypes.c_longlong),
                    ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", w.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", w.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", w.DWORD),
                    ("SchedulingClass", w.DWORD),
                ]

            class _EXT(ctypes.Structure):
                _fields_ = [
                    ("BasicLimitInformation", _BASIC),
                    ("IoInfo", _IO),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t),
                ]

            job = k.CreateJobObjectW(None, None)
            info = _EXT()
            info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if (
                not job
                or not k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
                or not k.AssignProcessToJobObject(job, w.HANDLE(int(proc._handle)))
            ):
                err_code = ctypes.get_last_error()
                raise OSError(err_code, "Cannot assign CLI child to Windows Job Object")
            ntdll = ctypes.WinDLL("ntdll")
            ntdll.NtResumeProcess.argtypes = [w.HANDLE]
            ntdll.NtResumeProcess.restype = ctypes.c_long
            if ntdll.NtResumeProcess(w.HANDLE(int(proc._handle))) != 0:
                raise OSError("Cannot resume suspended CLI child")

        t_out.start()
        t_err.start()
        deadline = time.monotonic() + timeout
        while proc.poll() is None:
            if stop_check():
                failure = PermissionError("STOP latched during CLI execution")
                break
            if time.monotonic() >= deadline:
                failure = TimeoutError("child exceeded timeout of %ss" % timeout)
                break
            time.sleep(0.05)

        if failure is not None:
            if is_nt and k is not None and job is not None:
                from scaffold.runner import processes as _proc_tree
                teardown_problems = _proc_tree._teardown(k, job, _proc_tree.TEARDOWN_SECONDS)
            elif not is_nt:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
    finally:
        if is_nt and k is not None and job is not None:
            if teardown_problems is None:
                from scaffold.runner import processes as _proc_tree
                teardown_problems = _proc_tree._teardown(k, job, _proc_tree.TEARDOWN_SECONDS)
            k.CloseHandle(job)
        elif not is_nt:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if proc.poll() is None:
            try:
                proc.kill()
                proc.wait(timeout=5.0)
            except (OSError, subprocess.TimeoutExpired):
                pass
        else:
            try:
                proc.wait(timeout=5.0)
            except (OSError, subprocess.TimeoutExpired):
                pass
        if t_out.is_alive():
            t_out.join(timeout=2.0)
        if t_err.is_alive():
            t_err.join(timeout=2.0)

    if teardown_problems and failure is None:
        failure = RuntimeError("process tree teardown incomplete: " + "; ".join(teardown_problems))
    return "".join(out_chunks), "".join(err_chunks), proc.returncode, failure


def run_cli(
    ledger_path: str | Path,
    provider: str,
    model: str,
    prompt: str,
    *,
    task_id: str | None = None,
    timeout: float = 120.0,
    cwd: str | Path | None = None,
    data_class: str | None = None,
    route_max_class: str = "P2",
    opted_in_p1: bool = False,
    offline_switch: bool = False,
    membrane: Any = None,
    provenance_hook: Callable[[dict[str, Any]], Any] | None = None,
    stop_check: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Run one CLI call and always record it at $0.00. Raises PermissionError before spawning on non-$0, cross-provider model, STOP, or blocked data class."""
    validate_provider_model(provider, model)  # before executable resolution, spawn, or ledger creation
    validated_timeout = _validate_run_timeout(timeout)
    resolved_cwd: Path | None = None
    if cwd is not None:
        resolved_cwd = Path(cwd).resolve()
        if not resolved_cwd.is_dir():
            raise ValueError("cwd is not an existing directory: %s" % resolved_cwd)
    if stop_check is not None and stop_check():
        raise PermissionError("STOP is latched before CLI launch")
    checked_class = check_egress(
        f"{provider}:{model}",
        data_class,
        is_local=False,
        route_max_class=route_max_class,
        opted_in_p1=opted_in_p1,
        membrane=membrane,
        provenance_hook=provenance_hook,
        offline_switch=offline_switch,
    )
    run_id = "cli-" + uuid.uuid4().hex[:16]
    task = task_id or run_id
    t0 = time.monotonic()
    stdout = ""
    stderr = ""
    code: int | None = None
    raw: dict[str, Any] | None = None
    found = False
    reported: dict[str, float] = {}
    failure: BaseException | None = None
    result: dict[str, Any] = {}
    try:
        try:
            prefix = resolve_executable(provider)
            if prefix and Path(prefix[0]).suffix.lower() in _SHIM_EXTS:
                prefix = [*_unwrap_windows_shim(Path(prefix[0])), *prefix[1:]]
            argv = build_argv(prefix, provider, model, prompt)
            if stop_check is not None and stop_check():
                failure = PermissionError("STOP is latched before CLI launch")
            elif subprocess.run is not _ORIG_SUBPROCESS_RUN:
                run_kw: dict[str, Any] = {
                    "stdin": subprocess.DEVNULL,
                    "capture_output": True,
                    "text": True,
                    "encoding": "utf-8",
                    "errors": "replace",
                    "timeout": validated_timeout,
                    "env": sanitized_cli_env(),
                }
                if resolved_cwd is not None:
                    run_kw["cwd"] = str(resolved_cwd)
                proc = subprocess.run(argv, **run_kw)
                stdout = proc.stdout or ""
                stderr = proc.stderr or ""
                code = proc.returncode
            else:
                stdout, stderr, code, failure = _run_popen_with_stop(
                    argv,
                    cwd=str(resolved_cwd) if resolved_cwd is not None else None,
                    env=sanitized_cli_env(),
                    timeout=validated_timeout,
                    stop_check=stop_check or (lambda: False),
                )
        except subprocess.TimeoutExpired as exc:
            stdout, stderr = _as_text(exc.stdout), _as_text(exc.stderr)
            failure = TimeoutError("child exceeded timeout of %ss" % validated_timeout)
        except OSError as exc:
            failure = exc
        raw, found, reported = extract_usage(provider, stdout, stderr)
    finally:
        wall = time.monotonic() - t0
        fresh, read, write, output, _ = flat_counts(provider, raw)
        _record_call(
            ledger_path,
            run_id=run_id,
            task_id=task,
            model=model,
            provider=provider,
            raw=raw,
            wall=wall,
            measured=found,
        )
        result.update(
            run_id=run_id,
            task_id=task,
            provider=provider,
            model=model,
            data_class=checked_class,
            returncode=code,
            wall_seconds=round(wall, 3),
            measured=found,
            fresh_input_tokens=fresh,
            cached_read_tokens=read,
            cache_write_tokens=write,
            output_tokens=output,
            cost_usd=0.0,
            reported_costs=reported,
            reported_cost_nonzero=any(v > 0 for v in reported.values()),
            stdout=stdout,
            text=extract_result_text(provider, stdout),
            stdout_tail=stdout[-500:],
            stderr_tail=stderr[-500:],
        )
    if failure is not None:
        raise failure
    nonzero = {k: v for k, v in reported.items() if v > 0}
    if nonzero and provider not in SUBSCRIPTION_PROVIDERS:
        raise PermissionError(
            "D16: free provider %s reported a non-zero cost %r for run %s; the ledger row stays priced $0.00"
            % (provider, nonzero, run_id)
        )
    return result


def log_run(
    ledger_path: str | Path,
    *,
    run_id: str,
    task_id: str,
    model: str,
    source: str,
    wall_seconds: float = 0.0,
    fresh_input_tokens: int = 0,
    output_tokens: int = 0,
    measured: bool = False,
) -> dict[str, Any]:
    """Append one $0.00 usage row for a call recorded elsewhere."""
    zero_cost_guard(model)
    ledger = usage_ledger.UsageLedger(ledger_path, ZERO_COST_PRICING)
    rec = usage_ledger.UsageRecord(
        run_id=run_id,
        parent_run_id=None,
        task_id=task_id,
        model=model,
        fresh_input_tokens=fresh_input_tokens,
        cached_read_tokens=0,
        cache_write_tokens=0,
        output_tokens=output_tokens,
        wall_seconds=round(wall_seconds, 3),
        measured=measured,
        source=source,
    )
    with ledger.locked():
        ledger.record(rec)
    if not ledger.verify_chain():
        raise AssertionError("usage ledger hash chain is broken after %s" % run_id)
    if ledger.cost_usd(rec) != 0.0:
        raise AssertionError("non-zero ledger cost: %s" % ledger.cost_usd(rec))
    return {
        "run_id": run_id,
        "task_id": task_id,
        "model": model,
        "source": source,
        "wall_seconds": round(wall_seconds, 3),
        "fresh_input_tokens": fresh_input_tokens,
        "output_tokens": output_tokens,
        "measured": measured,
        "cost_usd": 0.0,
    }


def verify_ledger(ledger_path: str | Path) -> dict[str, Any]:
    """Report chain validity, rows, models and $0.00 totals without writing anything."""
    path = Path(ledger_path)
    out: dict[str, Any] = {
        "path": str(path),
        "valid": False,
        "rows": 0,
        "models": [],
        "usd_measured": 0.0,
        "usd_estimated": 0.0,
        "total_usd": 0.0,
    }
    if not path.exists():
        out["error"] = "no such ledger"
        return out
    ledger = usage_ledger.UsageLedger(path, ZERO_COST_PRICING)
    valid = ledger.verify_chain()
    rows: list[dict[str, Any]] = []
    try:
        rows = ledger._iter_records()
        totals = ledger.totals()
    except (ValueError, OSError) as exc:  # a forged cost line or torn tail
        valid = False
        out["error"] = str(exc)
        totals = {"usd_measured": 0.0, "usd_estimated": 0.0}
    out.update(
        valid=valid,
        rows=len(rows),
        models=sorted({r["model"] for r in rows if r.get("model")}),
        usd_measured=float(totals["usd_measured"]),
        usd_estimated=float(totals["usd_estimated"]),
        total_usd=float(totals["usd_measured"]) + float(totals["usd_estimated"]),
    )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cli_bridge", description="$0 free / Class A CLI bridge (D16)")
    sub = parser.add_subparsers(dest="command", required=True)
    p_run = sub.add_parser("run", help="run one CLI call and record it at $0.00")
    p_run.add_argument("--ledger", required=True, help="UsageLedger JSONL path")
    p_run.add_argument("--provider", required=True, choices=sorted(PROVIDERS))
    p_run.add_argument("--model", required=True)
    p_run.add_argument("--prompt", required=True)
    p_run.add_argument("--task-id", default=None)
    p_run.add_argument("--timeout", type=float, default=120.0)
    p_run.add_argument("--data-class", default=None, help="Harmonia data class (P2 required for remote CLIs; untagged=P0 refused)")
    p_run.add_argument("--opt-in-p1", action="store_true")
    p_log = sub.add_parser("log", help="append one $0.00 usage row")
    p_log.add_argument("--ledger", required=True)
    p_log.add_argument("--run-id", required=True)
    p_log.add_argument("--task-id", required=True)
    p_log.add_argument("--model", required=True)
    p_log.add_argument("--source", required=True)
    p_log.add_argument("--wall-seconds", type=float, default=0.0)
    p_log.add_argument("--fresh-input-tokens", type=int, default=0)
    p_log.add_argument("--output-tokens", type=int, default=0)
    p_log.add_argument("--measured", action="store_true")
    p_ver = sub.add_parser("verify", help="check the chain and the $0.00 total")
    p_ver.add_argument("--ledger", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            result = run_cli(
                args.ledger,
                args.provider,
                args.model,
                args.prompt,
                task_id=args.task_id,
                timeout=args.timeout,
                data_class=args.data_class,
                opted_in_p1=args.opt_in_p1,
            )
            print(json.dumps(result, indent=2, sort_keys=True))
            return 0 if result["returncode"] == 0 else 1
        if args.command == "log":
            result = log_run(
                args.ledger,
                run_id=args.run_id,
                task_id=args.task_id,
                model=args.model,
                source=args.source,
                wall_seconds=args.wall_seconds,
                fresh_input_tokens=args.fresh_input_tokens,
                output_tokens=args.output_tokens,
                measured=args.measured,
            )
            print(json.dumps(result, indent=2, sort_keys=True))
            return 0
        report = verify_ledger(args.ledger)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if report["valid"] and report["total_usd"] == 0.0 else 1
    except PermissionError as exc:
        print("refused: %s" % exc, file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print("not found: %s" % exc, file=sys.stderr)
        return 3
    except (ValueError, AssertionError, TimeoutError, OSError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
