"""W06. A single trusted Windows development job on the continuation Store."""
import contextlib
import importlib.util
import io
import json
import math
import os
import re
from pathlib import Path
import secrets
import sqlite3
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PACKET = ROOT / "ledger/overseer/packets/W06/a1"
STOP = PACKET.parents[2] / "STOP"
sys.path[:0] = [str(HERE), str(HERE.parent / "durable")]
from owned_pipeline import PYTHON, FIXTURE, FIXTURE_SHA, COUNT, _environment, _sha

# Bytes, percent, degrees Celsius, frames/s, seconds. No inference admission.
FLOORS = dict(ram_free=2 << 30, disk_free=1 << 30, vram_free=128 << 20, activeFps=30)
CEILINGS = dict(cpu=85, gpu=30, temp_c=80)
FRAMES = ("renderTotalFrames", "renderSkippedFrames", "outputTotalFrames", "outputSkippedFrames")
CHILD_SECONDS, JOB_SECONDS, ATTEMPTS = 8, 20, 2
HELPER = PYTHON.parents[3] / "ops/obs_stats_portable.py"
APP = PYTHON.parents[2] / "obs-portable/bin/64bit/obs64.exe"


def environment(home):
    env = _environment(home)
    del env["HIVE_STATE_DIR"]
    return env


def preflight():
    if (os.name != "nt" or not sys.flags.isolated or not sys.dont_write_bytecode
            or not __debug__ or STOP.exists() or PACKET.resolve(strict=True) != PACKET
            or PYTHON.resolve(strict=True) != PYTHON
            or _sha(PYTHON) != "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082"
            or _sha(ROOT / "requirements.lock") != "ee13041e3fe3907ba983ea052275b3200dfdb00166cfabc105d185b272f20ef1"
            or FIXTURE.resolve(strict=True) != FIXTURE or _sha(FIXTURE) != FIXTURE_SHA):
        raise PermissionError("wrong runtime, fixture or packet")


