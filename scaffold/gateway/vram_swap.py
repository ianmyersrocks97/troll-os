"""Single-16-GB-GPU VRAM measurement and swap coordinator.

Only one model fits at a time on this card, so a vision run must evict both the frozen LM Studio
incumbent (:1234) and llama-swap's resident model (:8080) before it loads, and put the incumbent
back afterwards. `exclusive_gpu_session` fails closed: if the card is not actually free after the
unloads it raises instead of assuming co-load.

CLI (read-only unless you ask for a change):
  python -m scaffold.gateway.vram_swap status     # nvidia-smi + `lms ps`, no effects
  python -m scaffold.gateway.vram_swap unload     # unload LM Studio + llama-swap
  python -m scaffold.gateway.vram_swap restore    # reload the incumbent openai/gpt-oss-20b
"""
import contextlib
import functools
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

from scaffold.learning import flight_recorder

try:
    from . import gwenv
except ImportError:  # imported as a top-level module (tests, direct script)
    import gwenv

ROOT = gwenv.ROOT
EVIDENCE_DIR = ROOT / "evidence" / "focus1-vram"
SWAP_BASE = "http://127.0.0.1:8080"
STRATA_BASE = "http://127.0.0.1:8081"
INCIDENT_MODEL = "openai/gpt-oss-20b"
INCIDENT_CONTEXT = 8192
INCIDENT_PARALLEL = 4
POLL_TIMEOUT_S = 15.0
POLL_INTERVAL_S = 0.5
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise PermissionError(f"refusing HTTP redirect on loopback VRAM endpoint: {newurl!r}")


_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
SMI_QUERY = ["nvidia-smi", "--query-gpu=memory.used,memory.total,memory.free",
             "--format=csv,noheader,nounits"]

# Charter M6 ("voice has compute priority") and §10.7 (Strata exception to the exclusive-GPU rule):
# wake word, VAD, closed grammar, STT and TTS run on CPU with no VRAM, so no GPU session may evict,
# wait on or reserve them. The slice is not a swappable tenant; sessions only record that it was kept.
VOICE_COMPUTE_POLICY = {"device": "cpu", "reserved_vram_mib": 0, "swappable": False}
_voice_priority_depth = 0
_voice_priority_lock = threading.Lock()


def voice_reserved_slice():
    """Charter M6 / §10.7: the CPU-reserved voice slice (a copy; mutating it changes nothing)."""
    return {**VOICE_COMPUTE_POLICY, "voice_slice_preserved": True, "charter": "M6/§10.7"}


@contextlib.contextmanager
def enter_voice_priority():
    """M6: while the human speaks the hive yields. Re-entrant; hive jobs poll is_voice_priority_active()."""
    global _voice_priority_depth
    with _voice_priority_lock:
        _voice_priority_depth += 1
    try:
        yield voice_reserved_slice()
    finally:
        with _voice_priority_lock:
            _voice_priority_depth -= 1


def is_voice_priority_active():
    with _voice_priority_lock:
        return _voice_priority_depth > 0


def check_vram_watermark(need_mib=0, *, min_free_mib=2048, sample=None):
    """Pre-check helper delegating to v4_governance.vram_broker (vram_swap stays the sole evictor).

    `sample` reuses a reading already taken (no second nvidia-smi call); None samples live.
    """
    from scaffold.v4_governance.vram_broker import VramBroker
    broker = VramBroker(
        device_sampler=(lambda: sample) if sample is not None else (lambda: sample_vram_mib()),
        watermark_mib=max(2048, int(min_free_mib)),
    )
    return broker.request_lease("vram_swap_precheck", int(need_mib), heavy=True)


# Ctrl-C goes to every program on the console: a restore in progress must not lose its `lms load` to it.
OWN_CONSOLE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def sample_vram_mib():
    """One nvidia-smi reading for the first GPU: {used_mib, total_mib, free_mib}."""
    try:
        proc = subprocess.run(SMI_QUERY, capture_output=True, text=True, check=False,
                              creationflags=OWN_CONSOLE, timeout=15)
    except subprocess.TimeoutExpired:
        raise RuntimeError("GPU telemetry did not respond") from None
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"nvidia-smi failed ({proc.returncode}): {detail}")
    line = next((ln for ln in proc.stdout.splitlines() if ln.strip()), "")
    parts = [p.strip() for p in line.split(",")]
    if len(parts) != 3:
        raise RuntimeError(f"unexpected nvidia-smi output: {proc.stdout!r}")
    try:
        used, total, free = (int(p) for p in parts)
    except ValueError as exc:
        raise RuntimeError(f"non-numeric nvidia-smi output: {line!r}") from exc
    return {"used_mib": used, "total_mib": total, "free_mib": free}


