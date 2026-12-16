"""Exercise torn state on the exact a2 build, retaining the older compatibility test unchanged."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

ROOT = Path("D:/hive-work/hexgenie-tasks/a2/integration")
APP = "41b7333810b7f2c899d601ad5a77777af05cf1590f3909450c0efa853bda59a5"


def exercise():
    if (not sys.flags.isolated or sys.flags.optimize or not sys.dont_write_bytecode
            or Path.cwd() != ROOT or ROOT.resolve() != ROOT
            or subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() !=
            "9b1c4327d3c75a07fdb3e9a6a87ba72a3c1b0ac4"
            or subprocess.check_output(["git", "status", "--porcelain", "--", "scaffold"])):
        raise RuntimeError("expected clean Pantheon integration")
    sys.path[:0] = [str(ROOT), str(ROOT / "scaffold/workspace")]
    import test_genie_recovery as recovery
    cli = recovery.cli
    cli.require(Path(sys.executable) == cli.PYTHON, "runtime")
    with cli.profile() as home:
        job = recovery.notes.ask(home, "orchard")
        baseline = recovery.status(home, job)
        cli.require(baseline[0]["spec"]["application"] == APP, "changed application")
        key = "genie/" + job
        with closing(sqlite3.connect(home / "state/hive.sqlite3")) as db:
            original, = db.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
            broken = json.dumps(dict(json.loads(original), committed=True))
            def swap(old, new):
                with db:
                    cli.require(db.execute("UPDATE kv SET value=? WHERE key=? AND value=?",
                                           (new, key, old)).rowcount == 1, "concurrent change")
            swap(original, broken)
            cli.invoke(home, "restart", denied="checkpoint missing or torn")
            cli.require(not (home / job / "saved").exists(), "torn state published")
            swap(broken, original)
        cli.require(recovery.status(home, job) == baseline, "history changed")
        row, = cli.invoke(home, "fault", "before")
        cli.require(row["exit"] == 83 and not (home / job / "saved").exists(), "incorrect barrier")
        recovery.notes.complete(home, job, action="restart")
        recovery.proof(home, job)
        recovery.notes.evidence(home, job, "orchard")
        print("PASS current a2 checkpoint and pre-publication recovery")


if __name__ == "__main__":
    exercise()
