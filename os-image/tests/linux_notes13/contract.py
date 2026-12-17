"""Closed fixture protocol shared by otherwise disjoint Python environments."""
import hashlib
import json
from pathlib import Path
import os
import re
import time

APP = "hexgenie-notes13"
FLOW = "notes13_research_v1"
OPS = ("rank1", "rank2", "seal", "deliver")
RECIPES = ("compare", "checklist")
PHASES = ("interrupt", "recover", "reopen")
SCOPE = "offline-project-documents-v1"
PRODUCT = Path("/usr/lib/hexgenie")
RUNTIME = Path("/usr/lib/hexgenie-runtime13")
BRIDGE = Path("/usr/lib/hexgenie-linux-notes13")
INVENTORY = "1dc39da5b419f9ed8f3fa125bab15623f424176152358ddb6574efbcb5c978f4"
PAYLOAD = "409aaf96383232fa67215e4328c38790ad0585ee3278850230254ff1f2f06d10"
NOTES = {
    "os-image/hive/notes/v1.md": "1a9c776c234de641848afe522db22c34995a226832ae9549a09ef03ec45ea798",
    "os-image/hive/notes/v2.md": "87330d58385b1e006ab5c15fa613961006ec5aca8a2672cc3cdf3e1d8b05edc0",
}
LIMIT = 4096


def need(test, label):
    if not test:
        raise ValueError(label)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(packet):
    need(type(packet) is dict, "packet")
    raw = json.dumps(packet, allow_nan=False, separators=(",", ":"), sort_keys=True).encode("ascii") + b"\n"
    need(len(raw) <= LIMIT, "packet-size")
    return raw


def read(stream):
    raw = stream.readline(LIMIT + 1)
    need(0 < len(raw) <= LIMIT and raw.endswith(b"\n"), "framing")
    try:
        packet = json.loads(raw.decode("ascii"))
        need(raw == encode(packet), "noncanonical")
    except (ValueError, RecursionError, TypeError, OverflowError):
        raise ValueError("encoding") from None
    return packet


def send(stream, packet):
    raw = encode(packet)
    need(stream.write(raw) == len(raw), "short-write")
    stream.flush()


def digest(s):
    need(type(s) is str and re.fullmatch("[0-9a-f]{64}", s), "digest")
    return s


def version(release):
    return sha(encode(dict(code=digest(release), payload=PAYLOAD, inventory=INVENTORY, workflow=FLOW)))


def recipe(s):
    need(type(s) is str and s in RECIPES, "recipe")
    return s


def start(header):
    need(type(header) is dict and set(header) == {"job", "intent", "version"}
         and type(header["job"]) is str and re.fullmatch("wo-[0-9a-f]{16}", header["job"]), "submission")
    digest(header["intent"])
    digest(header["version"])
    return header


def action(packet, expected, proposal):
    need(expected in OPS, "step")
    wanted = {"step": expected}
    if expected == "deliver":
        wanted["proposal"] = digest(proposal)
    need(packet == wanted, "step-order")
    return expected


def cpu(raw):
    fields = raw.split("\n", 1)[0].split()
    need(9 <= len(fields) <= 11 and fields[0] == "cpu"
         and all(re.fullmatch("[0-9]{1,20}", s) for s in fields[1:]), "cpu-stat")
    ticks = list(map(int, fields[1:9]))
    # Exclude the already-accounted guest fields. Linux psutil treats iowait as idle.
    return sum(ticks), ticks[3] + ticks[4]


def memory(raw):
    lines = [s for s in raw.splitlines() if s.startswith("MemAvailable:")]
    need(len(lines) == 1 and re.fullmatch(r"MemAvailable:\s+[0-9]{1,15} kB", lines[0]), "meminfo")
    return int(lines[0].split()[1]) * 1024


def budget(ram, disk, busy, total):
    need(all(type(n) is int for n in (ram, disk, busy, total)) and ram >= 2 << 30 and disk >= 1 << 30
         and 0 <= busy <= total and total > 0 and 100 * busy < 85 * total, "headroom")
    return dict(ram_bytes=ram, disk_bytes=disk, cpu_busy=busy, cpu_total=total)


def stop(home):
    need(not any(os.path.lexists(p) for p in (
        Path("/STOP"), Path("/tmp/STOP"), PRODUCT / "STOP", PRODUCT / "ledger/overseer/STOP",
        BRIDGE / "STOP", RUNTIME / "STOP", home.parent / "STOP", home / "STOP", home / "state/STOP")),
        "STOP")


def headroom(home):
    stop(home)
    with open("/proc/stat", "rt", encoding="ascii") as f:
        before, idle = cpu(f.readline(1024))
    time.sleep(.2)
    with open("/proc/stat", "rt", encoding="ascii") as f:
        after, rest = cpu(f.readline(1024))
    with open("/proc/meminfo", "rt", encoding="ascii") as f:
        ram = memory(f.read(16384))
    disk = os.statvfs(home)
    stop(home)
    return budget(ram, disk.f_bavail * disk.f_frsize, after - before - (rest - idle), after - before)
