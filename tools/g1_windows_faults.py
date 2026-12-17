"""Run W28 fault controls against a version-pinned native checkout using fresh profiles.

Keep the original reviewers and corpus pins intact. The old control probe uses the
reviewed document corpus. The a2 build uses the checked Notes pairs exclusively.
"""
from contextlib import closing
from pathlib import Path
import json
import os
import sqlite3
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parents[1]
A2 = Path("D:/hive-work/hexgenie-tasks/a2/integration")
S15 = Path("D:/hive-work/hx-resume-20261213/integration")
REVISION = {A2: "9b1c4327d3c75a07fdb3e9a6a87ba72a3c1b0ac4",
            S15: "8f66c2d09a2504beec4a2f13e04af242c6dc6e2f"}
APP = "41b7333810b7f2c899d601ad5a77777af05cf1590f3909450c0efa853bda59a5"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
FAULTS = {"disk": "injected disk full", "invalid": "active HTML",
          "verifier": "S05", "pressure": "insufficient headroom", "stale": None}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def approved(root):
    require(root.resolve() == root and sys.flags.isolated and sys.dont_write_bytecode
            and not sys.flags.optimize and Path(sys.executable) == PYTHON, "pinned interpreter and worktree")
    for base in (HERE, root):
        require(not any(os.path.lexists(base / stop) for stop in ("STOP", "ledger/overseer/STOP")), "STOP")
    def git(*args):
        return subprocess.check_output(["git", "--no-optional-locks", "-C", str(root), *args], text=True).strip()
    require(git("rev-parse", "HEAD") == REVISION[root] and not git("status", "--porcelain", "--",
            "scaffold", "docs", "reports", "ledger/overseer/packets/HX-MASTER/a1/fixtures"), "source drift")


def exercise(fault):
    approved(A2)
    require(Path.cwd() == A2 and fault in (*FAULTS, "locked"), "unknown case or directory")
    sys.path[:0] = [str(A2), str(A2 / "scaffold/workspace")]
    import test_genie_recovery as r
    with r.cli.profile() as home:
        job = r.notes.ask(home, "harbor")
        original = r.status(home, job)
        require(original[0]["spec"]["application"] == APP, "a2 identity changed")
        saved = home / job / "saved"
        invoke = r.cli.invoke
        if fault == "locked":
            with closing(sqlite3.connect(home / "state/hive.sqlite3")) as db:
                db.execute("BEGIN IMMEDIATE")
                try:
                    invoke(home, "hold", job, denied="database is locked")
                finally:
                    db.rollback()
            require(r.status(home, job) == original and not saved.exists(), "write landed under lock")
            require(invoke(home, "hold", job)["state"] == "HELD", "release did not restore writes")
            row = dict(job=job, state="HELD", problem="database is locked")
        else:
            row, = invoke(home, "fault", fault)
            print(json.dumps(row), flush=True)
            state, counts = r.status(home, job)
            require(row["job"] == job and row.get("exit") == 1 and state["state"] == row["state"]
                    and not state["committed"] and not counts.get("genie.accepted") and not saved.exists(),
                    "unverified failure or publication")
            if fault == "stale":
                require(row["state"] == "HELD", "stale worker remained active")
            else:
                require(FAULTS[fault] in str(row.get("problem")), "unexpected fault cause")
            if fault == "pressure":
                repeat, = invoke(home, "fault", fault)
                replay, = invoke(home, "restart")
                for item in (repeat, replay):
                    require(item["state"] == "PARKED" and item["attempts"] == 2
                            and not saved.exists(), "repeat pressure did not park")
            if fault in ("disk", "verifier"):
                # DBOS marks terminal errors permanently. Never clear or rewrite them.
                db_path = home / job / "dbos.sqlite"
                with closing(sqlite3.connect(db_path.as_uri()+"?mode=ro", uri=True)) as db:
                    actual, = db.execute("SELECT workflow_uuid,application_version,status "
                                         "FROM workflow_status").fetchall()
                    require(actual == (job, APP, "ERROR"), "expected the original failed workflow")
                for attempt, expected in ((2,"CLAIMED"), (3,"PARKED"), (3,"PARKED")):
                    replay, = invoke(home, "restart")
                    print(json.dumps(replay), flush=True)
                    require(replay["job"] == job and replay["state"] == expected
                            and replay["attempts"] == attempt and not saved.exists(), "unexpected retry")
                    if "exit" in replay:
                        require(replay["exit"] == 1 and "DBOS dead letter" in str(replay["problem"]),
                                "wrong retry refusal")
                end, events = r.status(home, job)
                # Disk injection follows the one accepted ranking, before document
                # delivery. A missing verifier must stop even that ranking.
                expected_ranks = int(fault == "disk")
                require(not end["committed"] and not end["lease"] and not events.get("genie.accepted")
                        and events.get("pantheon.result_recorded", 0) == expected_ranks
                        and not saved.exists() and not list(home.rglob("receipt.json")),
                        "wrong number of ranking results or delivery effects")
                print(json.dumps(dict(rank_results=expected_ranks, deliveries=0, dbos=actual[2],
                                      replay=replay["state"])), flush=True)
                require(invoke(home, "withdraw", job)["state"] == "WITHDRAWN", "withdraw failed")
        if fault in ("stale", "locked"):
            require(invoke(home, "cancel", job)["state"] == "CANCELLED", "cancel failed")
            replay, = invoke(home, "restart")
            require(replay["state"] == "CANCELLED" and not saved.exists(), "cancelled work restarted")
        approved(A2)
        return dict(fault=fault, job=job, profile=home.name, outcome=row["state"],
                    published_before_recovery=False, final_state=r.status(home,job)[0]["state"])


if __name__ == "__main__":
    started = time.monotonic()
    case, = sys.argv[1:]
    result = exercise(case)
    print(json.dumps(dict(result=result, elapsed_s=round(time.monotonic()-started, 3),
                          revision=REVISION[A2], application=APP)), flush=True)
