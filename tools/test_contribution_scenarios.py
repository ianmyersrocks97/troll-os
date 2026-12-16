"""Closed W27-SIM checks. Run from the integration root under Windows Python 3.11 -IB."""
from copy import deepcopy
from fractions import Fraction
from itertools import product
from math import ceil
from pathlib import Path
import sys

if (sys.version_info[:2] != (3, 11) or sys.platform != "win32" or not sys.flags.isolated
        or not sys.dont_write_bytecode or sys.flags.optimize or len(sys.argv) != 2
        or sys.argv[1] not in ("test", "contract", "security")):
    raise SystemExit(2)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_contribution_scenarios as c
from check_contribution_scenarios import Probe, Sample, Scenario, project, require


def refuses(fn, *args):
    try:
        fn(*args)
    except (ValueError, KeyError, TypeError, IndexError):
        return
    raise AssertionError


# Independent arm totals, durations in hundredths of a millisecond.
# TX, RX, pipe, work, copied, setup, first, warm, cancel, close, five timed segments.
ARMS = (
    (15875, 3549, 19424, 12706, 0,     101831, 235758, 304479, 252522, 3460, 898050),
    (15876, 3550, 19426, 12706, 17639,  99345, 364171, 343683, 248784, 3328, 1059311),
    (15873, 3550, 19423, 12706, 0,     103426, 600879, 467293, 449230, 3994, 1624822),
    (15877, 3555, 19432, 12706, 17642, 109968, 1408199, 474666, 454193, 3389, 2450415),
)
# Verification microseconds, trial milliseconds, wall milliseconds.
PACK_TIMES = ((48257, 155, 2388), (15092, 128, 2282), (366843, 500, 2626),
              (49170, 248, 2969), (15861, 161, 2936), (370398, 503, 2703))


def test(logs, samples):
    for n, phase in enumerate(c.PHASES):
        sessions = c.pair(logs[c.PAIR], phase)
        raw = logs[c.PAIR][phase + "-test.log"].decode().splitlines()[:4]
        for j, indices in enumerate(((0, 3), (1, 2))):
            total = {k: sum(sessions[i][k] for i in indices) for k in c.COUNTS + c.TIMES}
            # Re-read raw numeric tokens as exact rational numbers in a separate pass.
            for key, value in total.items():
                require(value == sum(Fraction(line[line.index(key) + 1]) for line in
                                     (raw[i].split() for i in indices)))
            tx, rx = total["tx"], total["rx"]
            times = tuple(total[k] * 100 for k in c.TIMES)
            require((tx, rx, tx + rx, total["work_bytes"], total["copied"], *times, sum(times)) == ARMS[n*2+j])
            require(total["input"] == 9600 and total["work_bytes"] - total["input"] == 3106)
            require(total["attempts"] == 6 and total["accepted"] == total["receipts"] == 4)
            require(total["cancelled"] == 2 and total["errors"] == 0)
            require(samples[n*6+j].observed == c.CONTENT + c.CONTENT[::-1])
        for j, group in enumerate(c.GROUPS):
            row = c.pack(logs[c.PACK][f"{phase}-{group}.log"], phase, group)
            require(tuple(row[k]*1000 for k in ("verify_ms", "trial_s", "wall_s")) == PACK_TIMES[n*3+j])
        require(samples[n*6+2] == Sample(2, 256, None, c.CONTENT[:1]))
        require(tuple(c.meter(row) for row in samples[n*6:n*6+6]) == (
            (81, True), (219, True), (4, False), (35, True), (39, True), (256, True)))
    all_refs = tuple(map(Probe, range(12)))
    require(project(samples, all_refs, 1800) == Scenario(1268, None, None, None, 18, 2, 0))
    require(c.observations() == (logs, samples))


