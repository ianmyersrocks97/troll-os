"""Reconcile only the pinned W20 inputs. A successful check still denies release."""
import hashlib
import json
import os
from pathlib import Path
import stat
import sys


ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
OLD = Path("D:/Plans/hexGenieOS")
PACKETS = ROOT / "ledger/overseer/packets"
CLOSEOUT = "evidence/s0-09-cycle2-parent-closeout-20261213/"
MANIFEST = "evidence/s0-09-continuation/source-hashes.json"
W20 = ("W20/a1/s9-source-history.json", 13410,
       "aa3d42592d42478001ef4344b1a612ab0e761314fb29dc3bc4fc14d39c1c5cce")
S09 = ("S0-09/a1/s9-gates.json", 4051,
       "6fdd7a049c639476700d23aab83dea41223d37748baff96178e2cd8e71c275fe")
ATTR = ".gitattributes"
GATE = "scripts/image_gates.sh"
REVIEWS = {
    "REC-06-TEMP": ("a3", 16735, 2689, (ATTR, GATE, "tests/test_image_gate_temp.py")),
    "W14-FIXTURE": ("a1", 19783, 1938,
                    ("scripts/comparison_fixture.py", "tests/test_comparison_fixture.py")),
}
# Independent LF digests of the five reviewed development files.
DEV_LF = {ATTR: "1d5d71dcc6ccd28ab46a335349ecc74742ca4b81f4fcad212f8d134f70f1f13e",
          GATE: "ab382e4e7ee71ab49b346288aa9a98fb5072e92cc3893c4ffe078c1956f15953",
          "tests/test_image_gate_temp.py":
              "5e0a999f499c0eff167bc0a76e91a44d524ea0fca5a6ae2ecbcd77b43cc05dc4",
          "scripts/comparison_fixture.py":
              "2c45773a531ecee1f61fcfd6a9c345fb10ea7c7714976b0cccb4ba236088cfd0",
          "tests/test_comparison_fixture.py":
              "a487ec8a902377fc807823690fcd1230b974f2c81065097a79d831bd89534ef2"}
INVENTORIES = {"os": "sbom-os-v1.json", "litellm": "sbom-litellm.json",
               "llama_swap": "sbom-llama-swap.json"}


# Independent expectations for the parsed input boundary, before output encoding.
SOURCE_ID = "e9a199bac8871d1de8fda1bf9313d8918a32266e22d8b9badab488bc6f8a7d7b"
MANIFEST_PIN = "8c52fe934611732f4ac53080b4b362d5f5156930f650bfa0da7f9c615c334baf"
BINDING = CLOSEOUT + "sbom-source-binding.json"
REPORTS = "evidence/s0-09-continuation/gates-v1/"
LICENSE = {key: REPORTS + "license-gate-" + key.replace("_", "-") + "-v1.json"
           for key in INVENTORIES}
