"""Pantheon WO-17. Replay only the two fixed synthetic telemetry channels."""
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from community_fixture import IdleNode

MANIFEST = "2f347f434494d747419f804d7f995ede3820a5767b48f786a62b057ce2b347f9"


def pinned(name, digest):
    path = HERE / name
    if path.resolve() != path or not path.is_file():
        raise ValueError("unexpected fixture path")
    with path.open("rb") as stream:
        raw = stream.read(4097).replace(b"\r\n", b"\n")
    if len(raw) > 4096 or sha256(raw).hexdigest() != digest:
        raise ValueError("unreviewed fixture")
    return json.loads(raw)


def replay(*, cursor=0, ready=lambda: True):
    """Resume from a count of accepted samples. Never persist changes during replay."""
    manifest = pinned("foundry-capabilities.json", MANIFEST)
    data = pinned("foundry-sim.json", manifest["sha256_lf"])
    limits = manifest["limits"]
    keys = [item["field"] for item in manifest["channels"]]
    if (data["origin"] != "SIM" or data["columns"] != ["sequence", "time_ms", *keys]
            or len(data["samples"]) != limits["samples"] or data["period_ms"] != limits["period_ms"]
            or type(cursor) is not int or not 0 <= cursor <= limits["samples"]):
        raise ValueError("fixture contract")
    frames = []
    for i, row in enumerate(data["samples"]):
        if i >= cursor and ready() is not True:
            break
        if (len(row) != len(data["columns"]) or not all(type(x) is int for x in row)
                or row[:2] != [i + 1, i * limits["period_ms"]]):
            raise ValueError("invalid sequence or sample")
        for value, channel in zip(row[2:], manifest["channels"]):
            low, high = channel["range"]
            if not low <= value <= high:
                raise ValueError("sample out of bounds")
        if i >= cursor:
            frames.append(dict(zip(data["columns"], row)))
    end = cursor + len(frames)
    return dict(origin="SIM", physical=False, device_access=False, effects=[],
                source_sha256=manifest["sha256_lf"], manifest_sha256=MANIFEST,
                cursor=end, complete=end == limits["samples"], frames=frames)


def community():
    """Prove preemption and one rehearsal point in an ephemeral kv fixture."""
    db = sqlite3.connect(":memory:", isolation_level=None)
    try:
        db.execute("CREATE TABLE kv(key TEXT PRIMARY KEY, value TEXT)")
        store = SimpleNamespace(db=db)
        node = IdleNode(store)
        for scenario, failure in (("no_consent", PermissionError), ("pressure", InterruptedError),
                                  ("withdraw", InterruptedError)):
            if scenario != "no_consent":
                node.opt_in()
            polls = 0
            def available():
                nonlocal polls
                polls += 1
                if scenario == "withdraw" and polls == 4:
                    node.withdraw()
                return not (scenario == "pressure" and polls == 4)
            try:
                node.run(lambda: False, resources_available=available)
            except failure:
                if node.credit() or polls != (0 if scenario == "no_consent" else 4):
                    raise AssertionError("unexpected preemption point")
            else:
                raise AssertionError("unexpected acceptance")
        node.opt_in()
        result = node.run(lambda: False, resources_available=lambda: True)
        node.withdraw()
        fresh = IdleNode(store)
        fresh.opt_in()
        try:
            fresh.run(lambda: False)
        except PermissionError:
            if fresh.credit() != 1 or result["answer"] != result["verified"] or result["monetary"]:
                raise AssertionError("invalid credit")
        else:
            raise AssertionError("duplicate test credit")
        return dict(result, consent_checked=True, pressure_stopped_at_poll=4,
                    withdrawal_stopped_at_poll=4, replay_points=fresh.credit(), real_credit=False)
    finally:
        db.close()


if __name__ == "__main__":
    print(json.dumps(dict(order="Pantheon/WO-17", gap="AQ-16", origin="SIM",
                          replay=replay(), community=community()), indent=2))