def find_lms():
    """Path to the LM Studio CLI, or None when it is not installed."""
    found = shutil.which("lms")
    if found:
        return Path(found)
    candidate = Path.home() / ".lmstudio" / "bin" / "lms.exe"
    return candidate if candidate.exists() else None


def _lms_or_raise():
    lms = find_lms()
    if lms is None:
        raise RuntimeError("lms CLI not found (PATH or ~/.lmstudio/bin/lms.exe)")
    return lms


def _run_lms(*args):
    # lms prints UTF-8 progress glyphs; the Windows ANSI default cannot decode them and leaves stdout None.
    limit = {"load": 360, "unload": 90, "ls": 45}.get(args[0], 30)
    try:
        proc = subprocess.run([str(_lms_or_raise()), *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", check=False, creationflags=OWN_CONSOLE,
                              timeout=limit)
    except subprocess.TimeoutExpired:
        raise RuntimeError("LM Studio did not confirm the requested operation in time") from None
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"lms {' '.join(args)} failed ({proc.returncode}): {detail}")
    return proc.stdout.strip()


def restorable(rows):
    """True only when this exact idle inventory can be restored without changing settings."""
    return bool(isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict)
                and rows[0].get("identifier") == INCIDENT_MODEL and rows[0].get("modelKey") == INCIDENT_MODEL
                and rows[0].get("contextLength") == INCIDENT_CONTEXT and rows[0].get("parallel") == INCIDENT_PARALLEL
                and rows[0].get("selectedVariant") == INCIDENT_MODEL + "@mxfp4"
                and rows[0].get("status") == "idle" and rows[0].get("queued") == 0
                and rows[0].get("ttlMs") is None and rows[0].get("engineConfigFileEnabled") is False)


def unload_lmstudio():
    """Unload exactly the restorable tenant. False means there was nothing to restore."""
    try:
        rows = json.loads(_run_lms("ps", "--json"))
    except ValueError as exc:
        raise GpuBusy("LM Studio inventory is unavailable") from exc
    if rows == []:
        return False
    if not restorable(rows):
        raise GpuBusy("LM Studio has a different tenant or configuration")
    _check_priority()
    return _run_lms("unload", INCIDENT_MODEL)


def restore_lmstudio(model=INCIDENT_MODEL, context_length=INCIDENT_CONTEXT, parallel=INCIDENT_PARALLEL):
    """Reload the frozen incumbent exactly as it was admitted (8192 ctx, 4 slots)."""
    return _run_lms("load", model, "-c", str(context_length), "--parallel", str(parallel), "-y")


def validate_swap_base(base=SWAP_BASE):
    """Strict http-only loopback validation: never allow non-http or non-loopback swap bases."""
    parsed = urllib.parse.urlparse(base)
    if parsed.scheme != "http" or (parsed.hostname or "").lower() not in LOOPBACK_HOSTS:
        raise PermissionError(f"refusing non-loopback or non-http swap base: {base!r}")
    return parsed


def unload_llama_swap(base=SWAP_BASE):
    """GET <base>/unload, loopback only without proxy: never let a proxy/stray base evict a remote server."""
    validate_swap_base(base)
    url = base.rstrip("/") + "/unload"
    with _NO_PROXY_OPENER.open(url, timeout=60) as resp:
        return resp.read()


def validate_strata_base(base=STRATA_BASE):
    """Strict http-only loopback validation for Strata (:8081 by default, rejecting :8080 collision)."""
    parsed = urllib.parse.urlparse(base)
    if parsed.scheme != "http" or (parsed.hostname or "").lower() not in LOOPBACK_HOSTS:
        raise PermissionError(f"refusing non-loopback or non-http Strata base: {base!r}")
    if parsed.port is None or parsed.port == 8080:
        raise PermissionError(f"Strata base must specify a non-8080 loopback port (e.g. :8081), got {base!r}")
    return parsed


