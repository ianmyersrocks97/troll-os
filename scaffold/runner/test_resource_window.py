"""Run from the worktree root with python -IB and test, contract or security."""
import contextlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import resource_window as w


def launch(mode):
    # Recheck the installed RECORD pins independently of the user's environment.
    w.preflight()
    packages = w.PYTHON.parents[1] / "Lib/site-packages"
    for packet, name, pin in (
        ("W05", "s9-dbos-preflight.json", "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"),
        ("W06", "s9-resources-preflight.json", "9d5b14bfe516a0740f24cf9cd27be14ceebe1fd8528c7ba29cedbee8a0966b8f"),
    ):
        path = w.PACKET.parents[1] / packet / "a1" / name
        assert w._sha(path) == pin
        for dist, item in json.loads(path.read_bytes())["records"].items():
            if "version" in item:
                dist = dist.replace("-", "_") + "-" + item["version"] + ".dist-info"
            assert w._sha(packages / dist / "RECORD") == item.get("record", item.get("record_hash"))
    profile = w.PACKET / ("profile-" + secrets.token_hex(8))
    profile.mkdir()
    print(mode, profile.name, flush=True)
    return subprocess.run([str(w.PYTHON), "-IB", str(Path(__file__).resolve()), mode],
                          cwd=profile, env=w.environment(profile), timeout=60).returncode


def scope(event, args):
    """Constrain the trusted harness to private state and the authorized helper."""
    if event == "socket.connect" and args[1] != ("127.0.0.1", 4456):
        raise PermissionError("network")
    if event == "socket.getaddrinfo" and args[0] != "127.0.0.1":
        raise PermissionError("DNS")
    if event in ("socket.bind", "socket.sendto", "os.system", "os.spawn", "os.exec"):
        raise PermissionError("scope")
    if event == "subprocess.Popen" and (args[0] not in (None, str(w.PYTHON)) or
            args[1] != subprocess.list2cmdline([str(w.PYTHON), "-IB", str(HERE / "resource_window.py")])):
        raise PermissionError("command")
    if event == "open" and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC):
        if not isinstance(args[0], int) and not Path(args[0]).resolve().is_relative_to(Path.cwd()):
            raise PermissionError("external write")


def scratch():
    home = Path.cwd() / ("HX-W06-" + secrets.token_hex(8))
    home.mkdir()
    return home


def snapshot(home):
    driver = c.Driver(home)
    with contextlib.closing(driver.s), driver.lock.locked():
        job, = driver.s.jobs()
        assert driver.p == c.policy() and driver.p["max_total_tokens"] is None
        return job, driver.meta(job), driver.debit()


def test():
    home = scratch()
    started = time.monotonic()
    status = w.run(home)
    assert status == "CREATED", status
    elapsed = time.monotonic() - started
    job, meta, debit = snapshot(home)
    entry, = meta["history"]
    process = entry["process"]
    assert job["state"] == "PROMOTED" and not entry["pending"] and debit == 0
    assert process["exit_code"] == 0 and process["stop_reason"] is None
    assert "Windows" in process["tree_control"] and process["elapsed_seconds"] < w.CHILD_SECONDS
    assert (home / "1.err").stat().st_size == 0
    receipt = home / "receipt.json"
    before = receipt.stat()
    rec = json.loads(receipt.read_bytes())
    assert "authenticated GetStats" in rec["sensors"] == entry["sensors"]
    assert rec["usage"] == entry["usage"] and c.usage(rec) == 0 and rec["verdict"]["rows"] == 40
    rows = entry["samples"]
    assert len(rows) >= 5 and any(rec["verdict"]["started"] < r["obs_at"] <
                                  rec["verdict"]["ended"] for r in rows)
    assert rec["frames_delta"]["renderTotalFrames"] > 0
    assert rec["frames_delta"]["outputSkippedFrames"] == rec["frames_delta"]["renderSkippedFrames"] == 0
    with patch.object(w, "measurements", side_effect=AssertionError("reissued")):
        assert w.run(home) == "REPLAY"
    assert snapshot(home) == (job, meta, debit) and receipt.stat().st_mtime_ns == before.st_mtime_ns
    assert len(list(home.glob("*.out"))) == len(list(home.glob("receipt*.json"))) == 1
    ranges = {k: [min(r[k] for r in rows), max(r[k] for r in rows)]
              for k in (*w.FLOORS, *w.CEILINGS, "vram_used")}
    print(json.dumps(dict(home=home.name, job=job["state"], replay="no reissue",
                          sensors=rec["sensors"], samples=len(rows), obs_reads=len(set(r["obs_at"] for r in rows)),
                          whole_host_min_max=ranges, obs_delta=rec["frames_delta"],
                          usage=rec["usage"], wall_seconds=elapsed, cpu_seconds=rec["verdict"]["cpu_seconds"],
                          child_seconds=process["elapsed_seconds"], context=meta["context"],
                          debit=debit, sha256=entry["sha256"]), sort_keys=True))


