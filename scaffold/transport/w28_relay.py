"""Replay the pinned, withdrawn W28 sample through the virtual encrypted relay.

The local projection is a receipt, never a job queue. It cannot issue actions.
No keys survive a process restart. A new pair cannot resurrect a withdrawn job.
"""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from virtual_relay import Client, Checkpoint, Relay, pair_out_of_band

PIN = "564a98d5361b5c6daf8c4772e230122c342020a85722c2e5a57617669b7993bd"
SOURCE = HERE.parent / "creative/w28-event.json"


def fixture():
    raw = SOURCE.read_bytes().replace(b"\r\n", b"\n")
    if sha256(raw).hexdigest() != PIN:
        raise ValueError("unreviewed W28 fixture")
    row = json.loads(raw)
    if (row["state"] != "ACCEPTED" or row["verified_checklists"] != 1
            or not row["withdrawn_after_test"] or row["checkpoint"] != "committed"
            or row["duplicate_effects"] or row["wrong_target_effects"]):
        raise ValueError("fixture status")
    cursor = json.dumps({"cursor": row["cursor"], "sha256": row["artifact"]}, sort_keys=True)
    return Checkpoint(row["job"], 1, cursor, row["receipt"]), row["artifact"]


class Receiver(Client):
    """Private historical fixture projection with one stable job/effect pair."""
    def __init__(self, path):
        super().__init__("phone-fixture")
        self.expected, self.artifact = fixture()
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS projection (
                job TEXT PRIMARY KEY, effect TEXT UNIQUE NOT NULL,
                digest TEXT, withdrawn INTEGER NOT NULL CHECK(withdrawn IN (0,1)))""")

    def commit_checkpoint(self, checkpoint):
        if checkpoint != self.expected:
            raise PermissionError("not the reviewed checkpoint")
        payload = json.loads(checkpoint.cursor)
        with closing(sqlite3.connect(self.path)) as db, db:
            try:
                db.execute("INSERT INTO projection VALUES(?,?,?,0)",
                           (checkpoint.job, checkpoint.effect_id, payload["sha256"]))
            except sqlite3.IntegrityError:
                raise PermissionError("duplicate or withdrawn") from None

    def read(self):
        with closing(sqlite3.connect(self.path)) as db:
            data = db.execute("SELECT effect, digest, withdrawn FROM projection WHERE job=?",
                              (self.expected.job,)).fetchone()
        if data is None:
            return None
        if data[0] != self.expected.effect_id or data[2] or data[1] != self.artifact:
            raise PermissionError("withdrawn or mismatched")
        return data[1]

    def withdraw(self, host, relay):
        if host.name not in self.channels:
            raise PermissionError("no session")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""INSERT INTO projection VALUES(?,?,NULL,1)
                          ON CONFLICT(job) DO UPDATE SET withdrawn=1, digest=NULL""",
                       (self.expected.job, self.expected.effect_id))
        relay.purge(self.channels[host.name].session)
        self.revoke(host.name)
        host.revoke(self.name)
        self.checkpoints.clear()


def refused(action, kind=PermissionError):
    try:
        action()
    except kind:
        return
    raise AssertionError("unexpected acceptance")


def replay(path):
    task, digest = fixture()
    relay, host, receiver = Relay(), Client("windows-fixture"), Receiver(path)
    initial = pair_out_of_band(host, receiver)
    packet = host.seal(receiver.name, task)
    if any(value.encode() in packet.header() + packet.sealed for value in (task.job, task.effect_id, digest)):
        raise AssertionError("plaintext metadata")
    relay.offer(packet)
    receiver.connected = False
    refused(lambda: relay.deliver(receiver), ConnectionError)
    receiver.connected = True
    if relay.deliver(receiver) != task or receiver.read() != digest:
        raise AssertionError("handoff mismatch")
    refused(lambda: receiver.resume(packet))
    host.revoke(receiver.name)
    receiver = Receiver(path)
    if pair_out_of_band(host, receiver) == initial or receiver.read() != digest:
        raise AssertionError("reopen failed")
    refused(lambda: receiver.resume(packet))
    refused(lambda: receiver.resume(host.seal(receiver.name, task)))
    with closing(sqlite3.connect(path)) as db:
        count, = db.execute("SELECT count(*) FROM projection WHERE withdrawn=0").fetchone()
    if count != 1:
        raise AssertionError("duplicate projection")
    pending = host.seal(receiver.name, task)
    relay.offer(pending)
    receiver.connected = False
    receiver.withdraw(host, relay)
    if relay.pending:
        raise AssertionError("withdrawal failed to purge")
    receiver = Receiver(path)
    pair_out_of_band(host, receiver)
    refused(receiver.read)
    refused(lambda: receiver.resume(pending))
    refused(lambda: receiver.resume(host.seal(receiver.name, task)))
    with closing(sqlite3.connect(path)) as db:
        tombstones = db.execute("SELECT digest, withdrawn FROM projection").fetchall()
    if tombstones != [(None, 1)]:
        raise AssertionError("withdrawal did not erase the result")
    return dict(scope="virtual encrypted local fixture only", origin="SIM", source_sha256=PIN,
                job=task.job, artifact_sha256=digest, effect_id=task.effect_id, cursor=json.loads(task.cursor)["cursor"],
                accepted_before_withdraw=count, active_after_withdraw=0, fresh_pairing=True,
                offline_queued=True, redelivery_refused=True, withdrawal_persisted=True,
                execution_count=0, live_transport=False, physical=False)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(replay(Path(tmp) / "receipt.sqlite"), sort_keys=True, indent=2))