def contract(logs, samples):
    # Equal workload with tight, exact and relaxed ceilings. No state between calls.
    for budget in (0, 80, 81, 82, 218, 219, 220, c.CAP):
        for index in (0, 1, 6, 7):
            expected = (81, 219)[index % 2]
            result = project(samples, (Probe(index),), budget)
            require(result == Scenario(expected, expected, max(budget-expected, 0), max(expected-budget, 0), 4, 2, 0))
    refs = (Probe(0), Probe(0, True), Probe(0, new_session=True), Probe(0, True, True))
    require(project(samples, refs, 81) == Scenario(81, 81, 0, 0, 4, 2, 3))
    require(project(samples, (Probe(2), Probe(2, True)), 0) == Scenario(4, None, None, None, 1, 1, 1))
    require(project(samples, (), 32) == Scenario(0, 0, 32, 0, 0, 0, 0))
    require(project(samples, (Probe(3), Probe(4), Probe(5)), 330) == Scenario(330, 330, 0, 0, 0, 0, 0))
    for hold in c.HOLDS[1:]:
        held = (Probe(0, hold=hold), Probe(0, True, True))
        for order in (held, held[::-1]):
            require(project(samples, order, 82) == Scenario(81, 81, 1, 0, 0, 0, 1))
    for unknown in (Sample(1, None, 0), Sample(1, 0, None), Sample(1, None, None)):
        require(project((unknown,), (Probe(0),), 1) == Scenario(1, None, None, None, 0, 0, 0))
    # Exhaust all short lists over 3 distinct batches. Oracle uses occurrence
    # tests per batch and rational ceiling, independent of set and block division.
    trial = (Sample(1, 0, 0), Sample(1, 128, 0, c.CONTENT[:1]), Sample(2, 129, 1, c.CONTENT[:1]))
    for size in range(5):
        for sequence in product(range(3), repeat=size):
            rows = [v for i, v in enumerate(trial) if i in sequence]
            ticks = sum(s.operations + ceil(Fraction(s.payload, 128)) + ceil(Fraction(s.local, 128)) for s in rows)
            seen = sum(len(s.observed) for s in rows)
            probes = tuple(map(Probe, sequence))
            for budget in range(10):
                expected = Scenario(ticks, ticks, max(0, budget-ticks), max(0, ticks-budget),
                                    seen, int(seen > 0), size - len(rows))
                require(project(trial, probes, budget) == project(trial, probes[::-1], budget) == expected)
    for operations, payload, local in product((1, 2, 48), (0, 1, 127, 128, 129, 49152), (0, 1, 127, 128, 129, 32768)):
        expected = operations + ceil(Fraction(payload, 128)) + ceil(Fraction(local, 128))
        require(c.meter(Sample(operations, payload, local)) == (expected, True))
    full = (Sample(48, 49152, 32768),) * 12
    require(project(full, tuple(map(Probe, range(12))) * 4, 0) == Scenario(8256, 8256, 0, 8256, 0, 0, 36))


def security(logs, samples):
    # Substitute one byte in every permitted file independently in memory. This
    # covers even plausible same-length metadata changes before semantic parsing.
    read = c.read_fixed
    originals = {name: read(name, 125000) for name in c.FILES}
    require(len(originals) == 22 and len(originals.keys() - {c.RECOVERY_VIEW, c.RECOVERY_RAW}) == 20)
    try:
        for target, raw in originals.items():
            changed = raw[:1] + bytes([raw[1] ^ 1]) + raw[2:]
            c.read_fixed = lambda name, limit: changed if name == target else originals[name]
            refuses(c.recent_recovery if target in (c.RECOVERY_RAW, c.RECOVERY_VIEW) else c.inputs)
    finally:
        c.read_fixed = read
    for path in ("", "../", "test.log", c.PACKETS + "W27/a1/./s9-inputs.json", "name:stream"):
        refuses(read, path, 512)
    for malformed in (b'{"a":0,"a":1}', b'{"n":NaN}', b'{"n":Infinity}', b'{"n":1e999}',
                      b'{"n":-0}', b'{"n":1.0001}', b'{"n":123456789}', b"{}" * 10001):
        refuses(c.document, malformed)
    capsule = c.document(originals[c.PACKETS + "W27/a1/s9-inputs.json"])
    for task in c.PINS:
        folder = f"{c.PACKETS}{task}/a1/"
        links = capsule["logs"][task]
        record = c.document(originals[folder + "integration.json"])
        protection = c.document(originals[folder + "protected.json"])
        review = originals[folder + "review.md"]
        for phase in c.PHASES:
            for key in record[phase]:
                broken = deepcopy(record)
                del broken[phase][key]
                refuses(c.provenance, task, broken, protection, review, links)
                for field, value in (("revision", "0"*40), ("exit", False), ("command", ["untrusted"]),
                                     ("sha256", "0"*64), ("log", "../test.log")):
                    broken = deepcopy(record)
                    broken[phase][key][field] = value
                    refuses(c.provenance, task, broken, protection, review, links)
        for old, new in ((b"ACCEPT", b"REJECT"), (b"claude", b"codex "), (b"built_sha=", b"wrong_sha=")):
            refuses(c.provenance, task, record, protection, review.replace(old, new), links)
        refuses(c.provenance, task, record, dict(protection, matched=1), review, links)
        refuses(c.provenance, task, record, dict(protection, continuation_head="0"*40), review, links)
        link = links["before-test.log"]
        for length in (link["bytes"] - 1, True, float(link["bytes"])):
            refuses(c.checked_log, logs[task]["before-test.log"], dict(link, bytes=length))
        changed = deepcopy(links)
        changed["before-test.log"]["sha256"] = "0"*64
        refuses(c.provenance, task, record, protection, review, changed)

    # Bypass the byte pins in memory to exercise semantic checks independently.
    raw = logs[c.PAIR]["before-test.log"]
    for old, new in ((b"accepted 2", b"accepted 3"), (b"attempts 3", b"attempts 2"),
                     (b"input 3328", b"input 3329"), (b" order 1", b" order 2"),
                     (b"tx ", b"rx "), (b"setup_ms 511.75", b"setup_ms NaN"), (b" receipts 2", b"")):
        modified = raw.replace(old, new, 1)
        require(modified != raw)
        refuses(c.pair, {**logs[c.PAIR], "before-test.log": modified}, "before")
    for group, old, new in (("test", b'"withdrawn": true', b'"withdrawn": false'),
                            ("test", b'"imports": 1', b'"imports": true'),
                            ("test", b'"imports": 1', b'"imports": 1.0'),
                            ("test", b'"imports": 1, ', b''),
                            ("test", b'{', b'{"author_approved":true,'),
                            ("test", b'{', b'{"command":"untrusted",'),
                            ("test", b'"NOT_RUN"', b'"APPROVED"'),
                            ("security", b'"imports": 0', b'"imports": 1'),
                            ("security", b'"signed_negatives": 24', b'"signed_negatives": 23')):
        raw = logs[c.PACK][f"after-{group}.log"]
        modified = raw.replace(old, new, 1)
        require(raw != modified)
        refuses(c.pack, modified, "after", group)
    for bad in (True, -1, 1.0, float("nan"), "1", c.CAP + 1):
        refuses(project, samples, (), bad)
        refuses(project, samples, (Probe(bad),), 0)
        refuses(c.meter, Sample(bad, 0, 0))
    for row in (Sample(0, 1, 0), Sample(49, 0, 0), Sample(1, 49153, 0), Sample(1, 0, 32769),
                Sample(1, 0, False), Sample(1, 0.0, 0), Sample(1, 0, 0, c.CONTENT),
                Sample(1, 128, 0, ("a"*64,)), Sample(1, 128, 0, c.CONTENT[1:])):
        refuses(c.meter, row)
    for bad in (Probe(0, alternate_owner=True), Probe(1, True, True, True), Probe(0, hold="self-approved"),
                Probe(1, new_session=1),
                Probe(12), {"index": 0, "accepted": True}, (1,)):
        refs = (Probe(0), bad)
        refuses(project, samples, refs, 0)
        refuses(project, samples, refs[::-1], 0)
    refuses(project, samples, (Probe(0),) * 49, 0)
    refuses(project, samples * 2, (), 0)


