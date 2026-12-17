"""Read the concrete DBOS 3.7.0 SQLite layout before any automatic recovery."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import stat
import os
import contract as c


def inspect(db, start, hashes, done):
    c.start(start)
    c.need(type(done) is bool and len(hashes) == 4, "database-phase")
    for value in hashes:
        c.digest(value)
    job = start["job"]
    ver = start["version"]
    attempts = 2 if done else 1
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    c.need(db.execute("PRAGMA query_only").fetchone() == (1,)
           and db.execute("PRAGMA trusted_schema").fetchone() == (0,)
           and db.execute("PRAGMA quick_check(1)").fetchall() == [("ok",)], "sqlite-check")
    expected = (job, c.FLOW, ver, c.APP, "portable_json", "SUCCESS" if done else "PENDING",
                "local", attempts, None, None, None, "_dbos_internal_queue" if done else None,
                None, None, None)
    row = db.execute("""
        SELECT workflow_uuid, name, application_version, application_name, serialization,
            status, executor_id, recovery_attempts, inputs, output, error, queue_name,
            parent_workflow_id, class_name, config_name FROM workflow_status LIMIT 2
    """).fetchall()
    c.need(row == [expected], "workflow-identity")
    args = json.dumps({"namedArgs": {}, "positionalArgs": [job, start["intent"]]}, separators=(",", ":"))
    c.need(db.execute("SELECT workflow_uuid, inputs FROM workflow_input LIMIT 2").fetchall()
           == [(job, args)], "workflow-arguments")
    result = [(job, json.dumps(hashes[3]), None)] if done else []
    c.need(db.execute("SELECT workflow_uuid, output, error FROM workflow_output LIMIT 2").fetchall()
           == result, "workflow-result")
    operations = db.execute("""
        SELECT workflow_uuid, function_id, function_name, serialization, output, error,
            child_workflow_id, application_name FROM operation_outputs ORDER BY function_id LIMIT 5
    """).fetchall()
    steps = [(job, i + 1, name, "portable_json", json.dumps(hashes[i]), None, None, c.APP)
             for i, name in enumerate(c.OPS[:4 if done else 3])]
    c.need(operations == steps, "step-ledger")
    return attempts


def database(home, start, identity):
    path = home / c.start(start)["job"] / "dbos.sqlite"
    info = path.lstat()
    c.need(path.resolve(strict=True) == path and stat.S_ISREG(info.st_mode)
           and info.st_nlink == 1 and info.st_uid == os.geteuid() and not info.st_mode & 0o077
           and 0 <= info.st_size <= 32 << 20 and [info.st_dev, info.st_ino] == identity, "database-identity")
    return path


def verify(path, start, hashes, done):
    c.need(path.stat().st_size > 0, "missing-database")
    # A read transaction on this already authenticated private database can reconcile
    # a hot SQLite journal left by the intentional process exit. No user SQL or URI.
    with closing(sqlite3.connect(path, timeout=2)) as db:
        return inspect(db, start, hashes, done)