def unload_strata(base=STRATA_BASE):
    """POST <base>/unload with JSON content-type, loopback only without proxy (Strata serve/server.py)."""
    validate_strata_base(base)
    url = base.rstrip("/") + "/unload"
    req = urllib.request.Request(
        url,
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with _NO_PROXY_OPENER.open(req, timeout=60) as resp:
        return resp.read()


def _wait_for_free(min_free_mib, *, timeout=None, interval=None):
    """Poll VRAM until free_mib >= min_free_mib or the deadline passes; return the last sample."""
    timeout = POLL_TIMEOUT_S if timeout is None else timeout
    interval = POLL_INTERVAL_S if interval is None else interval
    started = time.monotonic()
    deadline = started + timeout
    while True:
        sample = sample_vram_mib()
        if sample["free_mib"] >= min_free_mib or time.monotonic() >= deadline:
            flight_recorder.record("gpu:wait", "ok" if sample["free_mib"] >= min_free_mib else "refused",
                                   wait_ms=(time.monotonic() - started) * 1000,
                                   settings=(min_free_mib, timeout, interval))
            return sample
        time.sleep(interval)


def _write_evidence(session, stamp, evidence_dir=None):
    directory = Path(evidence_dir) if evidence_dir is not None else EVIDENCE_DIR
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"vram-swap-{stamp}.json"
    session["evidence"] = str(path)
    with path.open("w", encoding="utf-8") as f:
        json.dump(session, f, indent=2)
    return path


class GpuBusy(RuntimeError):
    """A concurrent request must not unload or restore another session's model."""

    def __init__(self, *args):
        super().__init__(*args)
        flight_recorder.record("gpu:busy", "refused")  # every refusal; never the message


_GPU_RESOURCE = "HexGenieOS-GPU0-v1"


@contextlib.contextmanager
def tenant_lock():
    """One nonblocking lease for GPU swaps and timing probes, including other processes.

    Windows keeps a named object alive for the lifetime of its handle. The last
    handle closes automatically on process exit. On POSIX use a per-user file
    lock with the same lifetime, never an existence test for a stale PID file.
    """
    if is_voice_priority_active():
        raise GpuBusy("voice priority is active")
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        api = ctypes.WinDLL("kernel32", use_last_error=True)
        create = api.CreateEventW
        create.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
        create.restype = wintypes.HANDLE
        close = api.CloseHandle
        close.argtypes = (wintypes.HANDLE,)
        close.restype = wintypes.BOOL
        ctypes.set_last_error(0)
        handle = create(None, True, False, "Local\\" + _GPU_RESOURCE)
        error = ctypes.get_last_error()
        if not handle:
            raise ctypes.WinError(error)
        try:
            if error == 183:  # ERROR_ALREADY_EXISTS
                raise GpuBusy("GPU tenant is already active")
            yield
        finally:
            close(handle)
    else:
        import fcntl

        base = Path(os.environ.get("XDG_RUNTIME_DIR") or Path.home() / ".local/state/hexgenie")
        base.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(base / (_GPU_RESOURCE + ".lock"), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise GpuBusy("GPU tenant is already active") from exc
            yield
        finally:
            os.close(fd)


LANE_STATES = ("hexgenie-local-big.json", "hexgenie-lms-lane.json", "hexgenie-media-lane.json")


def _check_lanes():
    """A lane keeps its engine on the card after its helper released the lease; its state file is the lease from then on."""
    from scaffold.gateway import big_model
    data = Path(big_model.declaration()[0]["data_path"])
    held = [name for name in LANE_STATES if (data / name).exists()]
    if held:
        raise GpuBusy(f"an engine holds the card or was not cleanly stopped ({', '.join(held)}); run that lane's `stop` first")


def _foreground_busy():
    from scaffold.v4_governance.vram_broker import foreground_fullscreen
    return foreground_fullscreen() is not False


def _check_priority():
    # Baseline telemetry and unloading can take seconds. Check again before
    # changing the desktop and immediately before handing control to a worker.
    if _foreground_busy():
        raise GpuBusy("foreground fullscreen or unknown")
    if is_voice_priority_active():
        raise GpuBusy("voice priority is active")


_batch = threading.local()


@contextlib.contextmanager
def measurement_lock(model):
    """A worker may time its own resident model. All other probes need a new lease."""
    if model and getattr(_batch, "target", None) == model:
        _check_priority()
        yield
    else:
        with tenant_lock():
            yield


def _exclusive(session):
    @functools.wraps(session)
    @contextlib.contextmanager
    def guarded(*args, **kwargs):
        with tenant_lock():
            _check_lanes()
            with session(*args, **kwargs) as state:
                _batch.target = state["target_model"]
                try:
                    yield state
                finally:
                    del _batch.target
    return guarded


@_exclusive
@contextlib.contextmanager
def exclusive_gpu_session(target_model, *, min_free_mib=10000, restore_incumbent=True,
                          swap_base=SWAP_BASE, evidence_dir=None):
    """Own the GPU for one target model: evict both servers, verify the card is free, restore after.

    Yields the session dict; the caller may record loaded_mib / peak_mib on it. Evidence is
    written on every exit path, including a fail-closed refusal and an exception in the body.
    """
    validate_swap_base(swap_base)
    stamp = time.time_ns()
    session = {
        "target_model": target_model,
        "swap_base": swap_base,
        "min_free_mib": min_free_mib,
        "restore_incumbent": restore_incumbent,
        "started_ns": stamp,
        "baseline_mib": sample_vram_mib(),
        "after_unload_mib": None,
        "loaded_mib": None,
        "peak_mib": None,
        "restored_mib": None,
        "events": [],
        "voice_slice_preserved": True,  # M6 / §10.7: CPU voice slice is never evicted
        "voice_slice": dict(VOICE_COMPUTE_POLICY),
    }
    _check_priority()
    had_incumbent = unload_lmstudio() is not False
    session["events"].append("lmstudio-unloaded" if had_incumbent else "lmstudio-empty")
    try:
        unload_llama_swap(swap_base)
        session["events"].append("llama-swap-unloaded")
        after = _wait_for_free(min_free_mib)
        session["after_unload_mib"] = after
        if after["free_mib"] < min_free_mib:
            session["fail_closed"] = True
            raise RuntimeError(f"only {after['free_mib']} MiB free after unload, "
                               f"need {min_free_mib} MiB for {target_model}")
        # B4: the 2048 MiB watermark must still hold once the target's need is subtracted.
        watermark = check_vram_watermark(need_mib=min_free_mib, min_free_mib=2048, sample=after)
        session["vram_watermark_check"] = watermark
        if not watermark.get("granted"):
            flight_recorder.record("gpu:watermark", "refused", settings=(min_free_mib,))
            session["fail_closed"] = True
            raise RuntimeError(f"VRAM watermark denied for {target_model}: {watermark.get('reason')}")
        try:
            _check_priority()
        except GpuBusy:
            session["fail_closed"] = True
            raise
        yield session
    finally:
        try:
            unload_llama_swap(swap_base)
            session["events"].append("llama-swap-unloaded-finally")
        except Exception as exc:  # noqa: BLE001 - record, never mask the body/fail-closed error
            session["unload_error"] = repr(exc)
        if restore_incumbent and had_incumbent:
            try:
                restore_lmstudio()
                session["events"].append("lmstudio-restored")
            except Exception as exc:  # noqa: BLE001
                session["restore_error"] = repr(exc)
        try:
            session["restored_mib"] = sample_vram_mib()
        except Exception as exc:  # noqa: BLE001
            session["sample_error"] = repr(exc)
        session["finished_ns"] = time.time_ns()
        _write_evidence(session, stamp, evidence_dir)


@_exclusive
@contextlib.contextmanager
def exclusive_strata_session(target_model="strata-heavy", *, min_free_mib=10000,
                             restore_incumbent=True, swap_base=SWAP_BASE,
                             strata_base=STRATA_BASE, evidence_dir=None):
    """Own the GPU exclusively for a Strata / Qwen4 heavy tenant (D-GPU-FREE, D-LOCAL-MODEL-QWEN4).

    Validates both loopback bases before touching the GPU, evicts LM Studio (:1234) and
    llama-swap (:8080), verifies free VRAM >= min_free_mib (fail-closed), then unloads
    Strata and restores the incumbent in finally while always writing VRAM evidence.
    """
    validate_swap_base(swap_base)
    validate_strata_base(strata_base)
    stamp = time.time_ns()
    session = {
        "engine": "strata",
        "target_model": target_model,
        "swap_base": swap_base,
        "strata_base": strata_base,
        "min_free_mib": min_free_mib,
        "restore_incumbent": restore_incumbent,
        "started_ns": stamp,
        "baseline_mib": sample_vram_mib(),
        "after_unload_mib": None,
        "loaded_mib": None,
        "peak_mib": None,
        "restored_mib": None,
        "events": [],
        "voice_slice_preserved": True,  # M6 / §10.7: CPU voice slice is never evicted
        "voice_slice": dict(VOICE_COMPUTE_POLICY),
    }
    _check_priority()
    had_incumbent = unload_lmstudio() is not False
    session["events"].append("lmstudio-unloaded" if had_incumbent else "lmstudio-empty")
    try:
        unload_llama_swap(swap_base)
        session["events"].append("llama-swap-unloaded")
        after = _wait_for_free(min_free_mib)
        session["after_unload_mib"] = after
        if after["free_mib"] < min_free_mib:
            session["fail_closed"] = True
            raise RuntimeError(f"only {after['free_mib']} MiB free after unload, "
                               f"need {min_free_mib} MiB for {target_model}")
        watermark = check_vram_watermark(need_mib=min_free_mib, min_free_mib=2048, sample=after)
        session["vram_watermark_check"] = watermark
        if not watermark.get("granted"):
            flight_recorder.record("gpu:watermark", "refused", settings=(min_free_mib,))
            session["fail_closed"] = True
            raise RuntimeError(f"VRAM watermark denied for {target_model}: {watermark.get('reason')}")
        try:
            _check_priority()
        except GpuBusy:
            session["fail_closed"] = True
            raise
        yield session
    finally:
        try:
            unload_strata(strata_base)
            session["events"].append("strata-unloaded-finally")
        except Exception as exc:  # noqa: BLE001 - record, never mask body/fail-closed error
            session["strata_unload_error"] = repr(exc)
        try:
            unload_llama_swap(swap_base)
            session["events"].append("llama-swap-unloaded-finally")
        except Exception as exc:  # noqa: BLE001
            session["unload_error"] = repr(exc)
        if restore_incumbent and had_incumbent:
            try:
                restore_lmstudio()
                session["events"].append("lmstudio-restored")
            except Exception as exc:  # noqa: BLE001
                session["restore_error"] = repr(exc)
        try:
            session["restored_mib"] = sample_vram_mib()
        except Exception as exc:  # noqa: BLE001
            session["sample_error"] = repr(exc)
        session["finished_ns"] = time.time_ns()
        _write_evidence(session, stamp, evidence_dir)


def status():
    """Read-only snapshot: VRAM plus what LM Studio currently holds."""
    out = {"vram": None, "lmstudio": {"lms": None, "ps": None}}
    try:
        out["vram"] = sample_vram_mib()
    except Exception as exc:  # noqa: BLE001 - status reports, it does not crash
        out["vram_error"] = repr(exc)
    lms = find_lms()
    out["lmstudio"]["lms"] = str(lms) if lms else None
    if lms is not None:
        try:
            proc = subprocess.run([str(lms), "ps", "--json"], capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", check=False, timeout=30,
                                  creationflags=OWN_CONSOLE)
        except (subprocess.TimeoutExpired, OSError):
            out["lmstudio"]["ps_error"] = "Cannot read the local model inventory."
            return out
        if proc.returncode == 0:
            try:
                out["lmstudio"]["ps"] = json.loads(proc.stdout)
            except ValueError:
                out["lmstudio"]["ps"] = proc.stdout.strip()
        else:
            out["lmstudio"]["ps_error"] = (proc.stderr or proc.stdout).strip()
    return out


def main(argv=None):
    cmd = (argv if argv is not None else sys.argv[1:]) or ["status"]
    command = cmd[0]
    if command == "status":
        print(json.dumps(status(), indent=2))
        return 0
    if command in ("unload", "restore"):
        with tenant_lock():
            _check_lanes()
            if command == "unload":
                result = {"lmstudio": unload_lmstudio(), "llama_swap": unload_llama_swap().decode("utf-8", "replace")}
            else:
                result = {"lmstudio": restore_lmstudio(), "vram": sample_vram_mib()}
            print(json.dumps(result, indent=2))
        return 0
    print("usage: python -m scaffold.gateway.vram_swap [status|unload|restore]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
