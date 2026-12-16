"""Exercise DBOS recovery through the production Windows entry point, in private trial profiles."""
from contextlib import closing
from pathlib import Path
import json
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scaffold/workspace"))
import test_genie as cli
import test_genie_notes as notes

require = cli.require


def status(home, job):
    with closing(sqlite3.connect((home / "state/hive.sqlite3").as_uri()+"?mode=ro", uri=True)) as db:
        row = db.execute("SELECT value FROM kv WHERE key=?", ("genie/"+job,)).fetchone()
        counts = dict(db.execute("SELECT state,count(*) FROM events WHERE job_id IN (?,?) GROUP BY state",
                                 (job, "delivery/"+job)))
    return json.loads(row[0]), counts


def proof(home, job):
    """Inspect exactly one workflow and the individual persisted steps without loading DBOS."""
    with closing(sqlite3.connect((home / job / "dbos.sqlite").as_uri()+"?mode=ro", uri=True)) as db:
        workflow, = db.execute("SELECT workflow_uuid,status,application_version,recovery_attempts "
                               "FROM workflow_status").fetchall()
        steps = db.execute("SELECT function_id,function_name FROM operation_outputs ORDER BY function_id").fetchall()
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "damaged system database")
    record, counts = status(home, job)
    require(workflow == (job, "SUCCESS", record["spec"]["application"], 2), "recovery identity")
    require(steps == list(enumerate(["execute.<locals>."+s for s in ("rank","rank","seal","deliver")], 1)),
            "duplicate or absent DBOS effect")
    require(record["committed"] and record["state"] == "ACCEPTED" and not record["lease"]
            and counts["genie.accepted"] == counts["pantheon.result_recorded"] == 1, "acceptance count")
    print("DBOS", workflow, steps, flush=True)


def publication(home, job):
    return {p.name: (cli.hash_bytes(p.read_bytes()), p.stat().st_ino, p.stat().st_mtime_ns)
            for p in (home / job / "saved").iterdir()}


def check_test():
    with cli.profile() as home:
        jid = notes.ask(home, "harbor")
        row, = cli.invoke(home, "fault", "after")
        require(row["state"] == "STAGED" and row["exit"] == 84, "wrong barrier")
        prior = publication(home, jid)
        require(len(prior) == 5, "incomplete save")
        version = status(home, jid)[0]["spec"]["application"]
        database = home / jid / "dbos.sqlite"

        def simulate(old, new):
            with closing(sqlite3.connect(database)) as db:
                require(db.execute("UPDATE workflow_status SET application_version=? WHERE workflow_uuid=? "
                                   "AND application_version=? AND status='PENDING' AND recovery_attempts=1",
                                   (new, jid, old)).rowcount == 1, "not a pending workflow")
                db.commit()

        simulate(version, "unapproved")
        bad, = cli.invoke(home, "restart")
        print("mismatched application", bad, flush=True)
        require(bad["state"] != "ACCEPTED" and "DBOS recovery identity" in str(bad.get("problem")),
                "wrong application not rejected before launch")
        require(not status(home, jid)[1].get("genie.accepted") and publication(home, jid) == prior,
                "changed delivery during rejection")
        simulate("unapproved", version)
        notes.complete(home, jid, action="restart")
        proof(home, jid)
        notes.evidence(home, jid, "harbor")
        require(cli.invoke(home, "ask", "harbor", notes.QUESTION) == dict(job=jid, duplicate=True), "duplicate")
        notes.complete(home, jid, action="restart")
        require(prior == publication(home, jid) and len(list(home.rglob("receipt.json"))) == 1,
                "replaced receipt")
        proof(home, jid)


def check_contract():
    from scaffold.durable.genie_versions import application, REVIEWED_BUILD, RECOVERY_VERSION
    require(application(REVIEWED_BUILD) == RECOVERY_VERSION and application("f"*64) == "f"*64,
            "version map must be exact")
    with cli.profile() as home:
        jid = notes.ask(home, "orchard")
        before = status(home, jid)
        require(before[0]["spec"]["application"] == RECOVERY_VERSION, "unexpected workflow revision")
        # Mutate only a disposable projection. The append-only history must reject the torn value.
        with closing(sqlite3.connect(home / "state/hive.sqlite3")) as db:
            original, = db.execute("SELECT value FROM kv WHERE key=?", ("genie/"+jid,)).fetchone()
            forged = json.dumps(dict(json.loads(original), committed=True))
            require(db.execute("UPDATE kv SET value=? WHERE key=?", (forged, "genie/"+jid)).rowcount == 1,
                    "fault missing")
            db.commit()
            cli.invoke(home, "restart", denied="checkpoint missing or torn")
            require(not (home / jid / "saved").exists(), "torn state published")
            require(db.execute("UPDATE kv SET value=? WHERE key=? AND value=?",
                               (original, "genie/"+jid, forged)).rowcount == 1, "projection raced")
            db.commit()
        require(status(home, jid) == before, "torn recovery changed history")
        row, = cli.invoke(home, "fault", "before")
        require(row["exit"] == 83 and not (home / jid / "saved").exists(), "not before publication")
        notes.complete(home, jid, action="restart")
        proof(home, jid)
        notes.evidence(home, jid, "orchard")


def check_security():
    with cli.profile() as home:
        jid = notes.ask(home, "harbor")
        row, = cli.invoke(home, "fault", "stale")
        require(row["state"] == "HELD" and row["exit"] == 1, "stale worker continued")
        require(not (home / jid / "saved").exists() and not status(home, jid)[1].get("genie.accepted"),
                "stale result accepted")
        staged = next(home.rglob("receipt.json"))
        seal = cli.hash_bytes(staged.read_bytes())
        original = staged.stat().st_ino
        require(cli.invoke(home, "cancel", jid)["state"] == "CANCELLED", "cancel")
        replay, = cli.invoke(home, "restart")
        require(replay["state"] == "CANCELLED" and replay["attempts"] == 1, "cancelled job resumed")
        cli.invoke(home, "ask", "harbor", notes.QUESTION, denied="withdrawn")
        cli.invoke(home, "open", jid, denied="CANCELLED")
        retired, = home.rglob("unpublished-*.json")
        require(retired.name == "unpublished-"+seal+".json" and retired.stat().st_ino == original
                and cli.hash_bytes(retired.read_bytes()) == seal, "unpublished audit seal lost or copied")
        record, counts = status(home, jid)
        require(record["tombstone"] and not record["lease"] and not counts.get("genie.accepted")
                and not list(home.rglob("receipt.json")) and not list(home.rglob("report.*"))
                and not list(home.rglob("evidence.json")) and not list(home.rglob("*.input.json")),
                "stage retained after cancellation")
    with cli.profile() as home:
        print(cli.invoke(home, "probe", probe=True), flush=True)


if __name__ == "__main__":
    require(Path.cwd() == ROOT and sys.flags.isolated and sys.dont_write_bytecode
            and not sys.flags.optimize and Path(sys.executable) == cli.PYTHON, "pinned launcher required")
    sys.path.insert(0, str(ROOT))
    group, = sys.argv[1:]
    {"test": check_test, "contract": check_contract, "security": check_security}[group]()
    print("PASS", group, flush=True)
