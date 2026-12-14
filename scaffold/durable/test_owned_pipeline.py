"""Windows-only W05 checks. Run with python -IB and test, contract or security."""
import contextlib
from concurrent.futures import ThreadPoolExecutor
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from threading import Event
import time
from unittest.mock import patch

TEST = Path(__file__).resolve()
sys.path.insert(0, str(TEST.parent))
import owned_pipeline as demo
import processes
import receipt_effect

STEPS = ["intake", "route", "execute", "verify", "store_receipt"]
PY = [str(demo.PYTHON), "-IB"]


def launch(group):
    pre = json.loads((demo.PACKET / "s9-dbos-preflight.json").read_bytes())
    assert Path(pre["python"]) == demo.PYTHON and pre["wheel_metadata"] == 178
    site = demo.PYTHON.parents[1] / "Lib/site-packages"
    for name, data in pre["records"].items():
        assert Path(name).name == name and demo._sha(site / name / "RECORD") == data["record_hash"]
    state = demo.PACKET / demo.allocate()
    print(group, state, flush=True)
    result = subprocess.run([*PY, str(TEST), "driver", group], cwd=state, env=demo._environment(state),
                            creationflags=subprocess.CREATE_NO_WINDOW, timeout=320,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print(result.stdout.decode(errors="replace").replace("\r\n", "\n").rstrip())
    return result.returncode


def check_run(state):
    outcome = demo.run(state.name)
    assert not outcome["stop_reason"] and outcome["exit_code"] == 0, outcome
    assert demo._sha(demo.FIXTURE) == demo.FIXTURE_SHA


def proof(state, pending=False, recovered=False):
    """Private DBOS diagnostics for the test only. Never infer HIVE state from them."""
    wid = state.name
    with contextlib.closing(sqlite3.connect((state / "dbos.sqlite").as_uri() + "?mode=ro",
                                            uri=True)) as db:
        rows = db.execute("SELECT workflow_uuid, status FROM workflow_status").fetchall()
        steps = db.execute("SELECT count(*) FROM operation_outputs WHERE workflow_uuid=?", (wid,)).fetchone()[0]
    assert rows == [(wid, "PENDING" if pending else "SUCCESS")], rows
    assert steps == (4 if pending else 5), steps
    run = state / "executor" / wid
    st = json.loads((run / "state.json").read_bytes())
    assert st["task_id"] == wid and st["bridge_mode"] == "executor-functions"
    assert st["bridge"]["bound"]["checkpoint"].endswith(":254")
    assert st["driver_epoch"] == (2 if recovered else 1)
    assert st["in_flight_step"] == ("store_receipt" if pending else None)
    assert st["in_flight"] == (5 if pending else None)
    wanted = [(s, "OK") for s in STEPS[:4]]
    if recovered:
        wanted.append(("store_receipt", "INTERRUPTED"))
    if not pending:
        wanted.append(("store_receipt", "OK"))
    assert [(h["step"], h["status"]) for h in st["history"]] == wanted
    effects = (state / "effects.log").read_text().splitlines()
    expected = STEPS if pending else (STEPS + (["store_receipt", "receipt_exists_identical"]
                                               if recovered else ["receipt_created"]))
    assert [line.split()[:2] for line in effects] == [[wid, step] for step in expected], effects
    path = state / "receipts" / f"{wid}.json"
    assert list(path.parent.iterdir()) == [path]
    ok, _, receipt = receipt_effect.validate_file(path, wid)
    assert ok and receipt["dbos_workflow_id"] == wid and receipt["status"] == "NOT_RUN"
    assert receipt["routes_used"] == [{"kind": "stub", "model": "stub/fixed-answer", "url": None}]
    assert receipt["verdict"]["passed"] is True
    digest = demo._sha(path)
    checkpoints = {p.name: demo._sha(p) for p in (run / "checkpoints").glob("c*.json")}
    if not pending:
        assert st["state"] == "passed" and len(checkpoints) == 5
        last = json.loads((run / st["history"][-1]["checkpoint"]["file"]).read_bytes())
        assert last["best_sha256"]["receipt.json"] == digest
    print(rows, "DBOS completed", steps, "HIVE", wanted, "effect", expected[-1],
          "NOT_RUN receipt", digest, flush=True)
    return (digest, path.stat().st_ino, path.stat().st_mtime_ns), st, effects, checkpoints


def contract(state):
    check_run(state)
    original = proof(state)
    check_run(state)
    assert original == proof(state)
    before = set(state.iterdir())
    for key, value in (("COUNT", 41), ("QUESTION", "Different question?")):
        with patch.object(demo, key, value):
            try:
                demo.run(state.name)
            except ValueError as e:
                assert "incompatible demo inputs" in str(e)
            else:
                raise AssertionError(f"silently reused {key}")
    assert before == set(state.iterdir()) and original == proof(state)
    print("Normal, replay unchanged, conflicting expected rows and question refused before launch")


def instrument(group):
    """Pause inside the genuine store_receipt step. No fault hook in the launcher."""
    write_once = receipt_effect.write_once

    def pause(path, receipt):
        child = subprocess.Popen([*PY, "-c", "import time; time.sleep(60)"],
                                 creationflags=subprocess.CREATE_NO_WINDOW,
                                 stdin=subprocess.DEVNULL)
        if group == "test":
            assert write_once(path, receipt) == "created"
        Path("ready.tmp").write_text(json.dumps([os.getpid(), child.pid]))
        Path("ready.tmp").rename("ready")
        for _ in range(1200):
            if group == "test" and Path("crash").exists():
                os._exit(83)
            time.sleep(.025)
        raise TimeoutError("no test acknowledgement")

    with patch.object(receipt_effect, "write_once", pause):
        sys.argv = [str(TEST)]
        demo._worker()


@contextlib.contextmanager
def observed(pids):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    with contextlib.ExitStack() as stack:
        handles = []
        for pid in pids:
            h = kernel.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE only
            assert h
            stack.callback(kernel.CloseHandle, h)
            assert kernel.WaitForSingleObject(h, 0) == 258
            handles.append(h)
        yield
        for h in handles:
            assert kernel.WaitForSingleObject(h, 5000) == 0


def interrupt(state, group, control):
    real = processes.owned_run
    cancel = Event()

    def with_instrumentation(argv, *args):
        assert argv == [*PY, str(TEST.with_name("owned_pipeline.py"))]
        return real([*PY, str(TEST), "instrument", group], *args)

    with patch.object(processes, "owned_run", with_instrumentation), ThreadPoolExecutor(1) as pool:
        future = pool.submit(demo.run, state.name, cancel=cancel)
        try:
            until = time.monotonic() + 60
            while not (state / "ready").exists():
                if future.done():
                    raise AssertionError(future.result())
                assert time.monotonic() < until
                time.sleep(.05)
            pids = json.loads((state / "ready").read_bytes())
            assert len(set([*pids, control.pid])) == 3
            with observed(pids):
                assert control.poll() is None
                try:
                    demo.run(state.name)
                except demo.Busy:
                    pass
                else:
                    raise AssertionError("concurrent supervisor admitted")
                if group == "test":
                    (state / "crash").touch(exist_ok=False)
                else:
                    cancel.set()
                outcome = future.result(timeout=15)
                if group == "test":
                    assert outcome["exit_code"] == 83 and outcome["stop_reason"] is None
                else:
                    assert outcome["stop_reason"] == "CANCEL"
                assert "Windows kill-on-close" in outcome["tree_control"]
            assert control.poll() is None
            print(group, "exclusive attempt, worker and grandchild exited", pids,
                  "exit", outcome["exit_code"], "stop", outcome["stop_reason"],
                  "unrelated control alive", control.pid, flush=True)
            return pids[0]
        finally:
            cancel.set()


def security(state):
    # Swap two test-owned empty files before any workflow exists.
    store = state / "dbos.sqlite"
    original = store.rename(state / "reserved.empty")
    store.touch(exist_ok=False)
    try:
        demo.run(state.name)
    except ValueError as e:
        assert "incompatible demo inputs" in str(e) and store.stat().st_size == 0
    else:
        raise AssertionError("substituted database accepted")
    store.rename(state / "rejected.empty")
    original.rename(store)
    for wid in ("../outside", state.name + "/..", "HX-W05-CON", state.name.upper() + ":x"):
        try:
            demo.run(wid)
        except ValueError:
            continue
        raise AssertionError("invalid work ID admitted")
    with patch.dict(os.environ, {"HIVE_TEST_SABOTAGE": "invalid", "HIVE_GATEWAY_URL": "invalid",
                                 "HIVE_STATE_DIR": "wrong", "DBOS_DISABLE_TELEMETRY": "false"}):
        env = demo._environment(state)
        assert [k for k in env if k.startswith("HIVE_")] == ["HIVE_STATE_DIR"]
        assert env["HIVE_STATE_DIR"] == str(state)
        assert env["DBOS_DISABLE_TELEMETRY"] == env["OTEL_SDK_DISABLED"] == "true"
        assert env["DO_NOT_TRACK"] == "1"
        assert all(env[k] == str(state) for k in ("HOME", "USERPROFILE", "TEMP", "APPDATA"))
    print("Foreign store and invalid IDs refused, inherited gateway, state and test overrides excluded")


def driver(state, group):
    assert state == demo._state(state.name)
    assert (state / "dbos.sqlite").stat().st_size == (state / "owner.lock").stat().st_size == 0
    if group == "contract":
        return contract(state)
    if group == "security":
        security(state)
    with subprocess.Popen([*PY, "-c", "import sys; sys.stdin.read(1)"], stdin=subprocess.PIPE,
                          creationflags=subprocess.CREATE_NO_WINDOW) as control:
        try:
            old = interrupt(state, group, control)
            if group == "security":
                assert not list((state / "receipts").iterdir())
                stopped = json.loads((state / "executor" / state.name / "state.json").read_bytes())
                assert stopped["driver_pid"] == old and stopped["in_flight_step"] == "store_receipt"
                assert stopped["bridge_mode"] == "executor-functions"
                print("Cancelled inside HIVE store_receipt before publication")
                return
            before = proof(state, pending=True)
            assert before[1]["driver_pid"] == old
            check_run(state)
            after = proof(state, recovered=True)
            assert before[0] == after[0] and before[1]["history"] == after[1]["history"][:4]
            assert before[3].items() <= after[3].items()
            check_run(state)
            assert after == proof(state, recovered=True)
            assert control.poll() is None
            print("Original file ID, timestamp and bytes intact. Checkpoint digest and replay verified")
        finally:
            control.stdin.close()
            assert control.wait(timeout=5) == 0


if __name__ == "__main__":
    groups = ("test", "contract", "security")
    if not __debug__:
        raise SystemExit("assertions required")
    if len(sys.argv) == 2 and sys.argv[1] in groups:
        raise SystemExit(launch(sys.argv[1]))
    if len(sys.argv) == 3 and sys.argv[1] == "driver" and sys.argv[2] in groups:
        driver(Path.cwd(), sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == "instrument" and sys.argv[2] in ("test", "security"):
        instrument(sys.argv[2])
    else:
        raise SystemExit("expected test, contract or security")