def retry_counts(group):
    view = c.recent_recovery()
    observed = c.recovery_samples((view,))
    require(observed == (Sample(2, 256, 0, c.CONTENT[:1]),))
    require(project(observed, (Probe(0),), 4) == Scenario(4, 4, 0, 0, 1, 1, 0))
    require(project(observed, (Probe(0), Probe(0, new_session=True)), 4) == Scenario(4, 4, 0, 0, 1, 1, 1))
    if group == "contract":
        # Synthetic copy on a single frame. The measured direct connections stay immutable.
        copied = deepcopy(view)
        row = copied["connections"][1]
        row["forward"] = True
        frame = row["frames"][-1]
        row["copied"] = frame[2] = frame[1]
        budget = 4 + ceil(Fraction(frame[1], 128))
        result = c.recovery_samples((copied,))
        require(project(result, (Probe(0),), 4) == Scenario(budget, budget, 0, budget-4, 1, 1, 0))
        row["copied"] = None
        missing = c.recovery_samples((copied,))
        require(project(missing, (Probe(0),), 4) == Scenario(4, None, None, None, 1, 1, 0))
    if group == "security":
        first, second = view["connections"]
        refuses(c.recovery_samples, (view, view))
        refuses(c.recovery_samples, (dict(view, schema="hx-w33-recovery-v1"),))
        refuses(c.recovery_samples, (dict(view, connections=[second]),))
        for field, value in (("attempt", 1), ("connection", 1), ("generation", first["generation"]),
                             ("owner_hash", first["owner_hash"]), ("job_hash", "0"*64), ("input_bytes", 127),
                             ("input_sha256", "1"*64), ("operation", "file_pack"), ("receipt", None),
                             ("reason", "disconnect"), ("copied", 1), ("copied", False), ("forward", 0),
                             ("work_bytes", True), ("tx", second["tx"] + 1), ("role", "owner")):
            changed = deepcopy(view)
            changed["connections"][1][field] = value
            refuses(c.recovery_samples, (changed,))
        for n, value in enumerate(("other", 0, 1)):
            changed = deepcopy(view)
            changed["connections"][1]["frames"][0][n] = value
            refuses(c.recovery_samples, (changed,))
        changed = deepcopy(view)
        changed["connections"][0]["receipt"] = second["receipt"]
        refuses(c.recovery_samples, (changed,))
        for job, receipt, content in ((True, False, False), (False, True, False), (False, False, True)):
            changed = deepcopy(view)
            for row in changed["connections"]:
                if not job:
                    row["job_hash"] = "2"*64
                if not content:
                    row.update(input_sha256=c.CONTENT[1], input_bytes=len(c.B), work_bytes=3200)
            if not receipt:
                changed["connections"][1]["receipt"] = "3"*64
            refuses(c.recovery_samples, (view, changed))
    require(c.recent_recovery() == view)


try:
    retry_counts(sys.argv[1])
    records, measured = c.observations()
    {"test": test, "contract": contract, "security": security}[sys.argv[1]](records, measured)
except Exception:
    raise SystemExit("FAIL offline scenario") from None
print("PASS", sys.argv[1], "offline synthetic only | v2 attempts 2 distinct 1 input 256 copied 0 | historical copies unknown | credit 0 | attribution 0 | activation NOT_RUN")
