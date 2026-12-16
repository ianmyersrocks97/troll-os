"""Observe a real program, revoke via a second HIVE connection, then reopen the job."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import subprocess
import sys
from threading import Event
import time
from unittest.mock import patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adapters import OPS, Trial, Withdrawn, pinned_store, private_home, require, withdraw


def refused(action):
    try:
        action()
    except (ValueError, PermissionError):
        return
    raise AssertionError("unexpected success")


def run_case(capability, phase):
    op = OPS[capability]
    token = uuid.uuid4().hex
    home = private_home(token, create=True)
    with closing(Trial(home)) as task:
        job = task.submit(capability, op.seat, "revoke")
        other = task.submit(capability, op.seat, "recover")
        unrelated = task.get(other)
        Store = pinned_store()
        launched = Event()
        ready = Event()
        children = []
        popen = subprocess.Popen

        def observe(argv, *args, **kwargs):
            child = popen(argv, *args, **kwargs)
            if ("-version" not in argv and "--version" not in argv
                    and (argv[-1] == "verify") == (phase == "reopen")):
                children.append(child)
                launched.set()
            return child

        def operator():
            with closing(Store(home)) as store:
                ready.set()
                require(launched.wait(60), "provider did not run")
                child, = children
                row = store.get("media/" + job)
                lease = row["lease"]
                refused(lambda: withdraw(store, job, "unknown", lease))
                refused(lambda: withdraw(store, job, op.seat, "0"*32))
                refused(lambda: withdraw(store, other, op.seat, lease))
                require(child.poll() is None and row == store.get("media/" + job), "not live")
                start = time.perf_counter()
                withdrawn = withdraw(store, job, op.seat, lease)
                require(withdrawn == withdraw(store, job, op.seat, lease), "duplicate moved cursor")
                return start, row, withdrawn

        with ThreadPoolExecutor(max_workers=1) as pool:
            control = pool.submit(operator)
            require(ready.wait(10), "control not ready")
            with patch.object(subprocess, "Popen", observe):
                try:
                    task.dispatch(job, op.seat)
                except Withdrawn:
                    stopped = time.perf_counter()
                else:
                    raise AssertionError("revocation did not interrupt dispatch")
            start, active, withdrawn = control.result(timeout=10)
        child, = children
        require(child.poll() not in (None, 0), "program was not terminated")
        require(not (home/job/op.output).exists(), "withdrawn output survived")
        refused(lambda: task.change(job, "checked", expected=active, lease=None, artifact="late"))
        require(task.get(job) == withdrawn and task.get(other) == unrelated, "wrong target or late commit")

    with closing(Trial(private_home(token))) as restarted:
        refused(lambda: restarted.dispatch(job, op.seat))
        result = restarted.get(job)
        events = [e["event_type"] for e in restarted.store.iter_events(job)]
        require(result["state"] == "revoked" and result["dispatches"] == 1
                and result["lease"] is None and "artifact" not in result
                and events == ["creative.queued", "creative.running", "creative.revoked"], "replay drift")
        return dict(program=op.program, phase=phase, job=job, profile=home.name,
                    provider_sha256=result["spec"]["provider"], child_exit=child.returncode,
                    revoke_to_dispatch_exit_ms=round(1000*(stopped-start), 3), events=events,
                    duplicate_unchanged=True, redispatch_denied=True, late_commit_denied=True,
                    unrelated_unchanged=True, review_present=False)


def interrupted_control():
    """Crash the revoker after its marker but before the final event is written."""
    token = uuid.uuid4().hex
    home = private_home(token, create=True)
    op = OPS["poster"]
    with closing(Trial(home)) as task:
        job = task.submit("poster", op.seat, "recover")
        (home/job).mkdir()
        lease = uuid.uuid4().hex
        active = task.change(job, "running", lease=lease, dispatches=1)
        with closing(pinned_store()(home)) as store:
            with patch.object(store, "commit_in_txn", side_effect=InterruptedError):
                try:
                    withdraw(store, job, op.seat, lease)
                except InterruptedError:
                    pass
                else:
                    raise AssertionError("expected interrupted control")
            require(store.get("media/"+job) == active, "event incorrectly committed")
    with closing(Trial(private_home(token))) as restarted:
        refused(lambda: restarted.change(job, "checked", expected=active, artifact="late"))
        with closing(pinned_store()(home)) as store:
            withdraw(store, job, op.seat, lease)
        require(restarted.get(job)["state"] == "revoked", "control did not recover")


if __name__ == "__main__":
    interrupted_control()
    results = [run_case(cap, phase) for cap, phase in
               (("poster","extract"), ("calendar","save"), ("calendar","reopen"))]
    print(json.dumps(results, indent=2))
