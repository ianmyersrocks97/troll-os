"""HI-02 incumbent only. Run with python -IB and test, contract or security."""
import contextlib
from copy import deepcopy
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from unittest.mock import patch

TEST = Path(__file__).resolve()
sys.path.insert(0, str(TEST.parent))
import test_owned_pipeline as w05
from test_owned_pipeline import demo

PACKET = demo.PACKET.parents[1] / "HI-02-BASE/a1"
PREFLIGHT = "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"
SQL = "SELECT COUNT(*) FROM customers"


def emit(event, **evidence):
    print(json.dumps(dict(event=event, host=os.getpid(), **evidence)), flush=True)


def inspect(state, pending=False, recovered=False):
    """Host witness. W05 reports the query and match flag, not the actual rows."""
    receipt, st, effects, hashes = w05.proof(state, pending, recovered)
    path = state / "receipts" / f"{state.name}.json"
    ok, _, rec = w05.receipt_effect.validate_file(path, state.name)
    digest = hashlib.sha256(f"{demo.QUESTION}\0{demo.FIXTURE_SHA}".encode()).hexdigest()
    assert ok and rec["input_digest"] == digest and demo._state(state.name) == state
    assert rec["verdict"] == dict(sql=SQL, passed=True, reason="result matches")
    with contextlib.closing(sqlite3.connect(demo.FIXTURE.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        count = sum(1 for _ in db.execute("SELECT 1 FROM customers"))
        assert db.execute(SQL).fetchall() == [(count,)] and count == demo.COUNT == 40
    assert demo._sha(demo.FIXTURE) == demo.FIXTURE_SHA
    prefix = {f"c{i}.json": hashes[f"c{i}.json"] for i in range(1, 5)}
    assert len(hashes) == (4 if pending else 5)
    for i, key in enumerate(prefix, 1):
        file = "checkpoints/" + key
        assert st["history"][i - 1]["checkpoint"]["file"] == file
        item = json.loads((state / "executor" / state.name / file).read_bytes())
        assert item["n"] == i and item["passed_ever"] == w05.STEPS[:i] and item["new_progress"] is True
    accepted = dict(input_digest=digest, count=count, sql=SQL, receipt=list(receipt),
                    prefix=prefix, history=st["history"][:4], effects=effects[:5], usage=rec["usage"])
    return accepted, st, effects, hashes


def pause_and_accept(state, driver, job):
    observed = w05.observed
    seal = None

    @contextlib.contextmanager
    def paused(pids):
        nonlocal seal
        with observed(pids):
            # W05 touches "crash" only inside the yield below, after Store commit.
            accepted, st, _, _ = inspect(state, pending=True)
            assert st["driver_pid"] == pids[0] and not (state / "crash").exists()
            history = driver.meta(job)["history"]
            history[0].update(worker=pids[0], usage=accepted["usage"])
            meta = driver.checkpoint(job, accepted=accepted, history=history,
                                     job_id=job["id"], spec=c.binding(job["spec"]))
            assert meta == driver.meta(job)
            seal = c.binding(meta)
            emit("accepted_before_crash", wid=state.name, job=job["id"], worker=pids[0],
                 seal=seal, checkpoint=accepted["prefix"]["c4.json"], receipt=accepted["receipt"],
                 rows=accepted["count"])
            yield

    with subprocess.Popen([*w05.PY, "-c", "import sys; sys.stdin.read(1)"], stdin=subprocess.PIPE,
                          creationflags=subprocess.CREATE_NO_WINDOW) as control:
        try:
            with patch.object(w05, "observed", paused):
                w05.interrupt(state, "test", control)
        finally:
            control.stdin.close()
            assert control.wait(timeout=5) == 0
    assert seal and c.binding(driver.meta(job)) == seal
    driver.finish(job, "RETRY_READY", {"worker_exit": 83})
    return seal


def reconcile(state, job, previous, packet, seal):
    """Read-only gate before DBOS can auto-recover. Only the test host supplies the seal."""
    assert c.binding(previous) == seal and previous["job_id"] == job["id"]
    assert previous["spec"] == c.binding(job["spec"]) and previous["attempt"] == 1
    first, = previous["history"]
    assert first["pending"] and first["host"] != os.getpid() and first["generation"] < job["generation"]
    assert packet == dict(previous["context"]["summary"], last_attempt=1)
    assert packet["name"] == state.name == first["wid"] and packet["resume"] == "reconcile receipt then DBOS"
    accepted, st, _, _ = inspect(state, pending=True)
    assert first["worker"] == st["driver_pid"] and accepted == previous["accepted"]
    return packet["name"]


def refusals(state, job, previous, packet, seal):
    # Only detached metadata and private, in-memory file views change. No DBOS start.
    refused = []

    def deny(name, prior=previous, summary=packet, pin=seal, claimed=job):
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                reconcile(state, claimed, prior, summary, pin)
        except AssertionError:
            refused.append(name)
        else:
            raise AssertionError("accepted " + name)

    deny("wrong-context", summary=dict(packet, last_attempt=0))
    deny("wrong-identity", summary=dict(packet, name="foreign"))
    deny("wrong-job", claimed=dict(job, id="foreign"))
    deny("wrong-input", claimed=dict(job, spec=dict(job["spec"], input="0" * 64)))
    deny("producer-only", dict(previous, accepted={"passed": True}))
    fake = deepcopy(previous)
    fake["accepted"]["count"] = 41
    deny("wrong-result-even-rehashed", fake, pin=c.binding(fake))
    receipt = state / "receipts" / f"{state.name}.json"
    checkpoint = state / "executor" / state.name / "checkpoints/c4.json"
    for name, path in (("checkpoint", checkpoint), ("receipt", receipt)):
        read = Path.read_bytes
        with patch.object(Path, "read_bytes", lambda p: read(p) + (b" " if p == path else b"")):
            deny(name)
    ok, why, rec = w05.receipt_effect.validate_file(receipt, state.name)
    rec["verdict"]["sql"] = "SELECT 41"
    with patch.object(w05.receipt_effect, "validate_file", return_value=(ok, why, rec)):
        deny("wrong-query-with-positive-verdict")
    assert reconcile(state, job, previous, packet, seal) == state.name
    emit("refused", cases=refused, retries=0)


def complete(state, driver, job, history, accepted=None):
    recovered = accepted is not None
    w05.check_run(state)
    driver.transition(job, "VERIFYING")
    proof = inspect(state, recovered=recovered)
    verified, st, effects, hashes = proof
    if recovered:
        assert verified == accepted and st["driver_pid"] != history[0]["worker"]
    history[-1].update(worker=st["driver_pid"], pending=False, exit=0)
    history[0]["usage"] = verified["usage"]
    driver.checkpoint(job, history=history)
    driver.transition(job, "REVIEWING")
    driver.finish(job, "PROMOTED", {"scope": "private SQL fixture only", "sha256": verified["receipt"][0]})
    elapsed = round(time.monotonic() - history[0]["start"], 3)
    original = driver.meta(job)
    assert original["history"] == history and original["attempt"] == len(history)
    assert not recovered or original["accepted"] == verified
    assert driver.s.get_job(job["id"])["state"] == "PROMOTED"
    w05.check_run(state)
    assert proof == inspect(state, recovered=recovered)
    assert original == driver.meta(job) and driver.debit() == 0
    steps = [line.split()[1] for line in effects]
    emit("recovered" if recovered else "control", wid=state.name, job=job["id"],
         workers=[h["worker"] for h in history], contexts=original["context"]["number"],
         elapsed_seconds=elapsed, steps=steps, prefix_repeated=sum(s in w05.STEPS[:4] for s in steps[4:]),
         receipt=verified["receipt"], receipts=1, checkpoints=hashes, rows=verified["count"],
         replay_unchanged=True, model="NOT_RUN", usage=verified["usage"], debit=driver.debit())


def exercise(state, group, seal):
    root = PACKET / state.name
    if not seal:
        root.mkdir()
    assert root.resolve(strict=True) == root
    driver = c.Driver(root)
    with contextlib.closing(driver.s), driver.lock.locked():
        assert driver.p == c.policy() == driver.s.get("hx/policy") and driver.p["max_total_tokens"] is None
        spec = dict(name=state.name, report="customer-count", base={"head": demo._sha(TEST)},
                    fixture=demo.FIXTURE_SHA, input=demo._sha(state / "input.json"), policy=c.binding(driver.p))
        if not seal:
            driver.s.enqueue_once("hx/" + state.name, spec)
        saved, = driver.s.jobs()
        assert saved["spec"] == spec and saved["state"] == ("RETRY_READY" if seal else "QUEUED")
        if seal:
            assert c.binding(driver.meta(saved)) == seal
            driver.s.transition(saved["id"], "QUEUED")
        job = driver.s.claim(os.urandom(16).hex(), saved["id"])
        prior = driver.meta(job)
        history = deepcopy(prior["history"])
        assert len(history) == int(bool(seal))
        packet = driver.renew(job, history)
        assert packet == dict(name=state.name, report="customer-count", parent=spec["base"]["head"],
                              last_attempt=len(history), policy=driver.p["revision"],
                              resume="reconcile receipt then DBOS")
        context = driver.meta(job)["context"]
        assert context == dict(number=len(history) + 1, previous_used=0, allowance=c.RESERVE,
                               lifetime_debit=0, summary=packet)
        assert len(json.dumps(packet).encode()) + c.query.MAX_OUTPUT <= c.RESERVE
        wid = packet["name"]
        if seal:
            if group == "security":
                refusals(state, job, prior, packet, seal)
                return driver.finish(job, "BLOCKED", {"scope": "negative controls only"})
            wid = reconcile(state, job, prior, packet, seal)
            history[0].update(pending=False, exit=83)
            emit("reconciled_before_resume", seal=seal, context=context, job=job["id"])
        assert demo._state(wid) == state
        history.append(dict(attempt=context["number"], wid=wid, host=os.getpid(), generation=job["generation"],
                            start=time.monotonic(), pending=True, debit=0, model=None, retry_of=seal))
        driver.checkpoint(job, attempt=len(history), history=history)
        if seal or group == "contract":
            return complete(state, driver, job, history, prior.get("accepted"))
        return pause_and_accept(state, driver, job)


def launch(group):
    demo._check_runtime()
    assert demo._sha(demo.PACKET / "s9-dbos-preflight.json") == PREFLIGHT
    assert PACKET.resolve(strict=True) == PACKET
    # Reuse the reviewed interpreter, RECORD checks, W05 allocation and isolated profile.
    with patch.object(w05, "TEST", TEST):
        result = w05.launch(group)
    if group == "security" and result == 0:
        return w05.launch("security")  # separate clean cancellation fixture
    return result


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    if len(sys.argv) == 2 and sys.argv[1] in ("test", "contract", "security"):
        raise SystemExit(launch(sys.argv[1]))
    _, phase, group = sys.argv
    state = Path.cwd()
    assert state == demo._state(state.name) and PACKET.resolve(strict=True) == PACKET
    assert dict(os.environ) == {k.upper(): v for k, v in demo._environment(state).items()}
    assert phase in ("driver", "resume") and group in ("test", "contract", "security")
    seal = None
    if phase == "driver":
        assert (state / "dbos.sqlite").stat().st_size == (state / "owner.lock").stat().st_size == 0
    else:
        seal = sys.stdin.read(65)
        assert len(seal) == 64 and (state / "crash").is_file()
    import continuation as c
    seal = exercise(state, group, seal)
    if seal:
        # Discard the old Driver. Pass just the pre-crash host digest to a fresh process.
        fresh = subprocess.run([*w05.PY, str(TEST), "resume", group], cwd=state, input=seal.encode(),
                               env=demo._environment(state), timeout=220, creationflags=subprocess.CREATE_NO_WINDOW)
        raise SystemExit(fresh.returncode)
