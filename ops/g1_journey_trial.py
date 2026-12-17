"""Exercise the released HIVE/DBOS Notes controller, exclusively on its own temporary profiles.

Run from a development root with the pinned Windows Python -IB. Only a successful
run emits a JSON observation to stdout. No transport or model is activated.
"""
from contextlib import closing, redirect_stdout
from datetime import datetime, timezone
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
RELEASE = Path("D:/hive-work/hx-resume-20261213/integration")
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
APP = RELEASE / "scaffold/workspace/genie.py"
HELPER = APP.with_name("test_genie.py")
PINS = {
    PYTHON: "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082",
    APP: "53f050925559bb43c57ec3f45e12c14b6b673e5caf1c7a10adf5cf501964acb2",
    HELPER: "5eec9857712c0aeb68eeae0282a86478eab70f5b8364c58a11e20798b144ef87",
    RELEASE / "scaffold/durable/genie_workflow.py": "4ffdfe18a12e16c34bc60e73d6085fa64c980ab7368a50147184eb44f58156e8",
    RELEASE / "scaffold/durable/genie_notes.py": "f0fee78932cb5d2d057e94a7d09e60b70e40b593aea86d8cca9aa211b1baf5ae",
    RELEASE / "scaffold/durable/genie_versions.py": "f69b02565c957a4ea23212bb42cbb3cff3f13d909540e2150d52178737ba16fd",
    RELEASE / "scaffold/runner/genie_documents.py": "ce9b512ee16f117418fb7890a573eeca925fe3cc5f2f9a1c1a05c88b34a75288",
    RELEASE / "scaffold/runner/genie_notes.py": "231c40783cc267943d9139c7cf708e28a5f7eb0ce64e29c83802a76ba0f92ff3",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def guard():
    require(Path.cwd() == ROOT and Path(sys.executable) == PYTHON and sys.flags.isolated
            and not sys.flags.optimize and sys.dont_write_bytecode, "pinned launcher required")
    require(not any(os.path.lexists(root / tag) for root in (ROOT, RELEASE)
                    for tag in ("STOP", "ledger/overseer/STOP", "ledger/overseer/packets/W28-REC/a1/STOP")), "STOP")
    for path, pin in PINS.items():
        require(path.resolve(strict=True) == path and sha256(path.read_bytes()).hexdigest() == pin,
                "unreviewed dependency " + path.name)
    require(shutil.disk_usage("C:/").free > 50_000_000_000
            and shutil.disk_usage(RELEASE).free > 64_464_000_000, "disk floor")
    import ctypes
    memory = (ctypes.c_uint64 * 8)()
    memory[0] = 64
    require(ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)) and memory[2] > 8 << 30,
            "memory floor")


def inspect(home, job, opened, *, recoveries=1):
    def ro(path):
        return closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True))

    with ro(home / "state/hive.sqlite3") as db:
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "HIVE integrity")
        events = dict(db.execute("SELECT state, COUNT(*) FROM events WHERE job_id IN (?,?) GROUP BY state",
                                 (job, "delivery/" + job)))
        require(events.get("genie.accepted") == events.get("pantheon.result_recorded") == 1, "acceptance count")
        order, record = [json.loads(db.execute("SELECT value FROM kv WHERE key=?", (k + job,)).fetchone()[0])
                         for k in ("workorder/job/", "genie/")]
        require([len(step["attempts"]) for step in order["steps"]] == [1, 1], "ranking replayed")
        require(record["state"] == "ACCEPTED" and record["committed"] and not record["lease"]
                and record["artifact"] == opened["artifact"], "delivery mismatch")
    with ro(home / job / "dbos.sqlite") as db:
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "DBOS integrity")
        row, = db.execute("SELECT workflow_uuid,status,application_version,recovery_attempts FROM workflow_status")
        require(row == (job, "SUCCESS", record["spec"]["application"], recoveries + 1), "DBOS recovery identity")
        steps = db.execute("SELECT function_id,function_name FROM operation_outputs ORDER BY function_id").fetchall()
        require(steps == list(enumerate(["execute.<locals>." + op for op in ("rank","rank","seal","deliver")], 1)),
                "DBOS step mismatch")
    saved = home / job / "saved"
    receipt = json.loads((saved / "receipt.json").read_bytes())
    require(receipt["usage"]["model_calls"] == 0 and receipt["usage"]["paid_usd"] == 0
            and receipt["artifact"] == opened["artifact"] and receipt["work_id"] == job, "wrong usage or artifact")
    return dict(job=job, artifact=record["artifact"], model_calls=0, workflow=row[2], recoveries=row[3]-1,
                dbos_steps=[name.split(".")[-1] for _, name in steps], acceptances=events["genie.accepted"],
                members=receipt["members"], receipt_sha256=sha256((saved / "receipt.json").read_bytes()).hexdigest())


