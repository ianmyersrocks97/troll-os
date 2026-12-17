"""Detached read-only verification of one fixed USTAR. No writes or package imports."""
import hashlib
import io
import json
from pathlib import Path
import re
import sys
import tarfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inputs as inp
from inputs import canonical, need, sha

LOCK_SHA = "9b0c86627bf5da2557a5b0dc682840649b215bb2156c9f087077f5742fae3b44"
PREFIX = "image/" + inp.RUNTIME
INVENTORY = PREFIX + "inventory.json"
PROBE = PREFIX + "probe.py"
REPORT = "proof/dependencies.json"


def lock():
    doc = json.loads(inp.read(inp.HERE / "media.lock.json", 8192))
    need(sha(canonical(doc)) == LOCK_SHA, "untrusted media lock")
    return doc


def scan(stream, expected):
    """Require the complete reviewed byte digest before any tar or zip parsing."""
    need(stream.seek(0, 2) == expected["media_bytes"] <= 48 << 20, "medium size")
    stream.seek(0)
    need(hashlib.file_digest(stream, "sha256").hexdigest() == expected["media_sha256"], "medium SHA-256")
    stream.seek(0)
    previous, offset, seen, roster, blobs = "", 0, set(), {}, {}
    with tarfile.open(fileobj=stream, mode="r:", encoding="ascii", errors="strict") as tar:
        for index, item in enumerate(tar):
            if index % 128 == 0:
                inp.guard()
            name = item.name
            need(index < expected["entries"] and item.type == tarfile.REGTYPE and not item.linkname
                 and not item.pax_headers and not item.uname and not item.gname and not item.sparse
                 and item.mode == 0o444 and item.uid == item.gid == item.mtime == 0
                 and item.offset == offset and item.offset_data == offset + 512 and 0 <= item.size <= 8 << 20,
                 "member header")
            need(previous < name and name.casefold() not in seen
                 and all(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_+.~-]*", part)
                         and not part.endswith(".") for part in name.split("/")), "member name")
            previous = name
            seen.add(name.casefold())
            with tar.extractfile(item) as body:
                data = body.read((8 << 20) + 1)
            need(len(data) == item.size, "member length")
            offset = item.offset_data + item.size + (-item.size % 512)
            roster[name] = dict(sha256=sha(data), size=len(data))
            if name.startswith(("proof/", "wheels/")) or name in (INVENTORY, PROBE):
                blobs[name] = data
    stream.seek(offset)
    need(1024 <= expected["media_bytes"] - offset < 1024 + 10240
         and stream.read(11264) == bytes(expected["media_bytes"] - offset), "USTAR end")
    need(len(roster) == expected["entries"] and sha(canonical(roster)) == expected["roster_sha256"], "roster")
    return roster, blobs


def dependencies(blobs, profiles):
    versions, hashes = {}, {}
    for name in ("dbos-cp313.lock", "supplement.lock.json"):
        need(sha(blobs["proof/" + name]) == inp.SOURCE_PINS[name], "dependency lock")
    for row in blobs["proof/dbos-cp313.lock"].decode("ascii").splitlines():
        if row.startswith("#"):
            continue
        entry = re.fullmatch(r"([a-z0-9-]+)==([0-9a-z.]+) --hash=sha256:([0-9a-f]{64})", row)
        need(entry is not None, "lock record")
        name, version, digest = entry.groups()
        need(name not in versions, "duplicate dependency")
        versions[name] = version
        hashes[name] = digest
    need(len(versions) == 11 and versions["pyyaml"] == "6.0.4" and set(profiles) == {"hive", "dbos"}
         and profiles["hive"] == {"versions": {"PyYAML": "6.0.3"}, "imports": ["yaml"]}
         and profiles["dbos"]["versions"] == versions, "phase versions")
    sites, seen = {}, set()
    for key, data in blobs.items():
        if not key.startswith("wheels/"):
            continue
        _, profile, filename = key.split("/")
        name, version, _ = filename.split("-", 2)
        name = name.replace("_", "-")
        if profile == "hive":
            need(filename == inp.WHEEL, "HIVE wheel")
            inp.verify_bytes(data)
        else:
            need(profile == "dbos" and name in hashes and versions[name] == version
                 and sha(data) == hashes[name], "DBOS wheel")
        need((profile, name) not in seen, "repeated wheel")
        seen.add((profile, name))
        with zipfile.ZipFile(io.BytesIO(data)) as whl:
            for member in whl.infolist():
                if member.is_dir():
                    continue
                target = profile + "/site/" + member.filename
                need(target not in sites and 0 <= member.file_size <= 8 << 20, "wheel member")
                sites[target] = sha(whl.read(member))
    need(seen == {("hive", "pyyaml")} | {("dbos", key) for key in hashes}, "missing wheel")
    return sites


def validate(roster, blobs, expected):
    need(sha(blobs[INVENTORY]) == expected["inventory_sha256"]
         and sha(blobs[PROBE]) == expected["probe_sha256"]
         and blobs[PROBE].count(expected["inventory_sha256"].encode("ascii")) == 1
         and sha(blobs[REPORT]) == expected["dependency_report_sha256"], "anchored documents")
    inventory, report = json.loads(blobs[INVENTORY]), json.loads(blobs[REPORT])
    need(inventory["schema"] == "runtime13-v1" and report["profiles"] == inventory["profiles"]
         and report["hive"]["linux_executes_dbos"] is False, "profile mismatch")
    sites = dependencies(blobs, inventory["profiles"])
    need(sites == inventory["files"] and sum(k.startswith("hive/") for k in sites) == expected["hive_site"]
         and sum(k.startswith("dbos/") for k in sites) == expected["dbos_site"], "wheel projection")
    payload = {inp.APP + name: digest for name, digest in inventory["app"].items()}
    payload.update(inventory["desktop"])
    need(len(payload) == expected["payload_count"] and payload[inp.APP + inp.PAYLOAD_PATH] == inp.PAYLOAD
         and sha(canonical(payload).rstrip(b"\n")) == expected["payload_sha256"], "product projection")
    all_files = {name: sha(data) for name, data in blobs.items()}
    all_files.update({"image/" + name: digest for name, digest in payload.items()})
    all_files.update({PREFIX + name: digest for name, digest in sites.items()})
    need({name: row["sha256"] for name, row in roster.items()} == all_files, "exact contents")
    return dict(detached="PASS", **expected)


def check(tag):
    inp.guard()
    need(tag in ("a", "b"), "expected a or b")
    path = inp.WORK / ("runtime-" + tag + ".tar")
    need(path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1, "linked media")
    expected = lock()
    with path.open("rb") as stream:
        roster, blobs = scan(stream, expected)
    result = validate(roster, blobs, expected)
    inp.guard()
    return result


if __name__ == "__main__":
    need(len(sys.argv) == 2, "supply a or b")
    print(json.dumps(check(sys.argv[1]), sort_keys=True, indent=2))