def fake():
    time.sleep(.025)  # exceed Windows monotonic clock granularity
    now = time.monotonic()
    return dict(at=now, obs_at=now, cpu=10, gpu=5, temp_c=42, ram_free=5 << 30,
                ram_total=16 << 30, disk_free=8 << 30, disk_total=20 << 30, vram_free=1 << 30,
                vram_total=8 << 30, vram_used=7 << 30, renderSkippedFrames=0,
                outputSkippedFrames=0, outputTotalFrames=0, renderTotalFrames=time.monotonic_ns(),
                activeFps=60)


def checked_kill(home, reason):
    job, meta, debit = snapshot(home)
    n = meta["attempt"]
    pid = int((home / f"{n}.out").read_text().splitlines()[0])
    proc = meta["history"][-1]["process"]
    print("worker alive", psutil.pid_exists(pid), "stop", proc["stop_reason"], "exit", proc["exit_code"])
    assert not psutil.pid_exists(pid) and proc["stop_reason"] == reason
    assert debit == 0 and not meta["history"][-1]["pending"] and not (home / "receipt.json").exists()
    print("fixture sensor, real worker", reason, "child gone", proc["elapsed_seconds"], job["state"])
    return job, meta


def contract():
    home = scratch()
    with patch.object(w, "CHILD_SECONDS", .65):
        reason = w.run(home)
        assert reason == "TIME_LIMIT", reason
        job, meta = checked_kill(home, "TIME_LIMIT")
        assert job["state"] == "BLOCKED" and meta["context"]["allowance"] == c.RESERVE
        assert w.run(home) == "BLOCKED" and snapshot(home)[1] == meta
    driver = c.Driver(home)
    with contextlib.closing(driver.s), driver.lock.locked():
        try:
            driver.renew(dict(job, spec=dict(job["spec"], name="x" * c.RESERVE)), meta["history"])
        except ValueError as exc:
            assert "oversized handoff" in str(exc)
        else:
            raise AssertionError("oversized context")
        assert driver.meta(job) == meta
    # Exercise the attempt ceiling using two real pressure yields.
    home = scratch()
    for n in (1, 2):
        with pressure(home, n):
            assert w.run(home) == "PRESSURE/temp_c"
        job, meta = checked_kill(home, "PRESSURE/temp_c")
        assert meta["attempt"] == meta["context"]["number"] == n
        assert meta["context"]["summary"]["last_attempt"] == n - 1
    assert job["state"] == "BLOCKED" and w.run(home) == "BLOCKED"
    assert len(list(home.glob("*.out"))) == w.ATTEMPTS
    print("oversized handoff refused, context renewed, attempts exhausted", meta["context"])


def pressure(home, n=1, cancel=None):
    def read(final):
        path = home / f"{n}.out"
        row = fake()
        if path.exists() and path.stat().st_size:
            if cancel is None:
                row["temp_c"] = 82
            else:
                cancel.set()
        return row
    return patch.object(w, "measurements", return_value=contextlib.nullcontext(read))


