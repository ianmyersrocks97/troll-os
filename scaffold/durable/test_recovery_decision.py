"""HI-02. Windows test-only continuation checks on newly allocated W05 jobs."""
from base64 import b64encode, b64decode
from contextlib import closing
import hashlib
import json
import math
import os
import pickle
import pickletools
from pathlib import Path
import re
import sqlite3
import stat
import subprocess as sp
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
PACKETS = ROOT / "ledger/overseer/packets"
STOP = PACKETS.parent / "STOP"
DURABLE = ROOT / "scaffold/durable"
W05 = PACKETS / "W05/a1"
RUN = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
TEST = DURABLE / "test_recovery_decision.py"
SHOP = ROOT / "evals/hive_sql/data/shop.sqlite"
MANIFEST = DURABLE / "executor_dependencies.json"
PINS = {
    "scaffold/durable/test_owned_pipeline.py": "9ab958b739562607ff7f28b553ca26de5b748585a32f4d39ec431453c97eb5c8",
    "scaffold/durable/test_context_recovery.py": "ba01a36841d91a4d41641d56c3ae2fc5afc8175f5db5d623fe1e32e0075b1214",
    "scaffold/durable/owned_pipeline.py": "5500d50516dea4d862697c14a47e193adbb7a0088a09d5f7863abad99fc5c267",
    "scaffold/durable/hive_pipeline.py": "ecd880aef99f50a914d8a1ca29c666f8a4682d9dc1d4740ff82510789a05fcab",
    "scaffold/durable/receipt_effect.py": "bd6eb0425f2de148b1d4a194193fe6e898cfd603238df3469bcc4241d23676c8",
    "scaffold/durable/executor_boundary.py": "72f562f8c202b9f8be17e341cf2de136e60e1ab36612c4dda655b38900867b6e",
    "scaffold/durable/executor_bridge.py": "d90fea8b729e951f89e3b4bf8c368b252141d3e8d641c09ec5676c82fdecf277",
    "scaffold/durable/executor_dependencies.json": "80e92fcd3aae6adfce1bfa2877ea6433971639c79da1c72276bb3d96959861ce",
    "scaffold/durable/local_query.py": "4f34586529b96bfb84f94d7d5c4bc1921bcf46ca76551bc9e93a12b7c44400cb",
    "scaffold/runner/continuation.py": "c663b7a8c373e92759fffc75e401ce85ec8933b308d0f6fde1c897928149643b",
    "scaffold/runner/test_harness_adapter.py": "67fc1ce0c62ee210df1d2c7addecab5ddf4a589f05a7ddff0fef72f06536ebf3",
    "scaffold/runner/run_workorder.py": "1a37ea0e967a4510afa264f4c00ed268550c879c7cb0aea7a16d68c57c3f87f5",
    "scaffold/runner/harness_adapter.py": "83ff9500cdc73973c3ce56efddbb7e31a350fc2fc6f0d405f492b767953a12d5",
    "scaffold/runner/processes.py": "af739cae6204c5bb40d7a73ccf07f944c62e20fb4bdf5aea903df7e36f8a2c9c",
    "tools/telemetry.py": "01277238f851d738cb06781b2522a16296f548f52d7c30038816f889373171fa",
    "tools/ledger_rollup.py": "737c83a4137a830bde67aa3f45017faceeaf3a879acb24f6e92777d08332479e",
    "evals/hive_sql/sqlcheck.py": "f238c18a5785de9ac762baa4a0c853e315d2a9da8e712b7316678bd08ad840ac",
    "evals/hive_sql/data/shop.sqlite": "ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392",
    "receipts/targets/TGT-05.json": "d2e5d8fffb29a753f5f7cb3d4136b7f21c1cf8b5da0be5779fff7c0541e2e5a3",
    "decisions/OWNER_2026-12-12.md": "43b52da1807bd761f32a681b2b009d03f4aa85f2bc2b2f2a816a92007cf935cd",
    "decisions/OWNER_2026-12-13_full_access.md": "4c98b64dd6a8ad8e9a2ad6a1fc6343652fdff80dc57a1e8c351d71c84a96c43f",
}