def _worker():
    # Fixed read-only work. No command, path or SQL from the handoff.
    preflight()
    if (Path(sys.executable) != PYTHON or Path.cwd().parent.parent != PACKET
            or Path.cwd().resolve() != Path.cwd() or len(sys.argv) != 1):
        raise PermissionError("worker scope")
    packet = json.loads(sys.stdin.buffer.read(8193))
    if packet["report"] != "customer-count" or packet["parent"] != _sha(Path(__file__)):
        raise ValueError("wrong handoff")
    start = time.monotonic()
    print(os.getpid(), flush=True)
    with contextlib.closing(sqlite3.connect(FIXTURE.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        # Pace a small CPU/file mix to expose multiple monitor intervals.
        for _ in range(26):
            n, = db.execute("SELECT count(*) FROM customers").fetchone()
            for _ in range(64):
                digest = _sha(FIXTURE)
                if digest != FIXTURE_SHA or n != COUNT:
                    raise ValueError("fixture drift")
            time.sleep(.1)
    print(json.dumps(dict(rows=n, sha256=digest, started=start, ended=time.monotonic(),
                          cpu_seconds=time.process_time(), prior=packet["last_attempt"])))


if __name__ == "__main__":
    _worker()
    raise SystemExit


def _obs_owner():
    import psutil
    owners = {c.pid for c in psutil.net_connections(kind="tcp")
              if c.status == "LISTEN" and c.laddr.port == 4456}
    if len(owners) != 1 or None in owners:
        raise PermissionError("OBS listener")
    obs = psutil.Process(owners.pop())
    if (Path(obs.exe()).resolve() != APP or APP.resolve() != APP
            or _sha(APP) != "e79066670cd8e8b95662f4cd417c4fa6f5b0c77e856a7b41c7de0e00059ba6f2"):
        raise PermissionError("OBS identity")
    return obs.pid, obs.create_time()


@contextlib.contextmanager
def _stats_boundary(home):
    # Python audit hooks cannot be removed. Disable this narrow guard on return.
    active = True
    connected = False

    def guard(event, args):
        nonlocal connected
        if not active:
            return
        if event == "socket.connect":
            if connected or args[1] != ("127.0.0.1", 4456):
                raise PermissionError("stats destination or redirect")
            connected = True
        if event == "socket.getaddrinfo" and args[0] != "127.0.0.1":
            raise PermissionError("stats DNS")
        if event == "open" and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC):
            if not Path(args[0]).resolve().is_relative_to(home):
                raise PermissionError("stats output")
        if event in ("subprocess.Popen", "os.system", "os.remove", "os.rename", "socket.bind",
                     "socket.sendto", "os.chmod"):
            raise PermissionError("stats scope")

    sys.addaudithook(guard)
    try:
        yield
        if not connected:
            raise PermissionError("no stats connection")
    finally:
        active = False


def _stats(home):
    """Only the D17(d) pinned helper may authenticate. Return selected counters."""
    original = HELPER.parents[1] / "evidence/obs-stats"
    if (not original.is_dir() or original.resolve() != original or HELPER.resolve() != HELPER
            or _sha(HELPER) != "44cf3aac87a60faeae3eb8828307551f9c1930fdbb05e04caf34e60fe554f61a"):
        raise PermissionError("portable stats helper")
    owner = _obs_owner()
    spec = importlib.util.spec_from_file_location("portable_stats", HELPER)
    module = importlib.util.module_from_spec(spec)
    with (_stats_boundary(home), contextlib.redirect_stdout(io.StringIO()),
          contextlib.redirect_stderr(io.StringIO())):
        spec.loader.exec_module(module)
        module.OUT = home
        if module.PORT != 4456:
            raise PermissionError("stats port")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            module.stats()
    payload = json.loads(out.getvalue())
    if payload["request"] != "GetStats" or _obs_owner() != owner:
        raise PermissionError("OBS change")
    return owner, {k: payload["response"][k] for k in (*FRAMES, "activeFps")}


@contextlib.contextmanager
def measurements(home):
    """Fresh window per attempt, rate-limited GetStats even at the final check."""
    import psutil
    import pynvml as nv

    cached = {}
    identity = None
    device = None
    initialized = False

    def read(final=False):
        nonlocal cached, identity, device, initialized
        if not initialized:
            nv.nvmlInit()
            initialized = True
            device = nv.nvmlDeviceGetHandleByIndex(0)
        if STOP.exists():
            raise InterruptedError
        age = time.monotonic() - cached.get("obs_at", -math.inf)
        if final or age >= 1.2:
            if age < 1.2:
                time.sleep(1.2 - age)
            if STOP.exists():
                raise InterruptedError
            before = time.monotonic()
            owner, stats = _stats(home)
            if identity is not None and identity != owner:
                raise PermissionError("OBS ownership changed")
            identity = owner
            cached = dict(obs_at=before, **stats)
        start = time.monotonic()
        cpu = psutil.cpu_percent(interval=.15)
        ram = psutil.virtual_memory()
        disk = psutil.disk_usage(str(home))
        vram = nv.nvmlDeviceGetMemoryInfo(device)
        return dict(at=start, cpu=cpu, ram_free=ram.available, ram_total=ram.total,
                    disk_free=disk.free, disk_total=disk.total, vram_free=vram.free,
                    vram_used=vram.used, vram_total=vram.total,
                    gpu=nv.nvmlDeviceGetUtilizationRates(device).gpu,
                    temp_c=nv.nvmlDeviceGetTemperature(device, nv.NVML_TEMPERATURE_GPU), **cached)

    read.source = "psutil, NVML and authenticated GetStats"
    try:
        yield read
    finally:
        if initialized:
            nv.nvmlShutdown()


def assess(row, previous=None):
    """Reject malformed data before evaluating pressure. Cached OBS is explicit."""
    now = time.monotonic()
    for k in ("at", "obs_at", "cpu", "gpu", "temp_c", "activeFps"):
        if type(row[k]) not in (float, int) or not math.isfinite(row[k]):
            raise ValueError(k)
    if not (0 <= now - row["at"] <= 1 and 0 <= now - row["obs_at"] <= 2
            and 0 <= row["cpu"] <= 100 and 0 <= row["gpu"] <= 100
            and 0 < row["temp_c"] <= 125 and 0 < row["activeFps"] <= 240):
        raise ValueError("stale or implausible reading")
    for k in (*FRAMES, "vram_used", "ram_free", "disk_free", "vram_free",
              "ram_total", "disk_total", "vram_total"):
        if type(row[k]) is not int or not 0 <= row[k] < 2**63:
            raise ValueError(k)
    for key in ("ram", "disk", "vram"):
        total = row[key + "_total"]
        if not total or row[key + "_free"] > total:
            raise ValueError(key)
    if row["vram_free"] + row["vram_used"] != row["vram_total"]:
        raise ValueError("VRAM accounting")
    if previous and (row["at"] <= previous["at"] or row["obs_at"] < previous["obs_at"]):
        raise ValueError("old sample")
    for total, skipped in zip(FRAMES[::2], FRAMES[1::2]):
        if row[skipped] > row[total]:
            raise ValueError("frame counts")
        if previous:
            frames = row[total] - previous[total]
            drops = row[skipped] - previous[skipped]
            fresh = row["obs_at"] > previous["obs_at"]
            if (not 0 <= drops <= frames or (frames and not fresh)
                    or (fresh and total == FRAMES[0] and not frames)):
                raise ValueError("OBS discontinuity")
            if drops:
                return skipped
    for k, low in FLOORS.items():
        if row[k] < low:
            return k
    for k, high in CEILINGS.items():
        if row[k] >= high:
            return k


def _run_attempt(driver, job, read, cancel):
    import continuation as c
    import processes

    home = driver.root
    history = driver.meta(job)["history"]
    rows = []
    started = time.monotonic()
    deadline = history[0]["deadline"] if history else started + JOB_SECONDS
    attempt = len(history) + 1

    active = None

    def fence(state="RUNNING"):
        if active:
            current = driver.s.get_job(job["id"])
            if (current["state"] != state or current["owner"] != job["owner"]
                    or current["generation"] != job["generation"]
                    or driver.meta(job)["lease"] != active or time.time() >= active["expires"]):
                return "STALE"
        if STOP.exists() or (cancel and cancel.is_set()):
            return "CANCEL"
        if time.monotonic() >= deadline:
            return "JOB_LIMIT"

    def guard(final=False):
        if reason := fence():
            return reason
        try:
            sample = read(final)
            pressure = assess(sample, rows[-1] if rows else None)
            rows.append(sample)
        except Exception as exc:
            return fence() or "UNKNOWN/" + type(exc).__name__
        return fence() or ("PRESSURE/" + pressure if pressure else None)

    reason = guard()
    if reason and reason not in ("CANCEL", "JOB_LIMIT"):
        driver.checkpoint(job, deferred=reason)
        return reason
    if job["state"] == "RETRY_READY":
        driver.s.transition(job["id"], "QUEUED")
    job = driver.s.claim(secrets.token_hex(16), job["id"])
    if not job:
        return "STALE"
    if reason or attempt > min(ATTEMPTS, driver.p["max_attempts"]) or any(e["pending"] for e in history):
        driver.finish(job, "BLOCKED", {"reason": reason or "reconcile history"})
        return reason or "BLOCKED"
    handoff = driver.renew(job, history)
    active = dict(owner=job["owner"], generation=job["generation"], pid=os.getpid(),
                  token=c._start_token(os.getpid()), expires=time.time() + JOB_SECONDS)
    entry = dict(attempt=attempt, deadline=deadline, pending=True, debit=0, model=None,
                 sensors=getattr(read, "source", "fixture only"))
    history.append(entry)
    driver.checkpoint(job, attempt=attempt, history=history, lease=active, deferred=None)

    def stop(reason):
        entry.update(pending=False, reason=reason, elapsed=time.monotonic() - started, samples=rows)
        retry = reason.startswith("PRESSURE/") and attempt < min(ATTEMPTS, driver.p["max_attempts"])
        driver.checkpoint(job, history=history, lease=None)
        driver.finish(job, "RETRY_READY" if retry else "BLOCKED", {"reason": reason})
        return reason

    receipt = home / "receipt.json"
    if receipt.exists():
        return stop("RECONCILE")
    # Confirm admission again after reservation, immediately before dispatch.
    reason = guard()
    if not reason:
        run = processes.owned_run(
            [str(PYTHON), "-IB", str(HERE / "resource_window.py")], home, environment(home),
            json.dumps(handoff), home / f"{attempt}.out", home / f"{attempt}.err",
            min(CHILD_SECONDS, deadline - time.monotonic()), guard)
        entry["process"] = run
        reason = run["stop_reason"] or ("CHILD_FAILED" if run["exit_code"] else guard(final=True))
        if not reason and run["elapsed_seconds"] >= CHILD_SECONDS:
            reason = "TIME_LIMIT"
    if reason:
        return reason if reason == "STALE" else stop(reason)

    driver.transition(job, "VERIFYING")
    pid, result = (home / f"{attempt}.out").read_text().splitlines()
    result = json.loads(result)
    if (not pid.isdigit() or result["rows"] != COUNT or result["sha256"] != FIXTURE_SHA
            or result["prior"] != attempt - 1 or result["cpu_seconds"] <= 0
            or not any(result["started"] < r["at"] < result["ended"] for r in rows)
            or rows[-1]["obs_at"] <= rows[0]["obs_at"]):
        return stop("UNVERIFIED")
    driver.transition(job, "REVIEWING")
    usage = dict(input_tokens=0, output_tokens=0, total_tokens=0, paid_usd=0,
                 gpu_minutes=None, unknowns=["whole-device samples cannot attribute GPU minutes"])
    rec = dict(work_id=home.name, status="PASS", scope="private SQL/hash only", sensors=entry["sensors"],
               routes_used=[{"kind": "local-sql-sha256"}],
               verdict=result, usage=usage, input_digest=c.binding(job["spec"]),
               frames_delta={k: rows[-1][k] - rows[0][k] for k in FRAMES}, attempt=attempt)
    entry.update(samples=rows, usage=usage, debit=c.usage(rec), elapsed=time.monotonic() - started)
    driver.checkpoint(job, history=history)
    assess(rows[-1])  # a delayed checkpoint must not outlive the final measurements
    if reason := fence("REVIEWING"):
        return reason if reason == "STALE" else stop(reason)
    c.receipt_effect.write_once(receipt, rec)
    entry.update(pending=False, sha256=_sha(receipt))
    driver.checkpoint(job, history=history, lease=None)
    driver.finish(job, "PROMOTED", {"sha256": entry["sha256"], "scope": "private SQL/hash only"})
    return "CREATED"


def run(home, cancel=None):
    """One call, at most one child. Only known pressure stops can retry."""
    preflight()
    if (Path(sys.executable) != PYTHON or Path.cwd().parent != PACKET
            or home.parent != Path.cwd() or home.resolve(strict=True) != home
            or not re.fullmatch("profile-[0-9a-f]{16}", Path.cwd().name)
            or not re.fullmatch("HX-W06-[0-9a-f]{16}", home.name)
            or set(os.environ) - {k.upper() for k in environment(Path.cwd())}):
        raise PermissionError("private packet only")
    import continuation as c
    driver = c.Driver(home)
    with contextlib.closing(driver.s), driver.lock.locked():
        spec = dict(name="w06", report="customer-count", base={"head": _sha(Path(__file__))},
                    fixture=FIXTURE_SHA, policy=c.binding(driver.p), attempts=ATTEMPTS,
                    seconds=CHILD_SECONDS, window=JOB_SECONDS, paid_usd=0)
        jid = driver.s.enqueue_once("hx/w06", spec)
        job = driver.s.get_job(jid)
        if (job["spec"] != spec or len(driver.s.jobs()) != 1 or driver.p != c.policy()
                or driver.s.get("hx/policy") != driver.p):
            raise PermissionError("foreign job or policy")
        if job["state"] == "PROMOTED":
            rp = home / "receipt.json"
            ok, _, rec = c.receipt_effect.validate_file(rp, home.name)
            last = driver.meta(job)["history"][-1]
            if (not ok or rec["input_digest"] != c.binding(spec) or last["pending"]
                    or _sha(rp) != job["result"]["sha256"] or last["sha256"] != job["result"]["sha256"]):
                raise ValueError("stale receipt")
            return "REPLAY"
        if job["state"] not in ("QUEUED", "RETRY_READY"):
            return "BLOCKED" if job["state"] == "BLOCKED" else "RECONCILE"
        with measurements(home) as read:
            return _run_attempt(driver, job, read, cancel)