def security():
    home = scratch()
    cases = [dict(cpu=v) for v in (float("nan"), float("inf"), -1, 101, True, None, "0", 90)]
    cases += [dict(ram_free=0), dict(disk_free=1), dict(vram_free=0, vram_used=8 << 30),
              dict(gpu=30), dict(temp_c=0), dict(temp_c=81), dict(at=time.monotonic() - 10),
              dict(obs_at=time.monotonic() + 60), dict(obs_at=0), dict(outputSkippedFrames=1),
              dict(renderTotalFrames=1.5), dict(activeFps=0), dict(vram_used=0)]
    for bad in cases:
        with patch.object(w, "measurements", return_value=contextlib.nullcontext(
                lambda final: {**fake(), **bad})):
            assert w.run(home).startswith(("PRESSURE/", "UNKNOWN/"))
    def offline(final):
        raise OSError
    for read in (offline, lambda final: {}):
        with patch.object(w, "measurements", return_value=contextlib.nullcontext(read)):
            assert w.run(home).startswith("UNKNOWN/")
    assert not list(home.glob("*.out")) and not snapshot(home)[1]["history"]
    print("fixture controls, prelaunch denials", len(cases) + 2)
    with pressure(home):
        assert w.run(home) == "PRESSURE/temp_c"
    assert checked_kill(home, "PRESSURE/temp_c")[0]["state"] == "RETRY_READY"
    assert w.run(home) == "CREATED" and w.run(home) == "REPLAY"
    job, meta, debit = snapshot(home)
    assert meta["attempt"] == 2 and debit == 0 and meta["context"]["number"] == 2
    assert len(list(home.glob("receipt*.json"))) == 1
    assert json.loads((home / "receipt.json").read_bytes())["sensors"] == "fixture only"
    print("recovered under fixture headroom, real work with a single receipt")
    home = scratch()
    cancel = threading.Event()
    with pressure(home, cancel=cancel):
        assert w.run(home, cancel) == "CANCEL"
    assert checked_kill(home, "CANCEL")[0]["state"] == "BLOCKED"
    assert w.run(home) == "BLOCKED"
    home = scratch()
    assert w.run(home, cancel) == "CANCEL" and w.run(home) == "BLOCKED"
    assert not list(home.glob("*.out"))
    home = scratch()
    checkpoint = c.Driver.checkpoint
    def interrupt(driver, job, **changes):
        out = checkpoint(driver, job, **changes)
        if "lease" in changes:
            driver.transition(job, "RETRY_READY")
        return out
    with patch.object(c.Driver, "checkpoint", interrupt):
        assert w.run(home) == "STALE"
    assert not list(home.glob("*.out")) and w.run(home) == "BLOCKED"
    print("stale owner refused, unresolved reservation blocked")

    # Lose the actual Store lease after verification, immediately before publication.
    home = scratch()
    def expire(driver, job, **changes):
        out = checkpoint(driver, job, **changes)
        if driver.s.get_job(job["id"])["state"] == "REVIEWING" and out.get("lease"):
            checkpoint(driver, job, lease=dict(out["lease"], expires=0))
        return out
    with patch.object(c.Driver, "checkpoint", expire):
        assert w.run(home) == "STALE"
    assert w.run(home) == "RECONCILE" and not (home / "receipt.json").exists()
    print("expired lease at publication, no receipt, no replay")


if __name__ == "__main__":
    mode, = sys.argv[1:]
    if mode not in ("test", "contract", "security"):
        raise ValueError("unknown check")
    if Path.cwd() == w.ROOT:
        raise SystemExit(launch(mode))
    w.preflight()
    assert Path.cwd().parent == w.PACKET and Path.cwd().resolve() == Path.cwd()
    assert Path(sys.executable) == w.PYTHON and not any(k.startswith("HIVE_") for k in os.environ)
    assert not set(os.environ) - {k.upper() for k in w.environment(Path.cwd())}
    sys.addaudithook(scope)
    import psutil
    import continuation as c
    if mode == "test":
        test()
    else:
        with patch.object(w, "measurements", side_effect=lambda home: contextlib.nullcontext(lambda final: fake())):
            (contract if mode == "contract" else security)()
    print("OK", mode)
