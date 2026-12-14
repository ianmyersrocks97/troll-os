"""EXTEND the S0-06 workflow with the S0-08 Windows process owner.

Trusted, single-host development demo. Allocate once, retain the returned ID
and call run(id) for start, recovery or replay. Only the supervisor starts
workers. The packet and its per-demo SQLite state must remain private.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
from threading import Event

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PACKET = ROOT / "ledger/overseer/packets/W05/a1"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
FIXTURE = ROOT / "evals/hive_sql/data/shop.sqlite"
FIXTURE_SHA = "ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392"
QUESTION = "How many customers are there?"
COUNT = 40
sys.path[:0] = [str(HERE), str(HERE.parent / "runner")]


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _check_runtime():
    if (os.name != "nt" or not sys.flags.isolated or not sys.dont_write_bytecode
            or PYTHON.resolve(strict=True) != PYTHON
            or _sha(PYTHON) != "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082"
            or _sha(ROOT / "requirements.lock") != "ee13041e3fe3907ba983ea052275b3200dfdb00166cfabc105d185b272f20ef1"
            or PACKET.resolve(strict=True) != PACKET or (PACKET.parents[2] / "STOP").exists()):
        raise RuntimeError("refused demo runtime or packet")


def _environment(state):
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "COMSPEC", "SYSTEMDRIVE",
           "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "PATHEXT", "OS") if k in os.environ}
    for key in ("TMP", "TEMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME",
                "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME"):
        env[key] = str(state)
    env.update(PATH=f"{PYTHON.parent};{Path(env['SystemRoot']) / 'System32'}",
               DBOS_DISABLE_TELEMETRY="true", OTEL_SDK_DISABLED="true", DO_NOT_TRACK="1",
               PYTHONDONTWRITEBYTECODE="1", HIVE_STATE_DIR=str(state))
    return env


def _inputs(state):
    if FIXTURE.resolve(strict=True) != FIXTURE or _sha(FIXTURE) != FIXTURE_SHA:
        raise ValueError("public fixture changed")
    # DBOS auto-recovers pending work at launch, before list_workflows.
    # Bind this demo to the original create-only file before that can happen.
    store = (state / "dbos.sqlite").stat()
    return json.dumps([state.name, QUESTION, str(FIXTURE), [[COUNT]], FIXTURE_SHA,
                       "stub/fixed-answer", store.st_dev, store.st_ino]).encode()


def allocate() -> str:
    """Reserve a new private directory. Never adopt or reinitialize an old one."""
    _check_runtime()
    wid = "HX-W05-" + secrets.token_hex(12)
    state = PACKET / wid
    state.mkdir()
    (state / "dbos.sqlite").touch(exist_ok=False)
    with (state / "input.json").open("xb") as f:
        f.write(_inputs(state))
        f.flush()
        os.fsync(f.fileno())
    (state / "owner.lock").touch(exist_ok=False)
    return wid


def _state(wid):
    _check_runtime()
    if Path(sys.executable) != PYTHON or not re.fullmatch(r"HX-W05-[0-9a-f]{24}", wid):
        raise ValueError("wrong interpreter or demo identity")
    state = PACKET / wid
    if state.resolve(strict=True) != state:
        raise ValueError("indirect demo path")
    for p in (state / "input.json", state / "owner.lock", state / "dbos.sqlite"):
        info = p.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or p.resolve() != p:
            raise ValueError("indirect identity file")
    if (state / "input.json").read_bytes() != _inputs(state):
        raise ValueError("incompatible demo inputs")
    return state


class Busy(RuntimeError):
    """The previous supervisor still owns this demo."""


def run(wid: str, *, cancel: Event | None = None) -> dict:
    """Own one bounded attempt. A stop_reason takes precedence over exit_code."""
    import msvcrt
    import processes

    state = _state(wid)
    if cancel is not None and type(cancel) is not Event:
        raise TypeError("expected threading.Event")
    with (state / "owner.lock").open("r+b", buffering=0) as lock:
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise Busy(wid) from exc
        # Only private regular files and directories. Refuse junctions and
        # hard links before opening DBOS state, logs or checkpoint paths.
        for p in state.rglob("*"):
            info = p.lstat()
            if (info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                    or (not stat.S_ISDIR(info.st_mode) and info.st_nlink != 1)):
                raise ValueError("indirect demo artifact")
        attempt = secrets.token_hex(12)
        lock.seek(1)
        lock.write(attempt.encode())
        lock.truncate()

        def guard():
            if (cancel and cancel.is_set()) or (PACKET.parents[2] / "STOP").exists():
                return "CANCEL"

        return processes.owned_run(
            [str(PYTHON), "-IB", str(HERE / "owned_pipeline.py")], state,
            _environment(state), attempt, state / f"{attempt}.out", state / f"{attempt}.err",
            90, guard)


def _worker():
    import msvcrt

    wid = Path.cwd().name
    state = _state(wid)
    if Path.cwd() != state or len(sys.argv) != 1:
        raise ValueError("worker requires private working directory and no arguments")
    env = _environment(state)
    os.environ.clear()
    os.environ.update(env)
    with (state / "owner.lock").open("r+b", buffering=0) as lock:
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except PermissionError:
            pass  # the supervisor still holds byte zero
        else:
            raise ValueError("no live owner")
        lock.seek(1)
        attempt = sys.stdin.read(25)
        if (not re.fullmatch("[0-9a-f]{24}", attempt)
                or lock.read() != attempt.encode()):
            raise ValueError("wrong owner or attempt")
        # Independently fence a previous worker during asynchronous Job teardown.
        lock.seek(128)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        _workflow(wid, state)


def _workflow(wid, state):
    import hive_pipeline as hp
    from executor_boundary import get_bridge

    bridge, error = get_bridge()
    if not bridge:
        raise RuntimeError(f"pinned HIVE checkpoint unavailable: {error}")
    hp.DBOS.launch()
    try:
        existing = hp.DBOS.list_workflows()
        if not existing:
            with hp.SetWorkflowID(wid):
                handle = hp.DBOS.start_workflow(hp.pipeline, wid, QUESTION, str(FIXTURE), [[COUNT]])
        elif [w.workflow_id for w in existing] == [wid]:
            handle = hp.DBOS.retrieve_workflow(wid)
        else:
            raise ValueError("foreign DBOS work")
        path = state / "receipts" / f"{wid}.json"
        if handle.get_result() != str(path):
            raise ValueError("wrong workflow result")
        ok, _, receipt = hp.receipt_effect.validate_file(path, wid)
        digest = hashlib.sha256(f"{QUESTION}\0{FIXTURE_SHA}".encode()).hexdigest()
        if (not ok or receipt.get("dbos_workflow_id") != wid or receipt["input_digest"] != digest
                or receipt["status"] != "NOT_RUN" or receipt["verdict"].get("passed") is not True
                or receipt["routes_used"] != [{"kind": "stub", "model": "stub/fixed-answer", "url": None}]):
            raise ValueError("incompatible demo receipt")
        run = state / "executor" / wid
        st = json.loads((run / "state.json").read_bytes())
        checkpoint = run / "checkpoints" / f"c{int(st['invocations'])}.json"
        if (st["bridge_mode"] != "executor-functions" or st["in_flight"] is not None
                or json.loads(checkpoint.read_bytes())["best_sha256"]["receipt.json"] != _sha(path)):
            raise ValueError("incompatible HIVE checkpoint")
    finally:
        hp.DBOS.destroy()


if __name__ == "__main__":
    _worker()
