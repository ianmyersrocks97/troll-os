"""Offline W34 known-byte comparison. No outcome grants promotion."""
import json
import math
import os
from pathlib import Path
import re
import stat
import sys

sys.path.insert(0, str(Path(__file__).parent))
import check_source_identity as w20
from check_source_identity import require


LIMIT = 128 << 20
ARCHIVE = w20.CLOSEOUT + w20.INVENTORIES["os"]
HISTORICAL = (w20.SAVED[ARCHIVE][1], *w20.IMAGES["os"])
EMPTY = w20.digest(b"")
OSTREE = re.compile(r"/sysroot/ostree/repo/objects/[0-9a-f]{2}/[0-9a-f]{62}\.file")
BLOCKED = dict(status="BLOCKED", build=False, sign=False, vm=False, release=False,
               legal_clearance=False, coverage_complete=False)


def finite(token):
    value = float(token)
    require(math.isfinite(value))
    return value


def decode(raw, pins):
    inventory, manifest, image, repo = pins
    require(all(w20.hexed(pin, 64) for pin in (inventory, manifest, image)))
    require(len(repo) <= 512 and re.fullmatch(
        r"[a-z0-9][a-z0-9.-]*(?::[0-9]{1,5})?(?:/[a-z0-9][a-z0-9._-]*)+@sha256:[a-f0-9]{64}", repo))
    require(0 < len(raw) <= LIMIT and w20.digest(raw) == inventory)
    # Bound container and element amplification before allocating the JSON tree.
    require(raw.count(b"{") + raw.count(b"[") <= 1_500_000 and raw.count(b",") <= 4_000_000)
    doc = json.loads(raw.decode("utf-8"), object_pairs_hook=w20.unique,
                     parse_float=finite, parse_constant=finite)
    require(doc["descriptor"]["name"] == "syft" and
            re.fullmatch(r"16\.[0-9]+\.[0-9]+", doc["schema"]["version"]))
    source = doc["source"]
    meta = source["metadata"]
    require(source["type"] == "image" and source["id"] == manifest)
    require(meta["manifestDigest"] == "sha256:" + manifest and
            meta["imageID"] == "sha256:" + image and meta["repoDigests"] == [repo])
    require(meta["os"] == "linux" and meta["architecture"] == "amd64")
    require(type(doc["artifacts"]) is list and type(doc["files"]) is list)
    return doc


def reference(doc, gate):
    names = set(gate["agpl_packages"])
    packages = [a for a in doc["artifacts"] if a["type"] == "rpm" and a["name"] in names]
    require(len(doc["artifacts"]) == gate["components"])
    require(len(packages) == len(names) == gate["agpl"] == 18 and
            {a["name"] for a in packages} == names)
    known = {}
    for package in packages:
        for row in package["metadata"]["files"]:
            if stat.S_ISREG(row["mode"]) and row["size"] > 0:
                digest = row["digest"]
                require(digest["algorithm"] == "sha256" and w20.hexed(digest["value"], 64))
                key = digest["value"], row["size"]
                known.setdefault(key, set()).add(row["path"])
    require(known)
    return known


def compare(doc, known):
    layers = doc["source"]["metadata"]["layers"]
    require(type(layers) is list)
    layer_ids = {layer["digest"] for layer in layers}
    require(layer_ids and all(re.fullmatch(r"sha256:[0-9a-f]{64}", v) for v in layer_ids))
    ids, locations, seen, matched = set(), set(), set(), set()
    sizes = {sha: size for sha, size in known}
    require(len(sizes) == len(known))
    sizes[EMPTY] = 0
    for artifact in doc["artifacts"]:
        require(all(type(artifact[k]) is str and artifact[k] for k in ("name", "type")))
        require(w20.hexed(artifact["id"], 16) and artifact["id"] not in ids)
        ids.add(artifact["id"])

    incomplete = empty = packaged = ostree = other = 0
    for row in doc["files"]:
        require(w20.hexed(row["id"], 16) and row["id"] not in ids)
        ids.add(row["id"])
        loc = row["location"]
        path, layer = loc["path"], loc["layerID"]
        require(type(path) is str and len(path) <= 4096 and path.startswith("/") and
                path.isprintable() and all(s not in ("", ".", "..") for s in path.split("/")[1:]))
        require(layer in layer_ids and (layer, path) not in locations)
        locations.add((layer, path))
        if "metadata" not in row and "digests" not in row:
            incomplete += 1
            continue
        metadata = row["metadata"]
        size = metadata["size"]
        require(metadata["type"] == "RegularFile" and type(size) is int and 0 <= size < 2**63)
        digests = row["digests"]
        require(type(digests) is list and 1 <= len(digests) <= 2)
        hashes = {}
        for item in digests:
            algo = item["algorithm"]
            require(set(item) == {"algorithm", "value"} and algo not in hashes)
            require(w20.hexed(item["value"], {"sha256": 64, "sha1": 40}[algo]))
            hashes[algo] = item["value"]
        sha = hashes["sha256"]
        require(sizes.setdefault(sha, size) == size and (sha == EMPTY) == (size == 0))
        if not size:
            empty += 1
            continue
        key = sha, size
        seen.add(key)
        if key in known:
            matched.add(key)
            if path in known[key]:
                packaged += 1
            elif OSTREE.fullmatch(path):
                ostree += 1
            else:
                other += 1
    require(seen)
    return dict(files=len(locations), incomplete=incomplete, empty=empty, distinct=len(seen),
                reference=len(known), reference_sha256=w20.identity(sorted(known)),
                matched_distinct=len(matched), matched_records=packaged + ostree + other,
                packaged_paths=packaged, ostree=ostree, other=other)


def history():
    evidence = w20.measure()
    w20.verify_contract(w20.encode(evidence) + b"\n")
    gate = evidence["historical_only"]["subjects"]["os"]["license_gate"]
    # W20 streams the opaque archive. Recheck the exact bytes we actually parse.
    path = w20.OLD / ARCHIVE
    size = w20.SAVED[ARCHIVE][0]
    before = w20.inspect_path(path)
    require(before[2] == size)
    with path.open("rb") as stream:
        require(w20.checked_meta(os.fstat(stream.fileno())) == before)
        raw = stream.read(size + 1)
        require(w20.checked_meta(os.fstat(stream.fileno())) == before)
    require(len(raw) == size and w20.inspect_path(path) == before)
    doc = decode(raw, HISTORICAL)
    known = reference(doc, gate)
    return known, compare(doc, known)


def run(args, stream):
    historic = args == ["historical"]
    require(historic or (len(args) == 5 and args[0] == "candidate"))
    known, summary = history()  # Release the Syft tree before reading stdin.
    if not historic:
        summary = compare(decode(stream.read(LIMIT + 1), args[1:]), known)
    hit = summary["matched_distinct"] > 0
    return int(hit and not historic), dict(BLOCKED, mode=args[0], counts=summary,
                                           finding="KNOWN_BYTES" if hit else "NO_MATCH_OBSERVED")


def main():
    try:
        code, result = run(sys.argv[1:], sys.stdin.buffer)
    except (ValueError, TypeError, OSError, LookupError, RecursionError, OverflowError, MemoryError):
        code, result = 2, dict(BLOCKED, finding="INVALID_EVIDENCE")
    sys.stdout.buffer.write(w20.encode(result) + b"\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
