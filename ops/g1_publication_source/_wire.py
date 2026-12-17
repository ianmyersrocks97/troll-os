"""Private, fixed-scope Notes pipe and scratch integrity checks. Standard library only."""
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
import re
import stat
import sys

ROOT = Path("D:/hive-work/genesis-1217")
HERE = ROOT / "ops/g1_publication_source"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
RELEASE = Path("D:/hive-work/hx-resume-20261213/integration")
BASE = ROOT.parent / "genesis-checks-1217/typed-genie"
RECIPES = ("harbor-compare", "orchard-checklist-c1-c3")
FILES = ("evidence.json", "report.html", "report.md", "report.pdf")
PINS = {
    PYTHON: "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082",
    ROOT / "ops/typed_genie/genie.py": "98f1dff88882e8038829f0c198b3048cb1f92c41185028408db92e5037545463",
    ROOT / "ops/typed_genie/host.py": "fd51c597a5953e6775b1603d8559115025d00991c77a1df433b0faaaedbb8bb7",
    ROOT / "ops/typed_genie/proof.py": "c8ec899bb0afeff2779c5f07c4776fc88a17e45b1fcbc3e20e4bde8fddb08eec",
    ROOT / "ops/typed_genie/worker.py": "1034fb21ed787a3395a48e328a33966dc88fa4b8725d102423f66995bfe1d086",
    ROOT / "ops/g1_journey.py": "fe9b56afd04b16e4ac2876e2457ba700660a9d1865be93a3ba721778aed4ab00",
    ROOT / "ops/g1_journey_trial.py": "0e33f2be7f429038ef6845afeab05be79615a2f5edfa8e812bf6a632c816578d",
}


def need(ok, message="Notes verification failed"):
    if not ok:
        raise ValueError(message)


def wire(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def digest(value):
    return sha256(wire(value)).hexdigest()


def is_hash(value):
    return type(value) is str and re.fullmatch("[a-f0-9]{64}", value) is not None


def job(value):
    need(type(value) is str and re.fullmatch("wo-[a-f0-9]{16}", value))
    return value


def location(identity):
    need(is_hash(identity))
    profile = "trial-" + digest(["g1-publication-source-v1", identity])[:8]
    need(profile != "trial-bd9e1217")
    return BASE / profile


def stopped(home):
    folders = [HERE, HERE.parent / "model_publication", HERE.parent / "g1_publication_trial",
               ROOT / "runtime", BASE.parent, BASE, home, home / "state"]
    for root in (ROOT, RELEASE):
        folders.extend(root / rel for rel in (".", "ledger/overseer", "ledger/overseer/packets/W28-REC/a1",
                                              "ledger/overseer/packets/W28-NOTES/a1"))
    return any(os.path.lexists(path / "STOP") for path in folders)


def read(path, limit=131072):
    info = path.lstat()
    need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit
         and not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT and path.resolve(strict=True) == path)
    with path.open("rb") as stream:
        need(os.path.samestat(info, os.fstat(stream.fileno())))
        raw = stream.read(limit + 1)
    need(len(raw) == info.st_size and os.path.samestat(info, path.lstat()))
    return raw


def guard(home):
    need(Path(sys.executable) == PYTHON and sys.version_info[:3] == (3, 11, 9)
         and sys.flags.isolated and not sys.flags.optimize and sys.dont_write_bytecode
         and Path(__file__).resolve(strict=True) == HERE / "_wire.py", "pinned Python -IB required")
    need(not stopped(home), "STOP")
    for path, pin in PINS.items():
        need(sha256(read(path, 4 << 20)).hexdigest() == pin, "Notes source changed")
    # The publication driver checks its reviewed source list before import.
    # Pin this particular lifetime too, including both sides of the pipe.
    return digest([sha256(read(HERE / name)).hexdigest() for name in ("__init__.py", "_wire.py", "_child.py")])