SCAN = REPORTS + "secret-scan-image-v1.json"
# Only BINDING and the three inventory paths may be opened from this table.
SAVED = {
    BINDING: (2318, "2592bc81b54add2421a59126f0a84b89482ca1ff7431561b2d92736f6dc1ab3b"),
    CLOSEOUT + "sbom-copy-integrity.json":
        (1032, "36dc3ea4ebe7c73d3053b659c9a9ddf27705631eff2fd7be6f8f8bf189c3ec26"),
    CLOSEOUT + "sbom-os-v1.json":
        (87957012, "e18e158509fc5d447dcc50e9cbefc090b6934ddcf9efe4f1d6038ddddde29381"),
    CLOSEOUT + "sbom-litellm.json":
        (8671896, "4ed94b24a36a3f97c74d54ac24335ed3c3357a25a486728badd185b35f6a5420"),
    CLOSEOUT + "sbom-llama-swap.json":
        (10333417, "075a086ca7e268114514c71e4c66adcb3b070f88954b49d2a368e8d709e35e48"),
    LICENSE["os"]: (192455, "302b5e9a9d0b7fd8a973c0d4bc052ee06be483ca5458a1a769ee3d88e94ca97a"),
    LICENSE["litellm"]: (2622, "c82cad767d791c2a5163ee5afbc2cc1dad8807149888b60913f68bcd4a8ec439"),
    LICENSE["llama_swap"]: (10243, "fcaf460c02c7cfeac7e236402b5a42a5fcd545608c98fc60dbf29882b12eb5c0"),
    SCAN: (8726, "fdc79db0c79a3ba419d0afd70eda9e38e75d822db28ace750f563f229da87a02"),
}
# S0-09 manifest hex, image ID hex, and complete repo reference are separate.
IMAGES = {
    "os": ("866c66e5279e31d034993838c6bb56e182f6d070bd4b0fca665203aad270ec7c",
           "e1c3c87b3063ccebe64eab515fd9a9dd6b5d65b5b71175bacace71244ba81928",
           "localhost/hexgenieos-image@sha256:"
           "f0c5d5f4dce9e7bf5917f9843872767add08b8b4dd804feda87623febdf8b669"),
    "litellm": ("4b66cbe1d985c24698dce63ddb1bd713b474918b6803a4e4ecf25a9ae91c1c99",
                "76c3e45c6bb23e570e8f5125f1d062fd417e7495bdb9f413e66fe811d2ab6330",
                "ghcr.io/berriai/litellm@sha256:"
                "64fa7b0363586fbf7bb4498d602cc41fe1b9419d2dda0851a3ff269ff11a3dbb"),
    "llama_swap": ("f96cf50f0d8be12f778d5ede85fa567a12a78f2f3c22af03116db07a566ffba6",
                   "3e714641717fbc61cad7173f7a5b29262a24c7d6810b2c733ab7b94fb8bbdb4b",
                   "ghcr.io/mostlygeek/llama-swap@sha256:"
                   "ff5b52ceeb70c18b0c5a1150f1eb1cc400ae438fde216225124c0b2233f2f565"),
}
# Includes the historical package names, unresolved entries and scan aggregates.
GATE_IDS = {
    "os": "ff653f67d4d80d4be8220792accf7952b7815a7ce0f8d0d713ef03e37415a354",
    "litellm": "9ce3bd836dfb69b02d39f5bbcdaa33802e525a0351aa07be88d89f3503f3b31b",
    "llama_swap": "c697afeaec09769b252542afa0ad728aa094c01fbbceaa11d06b44cc2d3b61b9",
    "secret_scan": "6a5820a10ae0c81f6953d222aa7646a7be5ca43c0a5862d0122c20af963ab783",
}


def require(ok, reason="W20 evidence mismatch"):
    if not ok:
        raise ValueError(reason)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate keys")
    return obj


def parse(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, "json constant"))


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def identity(files):
    return digest(encode(files))


def checked_meta(info, directory=False):
    require(not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT, "reparse point")
    require(info.st_ino != 0, "file id")
    if directory:
        require(stat.S_ISDIR(info.st_mode), "directory type")
    else:
        require(stat.S_ISREG(info.st_mode), "file type")
        require(info.st_nlink == 1, "hard link")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def inspect_path(path):
    require(path.anchor == "D:\\", "drive")
    for parent in reversed(path.parents):
        checked_meta(parent.lstat(), directory=True)
        require(str(parent.resolve(strict=True)) == str(parent), "parent alias")
    snapshot = checked_meta(path.lstat())
    require(str(path.resolve(strict=True)) == str(path), "path alias")
    return snapshot


def named_path(base, name, allowed):
    # Check the spelling before pathlib can collapse aliases. All names are fixed
    # literals or come from a byte-authenticated manifest, never from the caller.
    require(type(name) is str and name in allowed and name.isascii(), "name set")
    require(not any(c in name for c in "\\:~\0"), "name characters")
    require(all(part and not part.endswith((".", " ")) for part in name.split("/")), "name parts")
    return base / name


