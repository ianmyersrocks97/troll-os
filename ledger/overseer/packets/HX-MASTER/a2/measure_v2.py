"""W33 evidence-only observer for W19. No changes to the runner, fixtures or acceptance."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sys
import time
from datetime import datetime, timezone

ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
PACKET = ROOT / "ledger/overseer/packets/HX-MASTER/a2"
HERE = PACKET
SCRIPT = HERE / "measure_v2.py"
RUNNER = ROOT / "scaffold/runner"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
W19 = RUNNER / "test_paired_trial.py"
BASE = "610336a7ad17d7ae6ee9b6af1db688d3a36e8d8c"
PIN = "66b0e4405f80d97b705ab780c0082cbf250fdead4d999dae08dbcdf9f9fc70b6"


def utc():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stop():
    return any(os.path.lexists(p / "STOP") for p in (ROOT, ROOT / "ledger/overseer", PACKET, HERE, Path.cwd(), ROOT/"profile", ROOT/"profile/state", ROOT/"ledger/overseer/packets/W33-METER/a1"))


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def aggregate(connections):
    """Absent observations are unknown. A retry consumes bytes but keeps its original content key."""
    if len(connections) != 2 or any(row is None for row in connections):
        return dict(attempts=None, input_bytes=None, copied=None, distinct_inputs=None, retries=None)
    attempts, sizes = set(), {}
    for row in connections:
        attempt = row["attempt"]
        key = (row["operation"], row["input_sha256"])
        if attempt in attempts or sizes.setdefault(key, row["input_bytes"]) != row["input_bytes"]:
            raise ValueError("duplicate or inconsistent attribution")
        attempts.add(attempt)
    assert attempts == {1, 2}
    values = [row.get("copied") for row in connections]
    if any(v is not None and (type(v) is not int or v < 0) for v in values):
        raise ValueError("invalid byte count")
    return dict(attempts=2, input_bytes=sum(row["input_bytes"] for row in connections),
                copied=None if None in values else sum(values),
                distinct_inputs=len(sizes), distinct_input_bytes=sum(sizes.values()), retries=2-len(sizes))


def one_claim(claims):
    """Reject replay even when a reference, label or peer changes."""
    seen = set()
    for row in claims:
        key = (row["operation"], row["input_sha256"])
        if key in seen:
            raise ValueError("duplicate attribution")
        seen.add(key)
    return len(seen)


def expect_refusal(fn, rows):
    try:
        fn(rows)
    except ValueError:
        return True
    raise AssertionError("duplicate attribution accepted")


def controls(p):
    # No TLS session or network. The marker exercises the original post-bootstrap branch only.
    pipe = p.Pipe(None, None, forward=True)
    assert pipe.hop(b"bootstrap") == b"bootstrap" and pipe.copied == 0
    pipe.tls = object()
    counts = []
    for block in (b"abc", bytes(range(128)), b"12345"):
        start = pipe.copied
        assert pipe.hop(block) == block
        counts.append(pipe.copied-start)
    assert counts == [3, 128, 5] and pipe.copied == 136
    return dict(kind="synthetic framing control, no transport", pre_tls_copied=0,
                hop_deltas=counts, copied=pipe.copied)


class Observe:
    """Listen to calls and returns in the driver thread, retaining only scalar counts and public hashes."""
    def __init__(self, trial):
        self.trial = trial
        self.active = False
        self.rows = []
        self.identities = {}
        self.windows = {}
        self.progress = {}

    def __call__(self, frame, event, result):
        if event not in ("call", "return"):
            return
        code = frame.f_code
        if code is self.trial.recovery.__code__:
            if event == "call":
                assert not self.active and not self.rows and not stop()
                self.active = True
                self.started = time.perf_counter_ns()
            else:
                self.active = False
                self.elapsed_ns = time.perf_counter_ns() - self.started
                # Each connection has exited its original context, including the fresh peer's close.
                for index, (name, attempt) in enumerate((("old","first"), ("active","fresh"))):
                    scope = frame.f_locals
                    pipe, att = scope[name], scope[attempt]
                    row = self.rows[index]
                    assert self.identities[id(pipe)] == index and pipe.child.poll() is not None
                    row.update(tx=pipe.tx, rx=pipe.rx, copied=pipe.copied, forward=pipe.forward,
                               attempt=att.entry["attempt"], input_bytes=att.entry["input_bytes"],
                               job_hash=hashlib.sha256(att.task.jid.encode()).hexdigest(),
                               generation=att.job["generation"],
                               owner_hash=hashlib.sha256(att.job["owner"].encode()).hexdigest(),
                               receipt=att.entry.get("sha256"), reason=att.entry.get("reason"),
                               operation=att.task.request["operation"], input_sha256=att.task.spec["digest"],
                               work_bytes=self.windows[index][1]-self.windows[index][0])
                assert not self.progress and len(self.rows) == 2
            return
        if not self.active:
            return
        p = self.trial.p
        if code is p.Pipe.hop.__code__:
            pipe = frame.f_locals["self"]
            if event == "call":
                assert not stop()
                index = self.identities.setdefault(id(pipe), len(self.identities))
                if index == len(self.rows):
                    assert pipe.copied == 0 and index < 2
                    self.rows.append(dict(connection=index+1, frames=[]))
                caller = frame.f_back.f_code
                assert caller in (p.Pipe.send.__code__, p.Pipe.receive.__code__)
                side = "tx" if caller is p.Pipe.send.__code__ else "rx"
                self.progress[id(frame)] = index, side, pipe.copied, len(frame.f_locals["block"])
            else:
                index, side, before, size = self.progress.pop(id(frame))
                assert len(result) == size
                self.rows[index]["frames"].append([side, size, pipe.copied-before])
        elif code is self.trial.dispatch.__code__ and event == "call":
            pipe = frame.f_locals["pipe"]
            self.windows.setdefault(self.identities[id(pipe)], [pipe.tx+pipe.rx])
        elif code is p.Attempt.answer.__code__ and event == "return":
            pipe = frame.f_locals["pipe"]
            self.windows[self.identities[id(pipe)]].append(pipe.tx+pipe.rx)


def checked(rows):
    assert len(rows) == 2
    for number, row in enumerate(rows, 1):
        assert row["connection"] == row["attempt"] == number and row["forward"] is False
        assert row["operation"] == "file_checksum" and row["input_bytes"] == 128
        assert row["input_sha256"] == hashlib.sha256(bytes(range(128))).hexdigest()
        assert 0 < row["work_bytes"] < row["tx"] + row["rx"]
        assert row["frames"] and all(d in ("tx","rx") and 0 < n <= 8192 and copied == 0
                                     for d,n,copied in row["frames"])
        for direction in ("tx","rx"):
            assert row[direction] == sum(n+2 for d,n,_ in row["frames"] if d == direction) > 0
        assert row["copied"] == sum(delta for _,_,delta in row["frames"]) == 0
    a, b = rows
    assert a["job_hash"]==b["job_hash"] and a["owner_hash"]!=b["owner_hash"]
    assert a["generation"]<b["generation"] and not a["receipt"] and a["reason"]=="disconnect"
    assert re.fullmatch("[a-f0-9]{64}",b["receipt"]) and b["reason"] is None
    totals = aggregate(rows)
    assert totals == dict(attempts=2, input_bytes=256, copied=0, distinct_inputs=1,
                          distinct_input_bytes=128, retries=1)
    missing = dict(b)
    del missing["copied"]
    assert aggregate([a, missing])["copied"] is None
    assert aggregate([None, b])["copied"] is None
    assert aggregate([dict(a, copied=None), b])["copied"] is None
    other = dict(b, input_sha256=hashlib.sha256(bytes(reversed(range(128)))).hexdigest())
    two = aggregate([a, other])
    assert two["distinct_inputs"] == one_claim([a, other]) == 2 and two["retries"] == 0
    return dict(measured=totals, missing_copy_counter=None, missing_connection_total=None,
                duplicate_attempt_refused=expect_refusal(aggregate, [a,a]),
                duplicate_content_refused=expect_refusal(one_claim, [a,dict(b, label="alias")]),
                synthetic_distinct_control=two["distinct_inputs"])


def private(trial):
    assert sys.flags.no_site and Path.cwd().parent == trial.PACKET
    watcher = Observe(trial)
    assert sys.getprofile() is None
    sys.setprofile(watcher)
    try:
        # Unmodified W19 performs its Job, DACL, environment, audit, worker and contract checks.
        trial.inside("_contract")
    finally:
        sys.setprofile(None)
    assert not stop() and not watcher.active
    result = dict(connections=watcher.rows, recovery_ns=watcher.elapsed_ns,
                  checks=checked(watcher.rows), positive_copy_control=controls(trial.p))
    with Path("observations.json").open("xb") as stream:
        stream.write(canonical(result))


def hashes(trial):
    return {str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path):sha(path)
            for path in (SCRIPT, PYTHON, W19, RUNNER/"paired_trial.py", RUNNER/"processes.py",
                         ROOT/"requirements.lock", ROOT/"pins.yaml")}


def run(trial, name):
    import processes
    assert Path.cwd() == ROOT and re.fullmatch(r"run-[0-9]{2}\.json", name) and not stop()
    target = HERE / name
    assert not os.path.lexists(target)
    home = trial.PACKET / ("profile-" + secrets.token_hex(8))
    argv = [str(PYTHON), "-IB", "-S", str(SCRIPT), "_measure"]
    result = dict(schema="hx-w33-recovery-v2", base=BASE, started_utc=utc(), inputs=hashes(trial),
                  command=[str(PYTHON), "-IB", str(SCRIPT), name], cwd=str(ROOT), child=argv,
                  scope="same-host W19 public fixture only, direct driver process pipes",
                  historical_recovery_copy_bytes=dict(before=None, after=None),
                  historical_unknown_reason="W27-SIM recovery observations were absent",
                  credits_issued=0, worker_command=[str(PYTHON), "-IB", "-S", str(W19), "_worker"])
    assert not stop()
    trial.create_home(home)
    try:
        trial.plain(home)
        assert not stop()
        run = processes.owned_run(argv, home, trial.environment(home), "", home/"out", home/"err",
                                  68, lambda: "STOP" if stop() else None)
        assert not stop()
        lines = (home/"out").read_text().splitlines()
        assert all(re.fullmatch(r"(PASS|FAIL|COUNT|PAIR) [a-z0-9= ._,-]{1,350}", s) for s in lines)
        result.update(exit_code=run["exit_code"], reason=run["stop_reason"], elapsed_s=run["elapsed_seconds"],
                      owner=run["tree_control"], stdout_sha256=run["stdout"]["sha256"],
                      stderr_bytes=run["stderr"]["bytes"], checks_w19=lines)
        if run["exit_code"] == 0 and not run["stop_reason"] and run["stderr"]["bytes"] == 0:
            assert "Windows" in run["tree_control"] and lines[-1] == "PASS contract"
            assert "COUNT disconnect 1 attempts 2 accepted 1 receipts 1 bytes 256 retry 1 stale_rejected 1" in lines
            raw = (home/"observations.json").read_bytes()
            result["trial"] = json.loads(raw)
            result["trial_sha256"] = hashlib.sha256(raw).hexdigest()
            assert result["trial"]["checks"] == checked(result["trial"]["connections"])
    finally:
        assert home.parent == trial.PACKET and re.fullmatch(r"profile-[a-f0-9]{16}", home.name)
        trial.plain(home)
        shutil.rmtree(home)
    assert not home.exists() and not stop() and result["inputs"] == hashes(trial)
    result.update(cleaned=True, ended_utc=utc(), status="PASS" if "trial" in result else "FAIL")
    with target.open("xb") as stream:
        stream.write(json.dumps(result, indent=2, sort_keys=True).encode("ascii") + b"\n")
    print(result["status"], name, sha(target), result["elapsed_s"])
    assert result["status"] == "PASS"


def verify(trial, name):
    assert Path.cwd() == ROOT and re.fullmatch(r"run-[0-9]{2}\.json", name)
    path = HERE / name
    trial.plain(path)
    data = json.loads(path.read_bytes())
    assert data["inputs"] == hashes(trial) and data["base"] == BASE
    assert data["status"] == "PASS" and data["exit_code"] == data["stderr_bytes"] == data["credits_issued"] == 0
    assert data["cleaned"] and data["checks_w19"][-1] == "PASS contract"
    assert data["historical_recovery_copy_bytes"] == dict(before=None, after=None)
    sample = data["trial"]
    assert hashlib.sha256(canonical(sample)).hexdigest() == data["trial_sha256"]
    assert sample["checks"] == checked(sample["connections"]) and sample["recovery_ns"] > 0
    assert sample["positive_copy_control"]["hop_deltas"] == [3,128,5]
    assert sample["positive_copy_control"]["copied"] == 136
    print("PASS", sha(path), sample["checks"]["measured"])


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode or stop():
        raise SystemExit(2)
    assert Path(__file__).resolve() == SCRIPT and Path(sys.executable) == PYTHON and sha(W19) == PIN
    sys.path.insert(0, str(RUNNER))
    import test_paired_trial as trial
    trial.preflight()
    trial.plain(HERE)
    if sys.argv[1:] == ["_measure"]:
        try:
            private(trial)
        except BaseException as exc:
            frames, tb = [], exc.__traceback__
            while tb:
                frames.append(str(tb.tb_lineno))
                tb = tb.tb_next
            print("FAIL", type(exc).__name__.lower(), ",".join(frames))
            raise SystemExit(1) from None
    elif len(sys.argv) == 3 and sys.argv[1] == "verify":
        verify(trial, sys.argv[2])
    else:
        name, = sys.argv[1:]
        run(trial, name)