def run(cli, home, mode):
    from ops import g1_journey as adapter
    from scaffold.runner import genie_notes as notes

    def call(*args, denied=False):
        guard()
        return cli.invoke(home, *args, denied=denied)

    def files():
        return {p.name: (sha256(p.read_bytes()).hexdigest(), p.stat().st_ino, p.stat().st_mtime_ns)
                for p in saved.iterdir()}

    pair = "harbor" if mode == "before" else "orchard"
    recipe = pair + "-compare"
    submission = call("ask", pair, notes.QUESTION)
    job = submission["job"]
    require(submission["duplicate"] is False, "job was not fresh")
    saved = home / job / "saved"
    require(call("ask", pair, notes.QUESTION) == dict(job=job, duplicate=True), "duplicate submission")
    crash, = call("fault", mode)
    require(crash["state"] == "STAGED" and crash["exit"] == {"before":83, "after":84}[mode]
            and saved.exists() == (mode == "after"), "wrong crash barrier")
    prior = files() if saved.exists() else None
    call("open", job, denied="output unavailable STAGED")
    resumed, = call("restart")
    require(resumed["state"] == "ACCEPTED" and resumed["attempts"] == 2, "recovery failed")
    recovered = call("open", job)
    packet = adapter.request(job, recipe, recovered)
    proof = inspect(home, job, recovered)
    current = files()
    require(prior is None or prior == current, "recovery rewrote sealed files")
    require(set(current) == set(notes.FILES) | {"receipt.json"} and len(list(home.rglob("receipt.json"))) == 1,
            "duplicate or incomplete receipt")
    for filename, pin in proof["members"].items():
        require(pin == current[filename][0], "member digest mismatch")
    # No infer verb is available in this released offline profile. This is a
    # command refusal, not an attempt to contact or disable a live backend.
    call("infer", "fixture", denied="use notes help")
    replayed, = call("restart")
    require(replayed["state"] == "ACCEPTED" and replayed["attempts"] == 2, "unexpected second delivery")
    reopened = call("open", job)
    require(adapter.request(job, recipe, reopened) == packet and files() == current
            and inspect(home, job, reopened) == proof, "replay changed evidence or correlation")
    response = b'{"C1":"changed","C2":"removed","C3":"added"}'  # Synthetic answer, never inference.
    answer = adapter.checked_answer(job, recipe, reopened, packet["request_id"], response)
    require(answer["passages"] == reopened["passages"], "citation drift")
    # Only mutate the disposable copy. An edited Markdown report must remain
    # intact, fail verification, and survive revocation without re-admission.
    edit = b"Edited in this disposable project.\n"
    edit_path = saved / "report.md"
    edit_path.write_bytes(edit)
    call("open", job, denied="export drift")
    stop = call("withdraw", job)
    require(stop["state"] == "WITHDRAWN" and stop["preserved"] == ["report.md"], "edit preservation")
    call("open", job, denied="WITHDRAWN")
    final, = call("restart")
    require(final["state"] == "WITHDRAWN" and edit_path.read_bytes() == edit
            and not list(home.rglob("*.input.json"))
            and {p.name for p in saved.iterdir()} == {"receipt.json", "report.md"},
            "withdrawal resurrected generated content")
    return dict(proof, barrier=mode, pair=pair, interruption=crash["exit"], staged_open="DENIED",
                request_id=packet["request_id"], handoff_bytes=len(adapter.encode(packet)),
                handoff_sha256=sha256(adapter.encode(packet)).hexdigest(),
                answer_source="SYNTHETIC", duplicate_receipts=0, edited_open="DENIED",
                edited_file_preserved=True, withdrawn_open="DENIED", final_state=final["state"])


def load_cli():
    guard()
    spec = importlib.util.spec_from_file_location("g1_trial_cli", HELPER)
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    require(cli.ROOT == RELEASE and cli.APP == APP and cli.PYTHON == PYTHON, "wrong controller")
    return cli


def main():
    require(len(sys.argv) == 2 and sys.argv[1] in ("before", "after"), "choose before or after")
    cli = load_cli()
    sys.path.insert(0, str(ROOT))
    with redirect_stdout(sys.stderr), cli.profile() as home:
        result = run(cli, home, sys.argv[1])
    guard()
    print(json.dumps(dict(schema="g1-notes-host-observation-v1", controller_sha256=PINS[APP],
                          scope="Disposable A2 notes only", observed_at=datetime.now(timezone.utc).isoformat(),
                          deterministic="PASS", model="NOT_RUN", backend_failover="NOT_RUN",
                          cpu_admission=False, result=result), indent=2))


if __name__ == "__main__":
    main()
