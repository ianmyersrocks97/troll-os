"""Guest-only DBOS process. Sole RPC arguments are typed identifiers and digests."""
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract as c
import guest_env as env
import recovery


def register(engine, submission, callback):
    """Ranks, seal and delivery are four distinct durable DBOS steps."""
    header = c.start(submission)

    @engine.step(name="rank1")
    def first():
        return c.digest(callback("rank1"))

    @engine.step(name="rank2")
    def second():
        return c.digest(callback("rank2"))

    @engine.step(name="seal")
    def seal():
        return c.digest(callback("seal"))

    @engine.step(name="deliver")
    def deliver(pin):
        return c.digest(callback("deliver", c.digest(pin)))

    @engine.workflow(name=c.FLOW, max_recovery_attempts=2)
    def research(job, intent):
        c.need(job == header["job"] and intent == header["intent"], "workflow-input")
        c.digest(first())
        c.digest(second())
        return c.digest(deliver(c.digest(seal())))

    return research


def validate(packet, release):
    c.need(set(packet) == {"phase", "identity", "submission", "prior"}
           and packet["phase"] in c.PHASES[:2], "dbos-phase")
    pair = packet["identity"]
    c.need(type(pair) is list and len(pair) == 2 and all(type(n) is int and n >= 0 for n in pair), "identity")
    header = c.start(packet["submission"])
    c.need(header["version"] == c.version(release), "workflow-version")
    prior = packet["prior"]
    c.need(type(prior) is list and len(prior) == (0 if packet["phase"] == "interrupt" else 4), "prior")
    for value in prior:
        c.digest(value)
    return header


def run(packet, release, channel, replies):
    header = validate(packet, release)
    fresh = packet["phase"] == "interrupt"
    home = Path.cwd()
    database = recovery.database(home, header, packet["identity"])
    if fresh:
        c.need(database.stat().st_size == 0, "nonempty-database")
    else:
        recovery.verify(database, header, packet["prior"], False)
    env.confine(home, database)
    env.activate("dbos", env.material())
    from dbos import DBOS, SetWorkflowID
    from dbos._serialization import DBOSPortableJSON

    c.need(DBOSPortableJSON.name() == "portable_json" and "hive" not in sys.modules
           and "scaffold" not in sys.modules, "dbos-profile")

    def exchange(step, pin=None):
        c.stop(home)
        packet = {"step": step}
        if step == "deliver":
            packet["proposal"] = c.digest(pin)
        c.send(channel, packet)
        result = c.read(replies)
        c.need(set(result) == {"step", "hash"} and result["step"] == step, "wrong-reply")
        value = c.digest(result["hash"])
        if fresh and step == "deliver":
            # HIVE has synced and inspected the bytes. Interrupt before DBOS records
            # this step so that the next process must reconcile the same publication.
            os._exit(75)
        return value

    result = execute(DBOS, SetWorkflowID, DBOSPortableJSON, database, packet, header, exchange)
    c.stop(home)
    c.send(channel, {"step": "finished", "hash": result})


def execute(DBOS, SetWorkflowID, DBOSPortableJSON, database, packet, header, exchange):
    """One owner and one workflow in this process. No URLs or controls from the pipe."""
    home = database.parent.parent
    fresh = packet["phase"] == "interrupt"
    c.stop(home)
    DBOS(config=dict(name=c.APP, application_version=header["version"], executor_id="local",
                     serializer=DBOSPortableJSON, enable_otlp=False, use_listen_notify=False,
                     max_executor_threads=4, log_level="ERROR", system_database_url="sqlite:///" + str(database)))
    registered = register(DBOS, header, exchange)
    info = database.lstat()
    c.need([info.st_dev, info.st_ino] == packet["identity"] and info.st_nlink == 1
           and database.resolve(strict=True) == database, "database-changed")
    c.stop(home)
    DBOS.launch()
    try:
        if fresh:
            c.need(not DBOS.list_workflows(), "initial-workflows")
            with SetWorkflowID(header["job"]):
                handle = DBOS.start_workflow(registered, header["job"], header["intent"])
        else:
            # Startup recovery requeues the one PENDING workflow automatically.
            handle = DBOS.retrieve_workflow(header["job"])
        result = c.digest(handle.get_result())
        c.need(not fresh and result == packet["prior"][3], "recovered-result")
    finally:
        DBOS.destroy()
    return result


def main():
    release = env.bootstrap("workflow.py", child=True)
    with os.fdopen(os.dup(1), "wb", buffering=0) as channel:
        os.dup2(2, 1)
        run(c.read(sys.stdin.buffer), release, channel, sys.stdin.buffer)


if __name__ == "__main__":
    main()