def read(path, size, pin, *, keep=False):
    require(type(size) is int and 0 < size <= (20000 if keep else 87957012), "read size")
    before = inspect_path(path)
    require(before[2] == size, "size mismatch")
    hasher = hashlib.sha256()
    remaining = size
    data = bytearray()
    with path.open("rb", buffering=0) as stream:
        require(checked_meta(os.fstat(stream.fileno())) == before, "opened file changed")
        while remaining:
            chunk = stream.read(min(remaining, 1 << 20))
            if not chunk:
                break
            hasher.update(chunk)
            remaining -= len(chunk)
            if keep:
                data.extend(chunk)
        require(not remaining, "short read")
        require(checked_meta(os.fstat(stream.fileno())) == before, "read file changed")
    require(inspect_path(path) == before, "path changed")
    require(hasher.hexdigest() == pin, "content hash")
    return bytes(data) if keep else hasher.hexdigest()


def packet(spec):
    require(spec in (W20, S09), "packet spec")
    name, size, pin = spec
    return parse(read(PACKETS / name, size, pin, keep=True))


def historical(record):
    require(set(record) == {"directory", "manifest", "manifest_sha256", "files", "bytes",
                            "canonical_sha256"}, "historical fields")
    require(record["directory"] == (OLD / "os-image").as_posix(), "historical directory")
    require(record["manifest"] == (OLD / MANIFEST).as_posix(), "historical manifest path")
    source = parse(read(OLD / MANIFEST, 6051, record["manifest_sha256"], keep=True))
    entries = record["files"]
    require(type(source) is dict and len(source) == len({p.casefold() for p in source}) == 59,
            "manifest names")
    require(type(entries) is dict and set(source) == set(entries), "historical names")
    require(identity(source) == record["canonical_sha256"] == SOURCE_ID, "historical map")
    require(record["manifest_sha256"] == MANIFEST_PIN, "historical manifest")
    require(type(record["bytes"]) is int and all(
        set(v) == {"bytes", "sha256"} and type(v["bytes"]) is int for v in entries.values()),
        "historical sizes")
    require(sum(v["bytes"] for v in entries.values()) == record["bytes"] == 152544,
            "historical total")
    actual = {}
    for name, pin in source.items():
        require(entries[name]["sha256"] == pin, "historical entry")
        path = named_path(OLD / "os-image", name, entries)
        actual[name] = read(path, entries[name]["bytes"], pin)
    require(actual == source, "historical content")
    return actual


def verify_blob(raw, entry, mode):
    lf = raw.replace(b"\r\n", b"\n")
    require(b"\r" not in lf, "line endings")
    blob = hashlib.sha1(f"blob {len(lf)}\0".encode("ascii") + lf).hexdigest()
    observed = {"mode": mode, "git_blob": blob,
                "checkout": {"bytes": len(raw), "sha256": digest(raw)},
                "lf": {"bytes": len(lf), "sha256": digest(lf)}}
    require(encode(observed) == encode(entry), "blob identity")


def hexed(value, size):
    return type(value) is str and len(value) == size and not set(value) - set("0123456789abcdef")


def review_record(rec):
    require(type(rec) is dict and set(rec) == {"built", "merge", "entries", "integration_sha256",
                                               "review_sha256"}, "record fields")
    require(hexed(rec["built"], 40) and hexed(rec["merge"], 40) and rec["built"] != rec["merge"],
            "record revisions")
    require(hexed(rec["integration_sha256"], 64) and hexed(rec["review_sha256"], 64), "record pins")


def review_header(review, built):
    require(type(review) is bytes and hexed(built, 40), "review build")
    require(review.splitlines()[:2] == [b"ACCEPT", b"family=claude model=claude-sonnet-5-5 "
                                        b"built_sha=" + built.encode("ascii")], "review header")


def merge_record(merged, lane, rec):
    require(type(merged) is dict, "integration record")
    require((merged.get("id"), merged.get("built_commit"), merged.get("commit")) ==
            (lane, rec["built"], rec["merge"]), "integration identity")
    for stage, revision in (("before", rec["built"]), ("after", rec["merge"])):
        checks = merged.get(stage)
        require(type(checks) is dict and {"test", "contract", "security"} <= checks.keys(),
                "check roster")
        for item in checks.values():
            require(type(item) is dict and type(item.get("exit")) is int and item["exit"] == 0,
                    "check exit")
            require(item.get("revision") == revision, "check revision")