def running():
    if os.path.lexists(STOP):
        raise SystemExit("STOP")


def plain(p):
    st = p.lstat()
    assert not st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    assert stat.S_ISDIR(st.st_mode) or (stat.S_ISREG(st.st_mode) and st.st_nlink == 1)
    assert p.resolve(strict=True) == p
    return st


def sha(p):
    plain(p)
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def preflight():
    running()
    assert Path(__file__) == TEST and sha(TEST) == WRAPPER
    for path, expected in PINS.items():
        assert sha(ROOT / path) == expected
    for lane in ("HI-01", "HI-02", "HI-02-BASE", "W05"):
        plain(PACKETS / lane / "a1")
    probe = PACKETS / "HI-02/a1/s9-cancel-retry-verified.json"
    assert sha(probe) == "a3bc55d3a67791967b6a9a8d1e7e89c2c7177cfb8361033d73b143af0dafc059"
    assert read(probe)["exit"] == 0 and sha(probe.with_suffix(".log")) == read(probe)["sha256"]
    pins = W05 / "s9-dbos-preflight.json"
    assert sha(pins) == "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"
    pre = read(pins)
    assert Path(pre["python"]) == RUN and sha(RUN) == pre["interpreter_sha256"]
    assert sha(ROOT / "requirements.lock") == pre["lock_sha256"]
    assert len(read(MANIFEST)["files"]) == pre["executor_pins"] == 112
    site = RUN.parents[1] / "Lib/site-packages"
    assert len(list(site.glob("*.dist-info/METADATA"))) == pre["wheel_metadata"] == 178
    assert len(pre["records"]) == 11
    for name, entry in pre["records"].items():
        assert Path(name).name == name and sha(site / name / "RECORD") == entry["record_hash"]
    running()


if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode:
    raise SystemExit("requires -IB with assertions")
WRAPPER = sha(TEST)
preflight()
sys.path.insert(0, str(DURABLE))
import test_owned_pipeline as w05
from test_owned_pipeline import demo

assert demo.PYTHON == RUN and demo.PACKET == W05 and demo.FIXTURE == SHOP

STEPS = ["intake", "route", "execute", "verify", "store_receipt"]
QUESTION = "How many customers are there?"
SQL = "SELECT COUNT(*) FROM customers"
ROUTE = dict(kind="stub", model="stub/fixed-answer", url=None)
USAGE = dict(input_tokens=None, output_tokens=None)
VERDICT = dict(passed=True, reason="result matches", sql=SQL)
HERE = PACKETS / "HI-02/a1"


def emit(event, **facts):
    print(json.dumps(dict(event=event, pid=os.getpid(), **facts)), flush=True)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def encoded(value):
    # Compare to host-built DBOS 3.7 wire bytes. Never unpickle database content.
    return b64encode(pickle.dumps(value, protocol=4)).decode()


