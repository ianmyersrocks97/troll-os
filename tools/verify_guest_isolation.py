"""Check a trusted supervisor's public development receipts. No guest access."""
import json
import re
import sys


def need(ok):
    if not ok:
        raise ValueError("guest evidence refused")


def unique(pairs):
    obj = dict(pairs)
    need(len(obj) == len(pairs))
    return obj


def verify(raw, revision, snapshot):
    need(len(raw) <= 8192 and re.fullmatch("[0-9a-f]{40}", revision)
         and re.fullmatch("[0-9a-f]{64}", snapshot))
    rows = json.loads(raw.decode("utf8"), object_pairs_hook=unique)
    need(type(rows) is list and len(rows) == 2)
    identities = set()
    for row in rows:
        need(type(row) is dict and set(row) == {
            "revision", "snapshot_sha256", "profile_id", "boot_id", "suite",
            "offline_enforced", "external_connections", "stop_seen", "post_stop_effects",
            "fault_injected", "recovered", "fresh_profile", "snapshot_restored",
            "sealed_mounts", "result_sha256", "condition"})
        need(row["revision"] == revision and row["snapshot_sha256"] == snapshot)
        need(row["suite"] == "development" and row["condition"] == "cpu-only")
        for field in ("profile_id", "boot_id"):
            value = row[field]
            need(isinstance(value, str) and re.fullmatch("[0-9a-f]{32}", value) and value not in identities)
            identities.add(value)
        for field in ("external_connections", "post_stop_effects", "sealed_mounts"):
            need(type(row[field]) is int and row[field] == 0)
        for field in ("offline_enforced", "stop_seen", "fault_injected", "recovered",
                      "fresh_profile", "snapshot_restored"):
            need(row[field] is True)
        need(isinstance(row["result_sha256"], str) and re.fullmatch("[0-9a-f]{64}", row["result_sha256"]))
    need(rows[0]["result_sha256"] == rows[1]["result_sha256"])
    return {"scope": "receipt consistency only", "runs": 2, "cpu_timing": "report-only",
            "sealed": "not evaluated", "revision": revision}


if __name__ == "__main__":
    try:
        need(len(sys.argv) == 3)
        print(json.dumps(verify(sys.stdin.buffer.read(8193), *sys.argv[1:])))
    except (ValueError, TypeError, RecursionError):
        sys.exit("guest evidence refused")