def entry_set(rec, names):
    require(type(rec["entries"]) is dict and set(rec["entries"]) == set(names), "entry set")
    for name in names:
        entry = rec["entries"][name]
        require(type(entry) is dict and type(entry.get("checkout")) is dict and
                type(entry.get("lf")) is dict and entry["lf"].get("sha256") == DEV_LF[name],
                "entry identity")


def reviewed(records):
    require(type(records) is dict and set(records) == set(REVIEWS), "lane set")
    for lane, (attempt, json_size, review_size, names) in REVIEWS.items():
        directory = PACKETS / lane / attempt
        rec = records[lane]
        review_record(rec)
        merged = parse(read(directory / "integration.json", json_size,
                            rec["integration_sha256"], keep=True))
        review = read(directory / "review.md", review_size, rec["review_sha256"], keep=True)
        review_header(review, rec["built"])
        merge_record(merged, lane, rec)
        entry_set(rec, names)
        for name in names:
            entry = rec["entries"][name]
            checkout = entry["checkout"]
            data = read(ROOT / "os-image" / name, checkout.get("bytes"), checkout.get("sha256"),
                        keep=True)
            verify_blob(data, entry, "100755" if name == GATE else "100644")
    return {name: e["lf"]["sha256"] for r in records.values() for name, e in r["entries"].items()}


def comparison(source, dev, claim):
    require(len(dev) == 5 and source.keys() & dev.keys() == {GATE, ATTR}, "comparison overlap")
    require(all(source[p] != dev[p] for p in (GATE, ATTR)), "comparison change")
    variant = {**source, GATE: dev[GATE]}
    expected = {"path": GATE, "preserve_historical_attributes": True,
                "canonical_sha256": identity(variant), "applied": False}
    require(identity(source) == SOURCE_ID, "comparison source")
    require(expected["canonical_sha256"] ==
            "6cfdc53cbe3b6280e4130f85a8ddc037208131acef7a40914aa2b3795ac7bc6a",
            "comparison gate")
    require(encode(claim) == encode(expected), "comparison claim")
    return expected


def verify_subject(key, detail, gate):
    require(set(detail) == {"file", "valid_json", "source_type", "artifact_count",
                            "source_id", "source_metadata"}, "binding fields")
    require(detail["valid_json"] is True and detail["source_type"] == "image", "binding type")
    require(type(detail["artifact_count"]) is int and type(gate.get("components")) is int and
            detail["artifact_count"] == gate["components"],
            "component count")
    meta = detail["source_metadata"]
    require(set(meta) == {"manifestDigest", "imageID", "repoDigests", "userInput", "tags",
                          "os", "architecture"}, "image fields")
    require(meta["os"] == "linux" and meta["architecture"] == "amd64", "image platform")
    source_id, image_id, repo = IMAGES[key]
    require(meta["manifestDigest"] == "sha256:" + detail["source_id"], "manifest association")
    require(detail["source_id"] == source_id, "subject source")
    require(meta["imageID"] == "sha256:" + image_id, "image identity")
    require(meta["repoDigests"] == [repo], "repo identity")
    ref = "localhost/hexgenieos-image:v1" if key == "os" else repo
    require(meta["userInput"] == ref and meta["tags"] == ([ref] if key == "os" else []),
            "image reference")