def operations(state, complete, job):
    wid = state.name
    result = str(state / "receipts" / (wid + ".json"))
    args = encoded(dict(args=(wid, QUESTION, str(SHOP), [[40]]), kwargs={}))
    with closing(sqlite3.connect((state / "dbos.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        query = db.execute
        workflow, = query("SELECT workflow_uuid, name, status, serialization, inputs, output, error, "
                          "created_at FROM workflow_status")
        assert workflow[:-1] == (wid, "pipeline", "SUCCESS" if complete else "PENDING",
                                 "py_pickle", None, None, None)
        assert list(query("SELECT workflow_uuid, inputs FROM workflow_input")) == [(wid, args)]
        assert list(query("SELECT workflow_uuid, output, error FROM workflow_output")) == (
            [(wid, encoded(result), None)] if complete else [])
        rows = list(query("SELECT workflow_uuid, function_id, function_name, serialization, error, output, "
                          "started_at_epoch_ms, completed_at_epoch_ms FROM operation_outputs ORDER BY function_id"))
    seconds, = [v for op, v, _ in pickletools.genops(b64decode(rows[2][5], validate=True))
                if op.name == "BINFLOAT"]
    assert math.isfinite(seconds) and 0 <= seconds <= 90
    out = dict(completion="```sql\n" + SQL + "\n```", usage=USAGE, wall_seconds=seconds, route=ROUTE)
    expected = [job, ROUTE, out, VERDICT] + ([result] if complete else [])
    for i, (row, value) in enumerate(zip(rows, expected, strict=True), 1):
        assert row[:6] == (wid, i, STEPS[i-1], "py_pickle", None, encoded(value))
        assert 0 < row[6] <= row[7]
    return dict(created=workflow[-1], inputs=digest(args), prefix=digest(rows[:4])), digest(rows), seconds


def allocation(state):
    assert re.fullmatch("HX-W05-[a-f0-9]{24}", state.name) and state == W05 / state.name
    ids = []
    for p in (state, state / "dbos.sqlite", state / "input.json", state / "owner.lock"):
        info = plain(p)
        ids.append([info.st_dev, info.st_ino])
    fixed = [state.name, QUESTION, str(SHOP), [[40]], sha(SHOP), ROUTE["model"], *ids[1]]
    assert fixed[4] == PINS["evals/hive_sql/data/shop.sqlite"] == demo.FIXTURE_SHA and demo.COUNT == 40 and demo.QUESTION == QUESTION
    assert (state / "input.json").read_bytes() == json.dumps(fixed).encode()
    return dict(ids=ids, task=sha(state / "input.json"))


def observe(state, cancelled, complete=False):
    """Read HIVE history and effects as well as private DBOS diagnostics, before any re-entry."""
    running()
    wid = state.name
    birth = allocation(state)
    for path in state.rglob("*"):
        plain(path)
    assert cancelled["stop"] == "CANCEL" and cancelled["pids"] == read(state / "ready")
    first, grandchild = cancelled["pids"]
    control = cancelled["control"]
    assert len({first, grandchild, control}) == 3
    witness = (f"security exclusive attempt, worker and grandchild exited [{first}, {grandchild}] "
               f"exit {cancelled['exit']} stop CANCEL unrelated control alive {control}")
    assert digest(witness) == cancelled["witness"]
    with closing(sqlite3.connect(SHOP.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        assert sum(1 for _ in db.execute("SELECT 1 FROM customers")) == 40
        assert db.execute(SQL).fetchall() == [(40,)]
    job = dict(work_id=wid, question=QUESTION, db=str(SHOP),
               input_digest=hashlib.sha256((QUESTION + "\0" + sha(SHOP)).encode()).hexdigest())
    run = state / "executor" / wid
    assert list(run.parent.iterdir()) == [run]
    st = read(run / "state.json")
    assert st["task_id"] == wid and st["bridge_mode"] == "executor-functions"
    bridge = st["bridge"]
    assert bridge["manifest"]["sha256"] == sha(MANIFEST) and bridge["bound"]["checkpoint"].endswith(":254")
    assert bridge["sha256_before_load"] == bridge["sha256_after_load"] == read(MANIFEST)["entry_sha256"]
    assert st["driver_epoch"] == 1 + complete and st["invocations"] == 5 + complete
    assert (st["in_flight"], st["in_flight_step"], st["state"]) == (
        (None, None, "passed") if complete else (5, "store_receipt", "running"))
    assert st["passed_ever"] == STEPS[:4 + complete] and st["tokens_in"] == st["tokens_out"] == 0
    assert (st["driver_pid"] != first) == complete
    db_prefix, rows, seconds = operations(state, complete, job)
    log = (state / "effects.log").read_text().splitlines()
    expected = [f"{wid} {step} {first}" for step in STEPS]
    receipt = None
    path = state / "receipts" / (wid + ".json")
    assert list(path.parent.iterdir()) == ([path] if complete else [])
    if complete:
        expected += [f"{wid} {effect} {st['driver_pid']}" for effect in ("store_receipt", "receipt_created")]
        ok, _, rec = w05.receipt_effect.validate_file(path, wid)
        assert ok and rec["dbos_workflow_id"] == wid and rec["input_digest"] == job["input_digest"]
        assert rec["status"] == "NOT_RUN" and rec["routes_used"] == [ROUTE] and rec["verdict"] == VERDICT
        assert rec["usage"] == dict(USAGE, paid_usd=0, wall_seconds=seconds)
        assert path.read_bytes() == (run / "best/receipt.json").read_bytes()
        info = plain(path)
        receipt = dict(sha256=sha(path), file_id=info.st_ino, mtime_ns=info.st_mtime_ns)
    else:
        assert not (run / "best").exists()
    assert log == expected
    history = st["history"]
    assert len(history) == (6 if complete else 4)
    checkpoints = {}
    for n, entry in enumerate(history, 1):
        assert entry["n"] == n and entry["step"] == STEPS[min(n, 5) - 1]
        if n == 5:
            assert entry["status"] == "INTERRUPTED" and "checkpoint" not in entry
            continue
        ref = entry["checkpoint"]
        assert entry["status"] == "OK" and ref["file"] == f"checkpoints/c{n}.json"
        assert ref["go"] is ref["progress"] is True and ref["novel_route"] is False
        file = run / ref["file"]
        point = read(file)
        assert point["n"] == n and point["passed_ever"] == STEPS[:n]
        assert point["new_progress"] is True and point["new_route"] is False
        assert point["tokens_in"] == point["tokens_out"] == 0 and point["policy"] == "adaptive"
        assert point["best_sha256"] == ({"receipt.json": receipt["sha256"]} if n == 6 else {})
        checkpoints[file.name] = sha(file)
    assert set(checkpoints) == {p.name for p in (run / "checkpoints").iterdir()}
    prefix = dict(birth=birth, db=db_prefix, history=digest(history[:4]), started=st["started_at"],
                  effects=digest(log[:5]), checkpoints={k: v for k, v in checkpoints.items() if k != "c6.json"})
    return dict(prefix=prefix, worker=st["driver_pid"], state=sha(run / "state.json"), db_rows=rows,
                effects=sha(state / "effects.log"), checkpoints=checkpoints, receipt=receipt)

def invoke(script, *args, state=ROOT, handoff=None, refused=False):
    preflight()
    start = time.monotonic()
    env = demo._environment(state if state != ROOT else Path(tempfile.mkdtemp(dir=HERE)))
    exe = sys.executable if state == ROOT else str(RUN)
    with sp.Popen([exe, "-IB", str(script), *args], cwd=state, env=env, stdin=sp.PIPE,
                  stdout=sp.PIPE, stderr=sp.PIPE, creationflags=sp.CREATE_NO_WINDOW) as child:
        feed = json.dumps([child.pid, handoff]).encode() if handoff else b""
        while True:
            try:
                out, err = child.communicate(feed, timeout=.25)
                break
            except sp.TimeoutExpired:
                feed = None
                # W05 polls STOP inside its own Job. HI-01 uses its own synthetic guard.
                if time.monotonic() - start > 340 or (os.path.lexists(STOP) and script.name == "test_harness_adapter.py"):
                    child.kill()
                    child.wait()
                    raise RuntimeError("control aborted")
    running()
    emit("process", script=script.name, group=args, child=child.pid, exit=child.returncode,
         elapsed=round(time.monotonic() - start, 3), stdout=hashlib.sha256(out).hexdigest())
    if child.returncode != (17 if refused else 0):
        emit("refused", lines=re.findall(r'line (\d+)', (out + err).decode(errors="replace"))[-8:])
        raise AssertionError("fixture failed")
    return out.decode().splitlines()


def controls(group):
    runner = ROOT / "scaffold/runner/test_harness_adapter.py"
    for mode in {"test": ["no_duplicate_effects"], "contract": ["fallback", "no_duplicate_receipts"],
                 "security": ["security"]}[group]:
        lines = invoke(runner, mode)
        if mode == "no_duplicate_effects":
            sample, = [json.loads(s) for s in lines if s.startswith("{")]
            events = sample["events"]
            assert [e["event"] for e in events] == ["start", "cancel", "finish"]
            assert events[-1]["state"] == "CANCELLED" and events[0]["provider"] == "direct"
            emit("direct_cancel", attempt=events[0]["attempt_id"], elapsed=sample["cancel_to_receipt_seconds"],
                 effects=1, receipts=1)
    lines = invoke(DURABLE / "test_context_recovery.py", group)
    events = [json.loads(s) for s in lines if s.startswith("{")]
    if group == "security":
        assert events[-1]["event"] == "refused" and len(events[-1]["cases"]) == 9
        assert "Cancelled inside HIVE store_receipt before publication" in lines
        emit("baseline_refusals", cases=events[-1]["cases"])
        return
    result = events[-1]
    crash = group == "test"
    assert result["event"] == ("recovered" if crash else "control")
    assert result["contexts"] == len(set(result["workers"])) == 1 + crash
    assert result["steps"] == STEPS + (["store_receipt", "receipt_exists_identical"] if crash else ["receipt_created"])
    assert result["prefix_repeated"] == result["debit"] == 0 and result["receipts"] == 1
    assert result["rows"] == 40 and result["replay_unchanged"] and result["model"] == "NOT_RUN"
    if crash:
        first, second, _ = events
        assert first["event"] == "accepted_before_crash" and second["event"] == "reconciled_before_resume"
        assert first["host"] != second["host"] == result["host"] and first["seal"] == second["seal"]
        assert first["job"] == second["job"] == result["job"] and first["receipt"] == result["receipt"]
        assert first["worker"] == result["workers"][0] and first["checkpoint"] == result["checkpoints"]["c4.json"]
        assert second["context"]["allowance"] == 8192 and second["context"]["lifetime_debit"] == 0
        assert any("exit 83 stop None" in s and "unrelated control alive" in s for s in lines)
        emit("first_host", host=first["host"], seal=first["seal"])
    print(json.dumps(result), flush=True)


def cancel():
    state = W05 / demo.allocate()
    birth = allocation(state)
    lines = invoke(w05.TEST, "driver", "security", state=state)
    assert lines[-1] == "Cancelled inside HIVE store_receipt before publication"
    match = re.fullmatch(r"security exclusive attempt, worker and grandchild exited \[(\d+), (\d+)\] "
                         r"exit (-?\d+) stop (CANCEL) unrelated control alive (\d+)", lines[-2])
    assert len(lines) == 3 and match and "Foreign store and invalid IDs refused" in lines[0]
    cancellation = dict(stop=match[4], exit=int(match[3]), pids=[int(match[1]), int(match[2])],
                        control=int(match[5]), witness=digest(lines[-2]))
    before = observe(state, cancellation)
    assert before["prefix"]["birth"] == birth
    emit("cancelled", wid=state.name, **cancellation, checkpoints=before["checkpoints"])
    return state, cancellation, before

def host_dir(state):
    assert re.fullmatch("HX-W05-[a-f0-9]{24}", state.name) and state == W05 / state.name
    return HERE / ("tmp-" + state.name)


def admit(state, action, owner, seal):
    """Surviving test host owns intent. Reopen the actual evidence before DBOS can auto-recover."""
    running()
    host = host_dir(state)
    plain(host)
    assert action in ("retry", "replay") and not os.path.lexists(host / "revoked")
    if os.path.lexists(host / (action + ".used")):
        raise FileExistsError(action)
    intent = host / (action + ".json")
    plain(intent)
    raw = intent.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == seal
    grant = json.loads(raw)
    assert grant["owner"] == digest(owner) and grant["wid"] == state.name
    assert grant["action"] == action and grant["wrapper"] == WRAPPER
    assert grant["issued"] <= time.monotonic() < grant["expires"] == grant["issued"] + 60
    assert demo._state(state.name) == state
    current = observe(state, grant["cancelled"], action == "replay")
    assert digest(current) == grant["evidence"]
    assert grant["attempt"] == sha(state / "owner.lock")
    assert len(list(state.glob("*.out"))) == 1 + (action == "replay")
    assert sha(intent) == seal and not os.path.lexists(host / "revoked")
    assert time.monotonic() < grant["expires"]
    running()
    with (host / (action + ".used")).open("xb") as used:
        used.write(seal.encode())
    return grant, current


def negatives(state, owner, seal):
    host = host_dir(state)
    path = host / "retry.json"
    assert sha(path) == seal
    grant = read(path)
    assert grant["owner"] == digest(owner) and grant["wid"] == state.name and grant["action"] == "retry"
    assert grant["evidence"] == digest(observe(state, grant["cancelled"]))
    denied = []

    def reject(name, handoff=seal):
        try:
            admit(state, "retry", owner, handoff)
        except (AssertionError, FileNotFoundError, FileExistsError):
            denied.append(name)
        else:
            raise AssertionError("admitted " + name)

    reject("wrong-seal", "0" * 64)
    for name, changes in [("wrong-job", dict(wid="foreign")), ("wrong-owner", dict(owner=0)),
                          ("wrong-action", dict(action="publish")), ("wrong-attempt", dict(attempt="")),
                          ("producer-only", dict(evidence=True)), ("changed-record", dict(evidence="0" * 64)),
                          ("expired", dict(issued=grant["issued"]-120, expires=grant["expires"]-120)),
                          ("wrong-witness", dict(cancelled=dict(grant["cancelled"], witness="0" * 64))),
                          ("wrong-stop", dict(cancelled=dict(grant["cancelled"], stop=None)))]:
        changed = json.dumps(dict(grant, **changes)).encode()
        original = Path.read_bytes
        with patch.object(Path, "read_bytes", lambda p: changed if p == path else original(p)):
            reject(name, hashlib.sha256(changed).hexdigest())
    run = state / "executor" / state.name
    c4 = run / "checkpoints/c4.json"
    for name, file, raw in [
        ("input", state / "input.json", b"[]"),
        ("checkpoint", c4, json.dumps(dict(read(c4), passed_ever=STEPS)).encode()),
        ("checkpoint-bytes", c4, c4.read_bytes() + b" "),
        ("history", run / "state.json", json.dumps(dict(read(run / "state.json"), task_id="other")).encode()),
        ("cancel-worker", state / "ready", b"[1,2]"),
        ("status", run / "state.json", json.dumps(dict(read(run / "state.json"), state="passed")).encode()),
    ]:
        with patch.object(Path, "read_bytes", lambda p: raw if p == file else original(p)):
            try:
                reject(name)
            except ValueError as error:
                assert name == "input" and "incompatible demo inputs" in str(error)
                denied.append(name)
    stat_of = Path.lstat
    alias = SimpleNamespace(st_file_attributes=0, st_mode=stat.S_IFREG, st_nlink=2)
    with patch.object(Path, "lstat", lambda p: alias if p == c4 else stat_of(p)):
        reject("link-alias")
    listing = Path.iterdir
    with patch.object(Path, "iterdir", lambda p: iter([p / "foreign.json"]) if p == state / "receipts" else listing(p)):
        reject("foreign-receipt")
    with patch.object(os.path, "lexists", return_value=True):
        try:
            admit(state, "retry", owner, seal)
        except SystemExit as error:
            assert str(error) == "STOP"
            denied.append("STOP")
        else:
            raise AssertionError("ignored STOP")
    running()
    (host / "revoked").touch(exist_ok=False)
    reject("revoked")
    assert not (host / "retry.used").exists()
    emit("refused", cases=denied, launches=0)


def controller(action):
    state = Path.cwd()
    assert Path(sys.executable) == RUN and state == W05 / state.name
    assert dict(os.environ) == {k.upper(): v for k, v in demo._environment(state).items()}
    try:
        launcher, (owner, seal) = json.loads(sys.stdin.buffer.read(200))
        assert launcher in (os.getpid(), os.getppid())
        if action != "security":
            grant, before = admit(state, action, owner, seal)
    except (json.JSONDecodeError, AssertionError, FileExistsError, FileNotFoundError):
        raise SystemExit(17)
    if action == "security":
        return negatives(state, owner, seal)
    running()
    w05.check_run(state)
    after = observe(state, grant["cancelled"], True)
    assert after["prefix"] == before["prefix"] and (action == "retry" or after == before)
    emit(action, wid=state.name, worker=after["worker"], digest=digest(after), launcher=launcher)


def explicit(security):
    start = time.monotonic()
    state, cancellation, before = cancel()
    host = host_dir(state)
    host.mkdir()
    attempt = sha(state / "owner.lock")
    time.sleep(.35)
    assert before == observe(state, cancellation) and attempt == sha(state / "owner.lock")
    assert len(list(state.glob("*.out"))) == 1
    emit("quiescent", wid=state.name, seconds=round(time.monotonic()-start, 3),
         evidence=digest(before), launches=1, receipts=0)
    # The Windows venv launcher may be the immediate parent. Only stdin carries the host nonce.
    owner = [os.getpid(), os.urandom(16).hex()]
    controllers = {os.getpid()}
    for action in ("retry", "replay"):
        running()
        issued = time.monotonic()
        grant = dict(action=action, wid=state.name, owner=digest(owner), issued=issued, expires=issued+60,
                     cancelled=cancellation, evidence=digest(before), wrapper=WRAPPER, attempt=sha(state / "owner.lock"))
        intent = host / (action + ".json")
        if security:
            invoke(TEST, action, state=state, refused=True)  # EOF
            invoke(TEST, action, state=state, handoff=[owner, "0" * 64], refused=True)  # no intent
        with intent.open("x") as stream:
            json.dump(grant, stream)
        handoff = [owner, sha(intent)]
        if security:
            invoke(TEST, action, state=state, handoff=[[owner[0], "wrong"], sha(intent)], refused=True)
            emit("denied_handoffs", cases=["closed-input", "missing-intent", "wrong-owner-nonce"])
        line, = invoke(TEST, "security" if security else action, state=state, handoff=handoff)
        answer = json.loads(line)
        assert answer["pid"] not in controllers
        controllers.add(answer["pid"])
        print(line, flush=True)
        if security:
            assert answer["event"] == "refused" and answer["launches"] == 0
            assert before == observe(state, cancellation) and attempt == sha(state / "owner.lock")
            assert len(list(state.glob("*.out"))) == 1
            return
        after = observe(state, cancellation, True)
        assert answer["event"] == action and answer["digest"] == digest(after)
        assert after["prefix"] == before["prefix"] and (action == "retry" or after == before)
        assert (host / (action + ".used")).read_text() == sha(intent)
        assert len(list(state.glob("*.out"))) == (2 if action == "retry" else 3)
        elapsed = round(time.monotonic()-start, 3)
        invoke(TEST, action, state=state, handoff=handoff, refused=True)
        assert after == observe(state, cancellation, True)
        assert len(list(state.glob("*.out"))) == (2 if action == "retry" else 3)
        before = after
        emit("checked", duplicate_refused=True, action=action, wid=state.name, elapsed=elapsed,
             worker=after["worker"], invocations=6, successes=5, receipts=1, prefix_repeated=0,
             receipt=after["receipt"], effects=after["effects"], checkpoints=after["checkpoints"])


if __name__ == "__main__":
    group, = sys.argv[1:]
    if Path.cwd() == ROOT:
        assert sys.version_info[:2] == (3, 11) and group in ("test", "contract", "security")
        emit("preflight", wrapper=WRAPPER, records=11, metadata=178, route="NOT_RUN")
        controls(group)
        if group != "contract":
            explicit(group == "security")
        running()
    else:
        controller(group)