def directory(path):
    for p in (*reversed(path.parents), path):
        info = p.lstat()
        need(stat.S_ISDIR(info.st_mode) and not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    need(path.resolve(strict=True) == path)
    return info.st_dev, info.st_ino


def marker(identity, recipe):
    return wire(dict(schema="g1-publication-source-v1", owner=digest(identity), recipe=recipe,
                     directory=directory(location(identity))))


def validate(row, home, recipe):
    need(recipe in RECIPES and type(row) is dict and 0 < len(wire(row)) <= 16384)
    jid = job(row["job"])
    selected = recipe == RECIPES[1]
    need(row["verified"] is True and row["state"] == "ACCEPTED" and row["attempts"] == 1
         and type(row["attempts"]) is int and row["pair"] == ("orchard" if selected else "harbor")
         and row["recipe"] == ("checklist" if selected else "compare")
         and row["selected"] == (["C1", "C3"] if selected else [])
         and is_hash(row["request_id"]) and is_hash(row["request_sha256"]))
    need((job(row["parent"]) != jid) if selected else row["parent"] is None)
    base = home / jid / "saved"
    need(row["report"] == str(base / "report.md") and row["pdf"] == str(base / "report.pdf"))
    proof = row["proof"]
    need(proof["job"] == jid and is_hash(proof["workflow"]) and is_hash(proof["artifact"])
         and is_hash(proof["receipt_sha256"]) and set(proof["members"]) == set(FILES)
         and all(is_hash(v) for v in proof["members"].values())
         and proof["dbos_steps"] == ["rank", "rank", "seal", "deliver"])
    for key, value in (("acceptances", 1), ("model_calls", 0), ("recoveries", 0)):
        need(type(proof[key]) is int and proof[key] == value)
    return [jid] if not selected else [row["parent"], jid]


def snapshot(identity, recipe, row):
    """Cover each sealed original and the directory inventory before deletion."""
    home = location(identity)
    ids = validate(row, home, recipe)
    need(read(home / "publication.owner") == marker(identity, recipe))
    names, originals, receipts = [], [], []
    stack = [home]
    while stack:
        folder = stack.pop()
        entries = list(folder.iterdir())
        need(len(names) + len(entries) <= 4096 and len({p.name.casefold() for p in entries}) == len(entries))
        for path in entries:
            rel = path.relative_to(home).as_posix()
            info = path.lstat()
            need(not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT and len(rel) <= 512)
            is_dir = stat.S_ISDIR(info.st_mode)
            need(is_dir or stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
            names.append((rel, is_dir))
            if is_dir:
                stack.append(path)
            elif path.name == "receipt.json":
                receipts.append(rel)
    need(sorted(receipts) == sorted(f"{jid}/saved/receipt.json" for jid in ids))
    for jid in ids:
        saved = home / jid / "saved"
        need(set(p.name for p in saved.iterdir()) == {*FILES, "receipt.json"})
        for name in (*FILES, "receipt.json"):
            path = saved / name
            info = path.lstat()
            actual = sha256(read(path)).hexdigest()
            if jid == row["job"]:
                proof = row["proof"]
                need(actual == (proof["receipt_sha256"] if name == "receipt.json" else proof["members"][name]))
            originals.append((jid, name, actual, info.st_dev, info.st_ino, info.st_mtime_ns))
    return dict(tree=digest(sorted(names)), seals=digest(originals), count=len(originals))


def frame(key, label, obj, limit):
    body = wire(obj)
    need(0 < len(body) <= limit)
    return len(body).to_bytes(4, "big") + hmac.digest(key, label + body, "sha256") + body


def receive(stream, length):
    parts = bytearray()
    while len(parts) < length:
        block = stream.read(length - len(parts))
        need(block, "Notes child disconnected")
        parts.extend(block)
    return bytes(parts)


def unpack(stream, key, label, limit):
    size = int.from_bytes(receive(stream, 4), "big")
    need(0 < size <= limit)
    tag, body = receive(stream, 32), receive(stream, size)
    need(hmac.compare_digest(tag, hmac.digest(key, label + body, "sha256")), "Notes pipe integrity")
    obj = json.loads(body.decode("ascii"))
    need(type(obj) is dict and body == wire(obj))
    return obj
