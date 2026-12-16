"""W27-SIM. Fixed local evidence only. The sole CLI is test_contribution_scenarios.py."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import stat
from typing import NamedTuple


if __name__ == "__main__":
    raise SystemExit(2)


ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
PACKETS = "ledger/overseer/packets/"
CAPSULE = "90b702614b588d1c58401a06a081830839aa3479cd49c11ab04f5f4d06d9f7bf"
CATALOG = "81db63e5a176721b4f42cdc749f71877553788736ea2792e579b3af90230caae"
PAIR, PACK = "W19-PAIR", "W26-QUARANTINE"
PHASES = ("before", "after")
GROUPS = ("test", "contract", "security")
LOGS = tuple(f"{p}-{g}.log" for p in PHASES for g in GROUPS)
# Build, integration, digest of the 18 recorded checksums in phase/key order.
PINS = {
    PAIR: ("720153d0f62b61dfe2731af9d84653423fba64cd", "9bff54a44209007080f6ece62bce3e3042949b78",
           "2ae9534a5992f526e2c741c90664255f644ecc6fabc56fc21e583b7014811764"),
    PACK: ("de0e2f17182261598f023140968d8113f2f57735", "efe0c94d607dbbf61fe9407f5140e5fcf6eeb2be",
           "f31499206fbff8f1eaf296c3a606b5d81b5a30c50945bed0978dc11ae08a27a4"),
}


def require(ok):
    if not ok:
        raise ValueError("invalid local trial")


def digest(raw):
    return sha256(raw).hexdigest()


RECORDS = ("integration.json", "protected.json", "review.md")
FILES = {f"{PACKETS}{task}/a1/{name}" for task in PINS for name in RECORDS + LOGS}
FILES.update({"catalog/HIVE_catalog_620_flagged_v2.csv", PACKETS + "W27/a1/s9-inputs.json"})


def read_fixed(relative, limit):
    """Only internal constants select files. Refuse aliases before opening."""
    require(type(relative) is str and relative in FILES and type(limit) is int and 0 < limit <= 125000)
    path = ROOT / relative
    require(Path.cwd().as_posix() == ROOT.as_posix() and path.is_relative_to(ROOT))
    levels = len(path.relative_to(ROOT).parts)
    for part in (*reversed(path.parents[:levels]), path):
        info = part.lstat()
        require(not (info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT))
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= limit)
    require(path.resolve(strict=True).as_posix() == path.as_posix())
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    require(len(raw) == info.st_size)
    return raw


def pinned(raw, expected):
    require(type(raw) is bytes and digest(raw) == expected)
    return raw


def decimal(text):
    require(re.fullmatch(r"(?:0|[1-9][0-9]{0,5})\.[0-9]{1,3}", text))
    return Decimal(text)


def integer(text):
    require(re.fullmatch(r"0|[1-9][0-9]{0,7}", text))
    return int(text)


def document(raw):
    def unique(items):
        result = dict(items)
        require(len(result) == len(items) <= 32)
        return result

    require(type(raw) is bytes and 0 < len(raw) <= 20000)
    item = json.loads(raw.decode("utf8"), object_pairs_hook=unique, parse_constant=integer,
                      parse_float=decimal, parse_int=integer)
    require(type(item) is dict)
    return item


def same(actual, expected):
    """Check exact types as well as values, including nested JSON counters."""
    require(type(actual) is type(expected))
    if type(expected) is dict:
        require(actual.keys() == expected.keys())
        for key in expected:
            same(actual[key], expected[key])
    else:
        require(actual == expected)


def commands(task):
    # These literal records are inert. Compare inline command payloads by digest only.
    trial = "paired_trial" if task == PAIR else "skill_quarantine"
    py = "D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe"
    expected = {g: [py, "-IB", f"scaffold/runner/test_{trial}.py", g] for g in GROUPS}
    expected["no_duplicate_effects"] = expected["test" if task == PAIR else "contract"]
    expected["no_duplicate_receipts"] = ["python", "-IB", "scaffold/durable/test_receipt_effect.py", "test"]
    expected["authority"] = ["python", "-IB", "scaffold/runner/test_stage_receipt.py", "security"]
    if task == PAIR:
        expected["fallback"] = ["python", "-IB", "scaffold/runner/test_file_primitives.py", "test"]
        expected["prior-security"] = ["python", "-IB", "scaffold/runner/test_resource_window.py", "security"]
        extra, pin = "deps", "fd5d7cdab1b652ab8a22d2c6d7532206e2193fe5708265666976c64fc3d1ee07"
    else:
        expected["fallback"] = ["python", "-IB", "scaffold/runner/test_site_recipe.py", "contract"]
        expected["archive"] = ["python", "-IB", "scaffold/runner/test_file_primitives.py", "security"]
        extra, pin = "sightings", "e5cb237a3be3ab7cc7b4d4b96df87c5ab454cb49393db5a76fbdd471cdb6fcb3"
    expected[extra] = ["python", "-IB", "-S", "-c", pin]
    return expected, extra


def provenance(task, record, protection, review, links):
    build, merge, checksums = PINS[task]
    require(review.decode().splitlines()[:2] == [
        "ACCEPT", f"family=claude model=claude-sonnet-5-5 built_sha={build}"])
    require(protection["continuation_head"] == merge and protection["matched"] is True)
    same(protection["validator_exit"], 0)
    for key in ("repository_or_fixture_changes", "paths_changed", "manifest_drift"):
        same(protection[key], [])
    require(set(record) == {"id", "built_commit", "commit", "before", "after", "evidence", "hashes"})
    require((record["id"], record["built_commit"], record["commit"]) == (task, build, merge))
    expected, extra = commands(task)
    hashes = []
    for phase, revision, branch in (("before", build, f"hive/{task}-a1"), ("after", merge, "hx/next03-20261213")):
        rows = record[phase]
        require(rows.keys() == expected.keys())
        for key in sorted(rows):
            row = rows[key]
            require(set(row) == {"command", "revision", "branch", "exit", "log", "sha256", "seconds"})
            command = row["command"]
            if key == extra:
                command = command[:-1] + [digest(command[-1].encode())]
            require(command == expected[key] and row["revision"] == revision and row["branch"] == branch)
            same(row["exit"], 0)
            require(type(row["seconds"]) is Decimal and 0 < row["seconds"] <= 120)
            require(row["log"] == f"{phase}-{key}.log" and re.fullmatch("[0-9a-f]{64}", row["sha256"]))
            hashes.append(row["sha256"])
            if key in GROUPS:
                require(links[row["log"]]["sha256"] == row["sha256"])
    require(digest("".join(hashes).encode()) == checksums)
    evidence = record["evidence"]
    order = reversed(GROUPS) if task == PAIR else GROUPS
    require(list(evidence.values()) == [f"after-{g}.log" for g in order])
    same(record["hashes"], {k: links[v]["sha256"] for k, v in evidence.items()})


def checked_log(raw, link):
    same(link["bytes"], len(raw))
    return pinned(raw, link["sha256"])


def inputs():
    csv = pinned(read_fixed("catalog/HIVE_catalog_620_flagged_v2.csv", 125000), CATALOG)
    for identity in (b"HIVE-597", b"HIVE-598", b"HIVE-599", b"HIVE-535"):
        require(sum(line.startswith(identity + b",") for line in csv.splitlines()) == 1)
    capsule = document(pinned(read_fixed(PACKETS + "W27/a1/s9-inputs.json", 4096), CAPSULE))
    require(capsule["base"] == "4f3b1265cb326275fc3e1dfe97ff81fda8cc48f2")
    require(capsule["integrations"].keys() == capsule["logs"].keys() == PINS.keys())
    logs = {}
    for task, (build, merge, _) in PINS.items():
        folder = f"{PACKETS}{task}/a1"
        meta, links = capsule["integrations"][task], capsule["logs"][task]
        require(meta["relative_dir"] == folder and (meta["accepted_build"], meta["merge"]) == (build, merge))
        require((meta["builder"], meta["reviewer"]) == ("codex", "claude") and meta["runtime"] is True)
        same(meta["after"], 9)
        require(set(links) == set(LOGS))
        files = RECORDS
        require(set(meta["hashes"]) == set(files))
        record, protection, review = [pinned(read_fixed(f"{folder}/{name}", 20000), meta["hashes"][name])
                                      for name in files]
        provenance(task, document(record), document(protection), review, links)
        logs[task] = {}
        for name in LOGS:
            logs[task][name] = checked_log(read_fixed(f"{folder}/{name}", 1024), links[name])
    return logs


# The closed file_checksum fixtures in paired_trial.PUBLIC, never caller data.
A, B = bytes(range(128)), bytes(range(256)) * 12
CONTENT = tuple(digest(blob) for blob in (A, B))
ORDERS = (("direct", "ab"), ("copy", "ab"), ("copy", "ba"), ("direct", "ba"))
TIMES = ("setup_ms", "first_ms", "warm_ms", "cancel_ms", "close_ms")
COUNTS = ("tx", "rx", "work_bytes", "copied", "input", "attempts", "accepted", "cancelled", "errors", "receipts")
CHECKS = {
    "contract": ("cross_peer", "withdraw", "cancel", "pressure", "expiry", "stale", "withdraw_at_commit"),
    "security": ("missing reaped", "wrong_worker reaped", "wrong_driver reaped", "timeout reaped",
                 "malformed_frame", "source_scope_operation_role_digest_expired_gateway_denied",
                 "changed_equal_length_malformed_local_retained"),
}


def pair(logs, phase):
    def body(group):
        lines = logs[f"{phase}-{group}.log"].decode("ascii").splitlines()
        require(lines[-1].startswith("PASS job_cleanup seconds ") and decimal(lines[-1].split()[-1]) > 0)
        require(lines[-2] == "PASS " + group)
        return lines[:-2]

    rows = []
    *sessions, count = body("test")
    require(len(sessions) == len(ORDERS))
    for index, (arm, order) in enumerate(ORDERS):
        tokens = sessions[index].split(" ")
        require(tokens[:5] == ["PAIR", arm, "order", str(index + 1), order])
        require(len(tokens) == 35 and set(tokens[5::2]) == set(TIMES + COUNTS))
        row = {k: (decimal(v) if k in TIMES else integer(v)) for k, v in zip(tokens[5::2], tokens[6::2])}
        payload = len(A) + len(B) + len(A if order == "ab" else B)
        require((row["input"], row["work_bytes"]) == (payload, payload + 1553))
        require(tuple(row[k] for k in COUNTS[5:]) == (3, 2, 1, 0, 2))
        pipe = row["tx"] + row["rx"]
        require(0 < row["rx"] < row["input"] <= row["tx"] and row["work_bytes"] < pipe <= 16384)
        require(0 < row["copied"] < pipe if arm == "copy" else row["copied"] == 0)
        require(all(0 < row[k] <= 24000 for k in TIMES))
        rows.append(row)
    require(count == "COUNT attempts 12 accepted 8 cancelled 4 errors 0 receipts 8 replay_unchanged 8 input 19200")
    retry, *controls = body("contract")
    require(retry == "COUNT disconnect 1 attempts 2 accepted 1 receipts 1 bytes 256 retry 1 stale_rejected 1")
    for key, lines in (("contract", controls), ("security", body("security"))):
        require(lines == ["PASS " + name for name in CHECKS[key]])
    return rows


def pack(raw, phase, group):
    row = document(raw)
    expected = dict(activation="NOT_RUN", child_exit=0, cleaned=True, group=group, model_calls=0,
                    package_files=209, paid_usd=0, scope="synthetic-only", violations=0)
    if group == "test":
        details = dict(after_auth_pressure="held", archive_bytes=664, inventory_bytes=586,
                       reauthorized=True, replay="unchanged", sightings=2, withdrawn=True)
        counts = (8, 3 * details["archive_bytes"], 1314, 2, 3, 1)
    elif group == "contract":
        details = dict(context_denials=4, deadline_held=True, gateway_refused=True, invalid_grants=4,
                       nonconsent=4, sensor_denials=9, stop_latched=True)
        counts = (22, 664, 1314, 1, 1, 0)
    else:
        require(group == "security")
        details = dict(archive_controls=15, bad_signatures=3, issuer_controls=4,
                       operation_limit=True, signed_negatives=24)
        counts = (48, 25772 if phase == "before" else 25774, 650, 1, 24, 0)
    expected.update(details=details, **dict(zip(("operations", "input_bytes", "staged_bytes",
                                               "gateway_calls", "valid_test_signatures", "imports"), counts)))
    for key in ("verify_ms", "trial_s", "wall_s"):
        require(type(row[key]) is Decimal)
        expected[key] = row[key]
    same(row, expected)
    require(0 < row["verify_ms"] <= 1000 * row["trial_s"] <= 15000 and row["trial_s"] <= row["wall_s"] <= 40)
    return row


class Sample(NamedTuple):
    operations: int
    payload: int | None
    local: int | None
    # Historical checksum observations only. A pack import never enters this tuple.
    observed: tuple = ()


def observations():
    logs = inputs()
    samples = []
    for phase in PHASES:
        sessions = pair(logs[PAIR], phase)
        for arm in ("direct", "copy"):
            selected = [(r, order) for r, (path, order) in zip(sessions, ORDERS) if path == arm]
            seen = tuple(CONTENT[int(ch == "b")] for _, order in selected for ch in order)
            samples.append(Sample(*(sum(r[k] for r, _ in selected) for k in ("attempts", "input", "copied")), seen))
        # Disconnect plus replacement attempt. Recovery wire and time breakdowns are absent.
        samples.append(Sample(2, 2 * len(A), None, CONTENT[:1]))
        for group in GROUPS:
            row = pack(logs[PACK][f"{phase}-{group}.log"], phase, group)
            samples.append(Sample(row["operations"], row["input_bytes"], row["staged_bytes"]))
    return logs, tuple(samples)


# One tick per attempt or operation, plus one per started 128 B in each
# aggregate byte counter. The two byte counters round separately per sample.
PER_SAMPLE = 48 + 49152 // 128 + 32768 // 128
CAP = 12 * PER_SAMPLE


def bounded(value, limit):
    require(type(value) is int and 0 <= value <= limit)


def meter(sample):
    require(type(sample) is Sample)
    bounded(sample.operations, 48)
    require(type(sample.observed) is tuple and len(sample.observed) <= sample.operations)
    require(all(type(key) is str and key in CONTENT for key in sample.observed))
    floor = sample.operations
    for value, limit in ((sample.payload, 49152), (sample.local, 32768)):
        if value is not None:
            bounded(value, limit)
            require(sample.operations or not value)
            floor += (value + 127) // 128
    if sample.observed:
        require(sample.payload is not None and sample.payload >= sum(
            len(A) if key == CONTENT[0] else len(B) for key in sample.observed))
    bounded(floor, PER_SAMPLE)
    return floor, None not in (sample.payload, sample.local)


class Probe(NamedTuple):
    """A synthetic reference to a whole measured group, never a new result."""
    index: int
    new_request: bool = False
    new_session: bool = False
    alternate_owner: bool = False
    hold: str = ""


HOLDS = ("", "missing-evidence", "missing-consent", "pressure", "partial", "unverified", "withdrawn",
         "stale", "signed-only", "gate-closed")


class Scenario(NamedTuple):
    known_ticks: int
    total_ticks: int | None
    remaining: int | None
    shortfall: int | None
    observations: int
    distinct_inputs: int
    repeat_references: int


def project(samples, probes, budget):
    bounded(budget, CAP)
    require(type(samples) is tuple and len(samples) <= 12 and type(probes) is tuple and len(probes) <= 48)
    selected, held = set(), set()
    for ref in probes:
        require(type(ref) is Probe)
        bounded(ref.index, len(samples) - 1)
        require(type(ref.new_request) is bool and type(ref.new_session) is bool and ref.alternate_owner is False)
        require(type(ref.hold) is str and ref.hold in HOLDS)
        selected.add(ref.index)
        if ref.hold:
            held.add(ref.index)
    floor, complete, observed = 0, True, []
    for index in selected:
        row = samples[index]
        ticks, known = meter(row)
        floor += ticks
        complete &= known
        # Negative controls can only suppress the sample's comparison data.
        # A clean duplicate cannot clear a hold. Historical effort remains.
        if index not in held:
            observed.extend(row.observed)
    bounded(floor, CAP)
    return Scenario(floor, floor if complete else None, max(0, budget - floor) if complete else None,
                    max(0, floor - budget) if complete else None, len(observed), len(set(observed)),
                    len(probes) - len(selected))


# These two immutable inputs are a separate, same-host observation. Never backfill the W27 totals.
RECOVERY_RAW = PACKETS + "HX-MASTER/a2/run-01.json"
RECOVERY_VIEW = PACKETS + "HX-MASTER/a2/recovery-v2.json"
RECOVERY_SHA = "69f334b4ebc207b00f4552ccd4ac628c8d0af207c8ceec000ebe08f167e406ad"
VIEW_SHA = "cefa7f216a2b7d5beb015371c96002529974b63813d65945d347a51fcc3b321f"
FILES.update({RECOVERY_RAW, RECOVERY_VIEW})


def recent_recovery():
    """Use only an exact host observation and its separately sealed projection."""
    raw = pinned(read_fixed(RECOVERY_RAW, 125000), RECOVERY_SHA)
    projection = document(pinned(read_fixed(RECOVERY_VIEW, 12000), VIEW_SHA))
    original = json.loads(raw)
    require(original["status"] == "PASS" and original["cleaned"] is True and original["credits_issued"] == 0)
    require(canonical_connections(original["trial"]["connections"]) == canonical_connections(projection["connections"]))
    require(projection["source_sha256"] == digest(raw) and projection["schema"] == original["schema"])
    require(original["historical_recovery_copy_bytes"] == {"before": None, "after": None})
    same(original["exit_code"], 0)
    return projection


def canonical_connections(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def recovery_samples(batches):
    """Check synthetic scenarios. Only recent_recovery() authenticates measured evidence."""
    require(type(batches) is tuple and 1 <= len(batches) <= 12)
    jobs, receipts, inputs_seen, result = set(), set(), set(), []
    for data in batches:
        require(type(data) is dict and set(data) == {"schema", "source_sha256", "connections"})
        require(data["schema"] == "hx-w33-recovery-v2")
        rows = data["connections"]
        require(type(rows) is list and len(rows) == 2)
        copies = []
        for number, row in enumerate(rows, 1):
            require(type(row) is dict and set(row) == {
                "attempt", "connection", "operation", "job_hash", "generation", "owner_hash", "frames", "tx",
                "rx", "work_bytes", "input_sha256", "input_bytes", "forward", "copied", "reason", "receipt"})
            for field in ("attempt", "connection"):
                same(row[field], number)
            for token in (data["source_sha256"], row["job_hash"], row["owner_hash"], row["input_sha256"]):
                require(type(token) is str and re.fullmatch(r"[0-9a-f]{64}", token))
            bounded(row["generation"], 2**63-1)
            require(row["generation"] and row["operation"] == "file_checksum" and row["input_sha256"] in CONTENT)
            same(row["input_bytes"], len(A) if row["input_sha256"] == CONTENT[0] else len(B))
            require(type(row["forward"]) is bool and type(row["frames"]) is list and 0 < len(row["frames"]) <= 256)
            totals = {"tx": 0, "rx": 0}
            count = 0
            for frame in row["frames"]:
                require(type(frame) is list and len(frame) == 3)
                direction, size, delta = frame
                require(direction in totals)
                bounded(size, 8192)
                bounded(delta, size)
                require(size and (delta == 0 or (row["forward"] and delta == size)))
                totals[direction] += size + 2
                count += delta
            for direction, size in totals.items():
                same(row[direction], size)
                require(size > 0)
            bounded(row["work_bytes"], sum(totals.values())-1)
            require(row["work_bytes"] >= row["input_bytes"] and sum(totals.values()) < 131072)
            if row["copied"] is not None:
                same(row["copied"], count)
            copies.append(row["copied"])
        lost, won = rows
        require(lost["reason"] == "disconnect" and lost["receipt"] is None and won["reason"] is None)
        require(type(won["receipt"]) is str and re.fullmatch(r"[0-9a-f]{64}", won["receipt"]))
        require(lost["owner_hash"] != won["owner_hash"] and lost["generation"] < won["generation"])
        require(lost["job_hash"] == won["job_hash"] and lost["input_sha256"] == won["input_sha256"])
        require(won["receipt"] not in receipts and won["job_hash"] not in jobs and won["input_sha256"] not in inputs_seen)
        receipts.add(won["receipt"])
        jobs.add(won["job_hash"])
        inputs_seen.add(won["input_sha256"])
        sample = Sample(2, sum(r["input_bytes"] for r in rows), None if None in copies else sum(copies),
                        (won["input_sha256"],))
        meter(sample)
        result.append(sample)
    return tuple(result)