def subjects(s09):
    require(set(s09) == {"utc", "base", "receipt", "sha256", "scope", "binding", "files", "gates"},
            "S0-09 fields")
    require(s09["receipt"] == (OLD / "receipts/HX-S0-09.json").as_posix() and
            s09["sha256"] == "3797828bbf2912ac108412b0125d39d02c6a887b0bc47a2b63ec32f7112380b3",
            "S0-09 receipt")
    require(s09["binding"] == "Existing image is not independently bound to a rebuild from the "
            "final current 59-file manifest." and s09["scope"] ==
            "Read-only verification of the existing historical OS image evidence. Three saved SBOMs "
            "are present. No image, signing, release, VM, hardware, install or package action. "
            "No scanner finding contents inspected. Historical reports do not cover a verified "
            "current rebuild.", "S0-09 scope")
    files = s09["files"]
    pins = {entry["path"]: entry for entry in files}
    require(len(pins) == len(files) and pins.keys() == SAVED.keys(), "evidence paths")
    for path, (size, pin) in SAVED.items():
        require(encode(pins[path]) == encode({"path": path, "bytes": size, "sha256": pin}),
                "evidence pin " + path)
    gates = s09["gates"]
    require(set(gates) == {*INVENTORIES, "secret_scan"}, "gate names")
    details = parse(read(OLD / BINDING, *SAVED[BINDING], keep=True))
    by_name = {d["file"]: d for d in details}
    require(len(by_name) == len(details) and set(by_name) == set(INVENTORIES.values()),
            "binding names")
    result = {}
    for key, filename in INVENTORIES.items():
        detail = by_name[filename]
        verify_subject(key, detail, gates[key])
        evidence = pins[CLOSEOUT + filename]
        observed = read(OLD / CLOSEOUT / filename, evidence["bytes"], evidence["sha256"])
        require(observed == evidence["sha256"], "inventory content")
        result[key] = {"inventory": evidence, "binding": detail, "license_gate": gates[key],
                       "recorded_gate_sha256": pins[LICENSE[key]]["sha256"]}
    require(len({v["binding"]["source_id"] for v in result.values()}) == 3, "subject identities")
    for key, pin in GATE_IDS.items():
        require(identity(gates[key]) == pin, "gate record " + key)
    return {"binding_sha256": pins[BINDING]["sha256"], "subjects": result,
            "receipt_sha256": s09["sha256"], "scope": s09["binding"],
            "historical_secret_scan": gates["secret_scan"],
            "recorded_scan_sha256": pins[SCAN]["sha256"], "scan_report_read": False,
            "verified_source_link": False}


def measure():
    require(sys.platform == "win32" and sys.version_info[:2] == (3, 11), "interpreter")
    require(str(Path.cwd()) == str(ROOT), "checkout")
    history, s09 = packet(W20), packet(S09)
    record = history["historical"]
    source = historical(record)
    dev = reviewed(history["continuation"])
    variant = comparison(source, dev, history["one_change_only"])
    return {
        "format": "W20-SOURCE/1", "w20_sha256": W20[2], "s0_09_sha256": S09[2],
        "named_source": {"files": len(source), "bytes": record["bytes"],
                         "manifest_sha256": record["manifest_sha256"],
                         "canonical_sha256": identity(source),
                         "overlaps": {name: source[name] for name in (ATTR, GATE)}},
        "development_only": history["continuation"], "hypothetical_gate_only": variant,
        "historical_only": subjects(s09), "unknown": history["unknown"],
        "unmeasured": ["historical_modes", "checkout_modes", "signature_trust",
                       "image_labels", "full_os_comparison", "current_image_contents"],
        "owner": {"D13": "no shipped AGPL, counsel pending",
                  "D17": "private dev scope only, physical boot blocked"},
        "decision": {"status": "BLOCKED", "rebuilt": False, "ready": False,
                     "sign": False, "install": False, "release": False,
                     "register": False, "legal_clearance": False},
    }


def verify_contract(raw):
    require(len(raw) <= 16384, "contract size")
    # Compare serialized JSON to distinguish bool/int and int/float as well as keys.
    require(encode(parse(raw)) + b"\n" == raw, "contract encoding")
    require(digest(raw) == "8fddf103d1afdce98e113a103309cddd5451fc7ab86c5fa2950d129610a2285d",
            "contract digest")


def main():
    require(len(sys.argv) == 1, "arguments")
    result = measure()
    raw = encode(result) + b"\n"
    verify_contract(raw)
    sys.stdout.buffer.write(raw)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, OSError, LookupError, RecursionError, OverflowError):
        sys.exit("W20 evidence unavailable or invalid. Release remains blocked.")
