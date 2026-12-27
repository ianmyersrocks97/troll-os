"""Reassemble saved supplemental guest records. A sample output does not prove a live production route."""
import argparse
import base64
from collections import Counter
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import subprocess
import zlib


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def read(folder, name):
    path = folder / name
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 8 << 20, "Invalid local record")
    return path.read_bytes()


def decode(parts):
    # Each sequence is one compressed JSON event split across serial messages.
    require(2 <= len(parts) <= 4096, "Unexpected serial record count")
    events, pos = [], 0
    while pos < len(parts):
        seq, first, n, expected, _ = parts[pos]
        size = int(n)
        require(seq == str(len(events)) and first == "0" and 1 <= size <= 64
                and pos + size <= len(parts), "Missing or unordered event")
        fragments = []
        for number in range(size):
            row = parts[pos + number]
            require(len(row) == 5 and row[:4] == [seq, str(number), n, expected] and len(row[4]) <= 1024,
                    "Missing, different or reordered fragment")
            fragments.append(row[4])
        packed = base64.b64decode("".join(fragments), validate=True)
        dec = zlib.decompressobj()
        raw = dec.decompress(packed, 65537)
        require(len(raw) <= 65536 and dec.eof and not (dec.unused_data or dec.unconsumed_tail)
                and digest(raw) == expected, "Invalid compressed event")
        events.append(json.loads(raw))
        pos += size
    return events


def receipt_checks(events, report):
    require(events[0] == report["begin"] and events[-1] == report["end"]
            and events[0]["type"] == "start" and events[-1]["type"] == "end", "Wrong start or end record")
    require(all(e["type"] == "batch" and e["rows"] for e in events[1:-1]), "Unexpected empty batch")
    rows = [row for event in events[1:-1] for row in event["rows"]]
    require(rows == report["checks"], "The stored checks differ from the guest records")
    expected = {f"HIVE-{i:03}" for i in range(1, 621)}
    require({r["id"] for r in rows} == expected and len(rows) == events[0]["count"] == report["bindings"] == 620
            and all(r["binding"] is True for r in rows), "Catalog coverage or binding mismatch")
    counts = Counter(r["status"] for r in rows)
    require(set(counts) <= {"BOUNDED", "BLOCKED"} and counts == report["counts"] == events[-1]["counts"],
            "Count mismatch")
    for r in rows:
        if r["status"] == "BOUNDED":
            require(r["confirmed"] is True and r["stage"] == "reopened" and r["restart"] is True
                    and r["refused_voice_and_replay"] is True and r["delivered_bytes"] > 0
                    and re.fullmatch("[0-9a-f]{64}", r["sha256"]), "Incomplete reopened example")
        else:
            require(r["stage"] in ("planning", "execution") and r.get("reason"), "Missing reason")
    return rows


def run(folder, build, tree):
    data = {name: read(folder, name + ".json") for name in ("catalog", "summary", "files", "fragments")}
    run, boot, inputs, f = map(json.loads, data.values())
    src = build["source"]
    require(re.fullmatch("[0-9a-f]{40}", src) and re.fullmatch("[0-9a-f]{64}", build["disk_sha256"]),
            "Expected a checked build receipt")
    require(boot == run["boot"] and all(boot[k] == inputs[k] for k in inputs), "Mismatched overlay")
    cfg, begin = boot["config"], run["begin"]
    require(boot["base"] == run["source_commit"] == src == begin["commit"] == cfg["commit"]
            and boot["raw"] == build["disk_sha256"] and boot["qemu_rc"] == 0 and boot["exit_marker"]
            and boot["unchanged"] is True, "Wrong build, crash or backing change")
    require(begin["lock"] == build["package_lock"] == run["lock_sha256"]
            and begin["source"] == cfg["source"] == run["module_sha256"] == run["end"]["source"]
            and cfg["ids"] == list(range(1, 621)), "Version or scope mismatch")

    def blob(name):
        return subprocess.check_output(["git", "-C", str(tree), "show", src + ":" + name],
                                       timeout=45, stdin=subprocess.DEVNULL)

    for helper in ("prove_catalog.py", "prove_intent_catalog.py"):
        require(digest(blob("tools/" + helper)) == cfg["tools"][helper]
                == boot["files"]["usr/lib/hexgenie/tools/" + helper], "Mismatched tool source")
    author = blob("catalog/HIVE_catalog_620_flagged_v2.csv")
    source = csv.reader(io.StringIO(author.decode("utf-8-sig"), newline=""))
    header = next(source)
    require(header[-2:] == ["suggested_linux_or_open_route", "v2_change"]
            and header[:2] == ["id", "capability"], "Wrong authoring schema")
    table = io.StringIO(newline="")
    writer = csv.writer(table, lineterminator="\n")
    writer.writerow(header[:-2])
    labels = {}
    for row in source:
        require(len(row) == len(header) and row[0] not in labels, "Invalid source catalog")
        writer.writerow(row[:-2])
        labels[row[0]] = row[1]
    require(len(labels) == 620 and digest(table.getvalue().encode()) == begin["catalog"]
            == cfg["catalog"] == run["csv_sha256"], "Deployed CSV does not match this commit")
    events = decode(f)
    rows = receipt_checks(events, run)
    selection = {202, 210, 301, 302, 303, 307, 313, 322, 327, 332, 341, 342, 343, 344, 345, 346, 347, 348, 521, 604}
    chosen = {r["id"]: {"name": labels[r["id"]], **{k: r.get(k) for k in
              ("status", "stage", "format", "delivered_bytes", "reason")}} for r in rows
              if int(r["id"].split("-")[1]) in selection}
    return {"source": src, "disk_sha256": boot["raw"], "unchanged_reported": True,
            "sha256": {k: digest(v) for k, v in data.items()}, "fragments": len(f), "events": len(events),
            "author_csv_sha256": digest(author), "runtime_csv_sha256": run["csv_sha256"],
            "matched": len(rows), "counts": run["counts"], "selected": chosen,
            "overlay_files": len(boot["files"]), "apparmor": begin.get("apparmor"),
            "privileges": begin.get("privileges"), "reported_denials": boot.get("denials"),
            "formats": dict(Counter(r["format"] for r in rows if r["status"] == "BOUNDED")),
            "blocked": {r["id"]: r["stage"] for r in rows if r["status"] == "BLOCKED"},
            "scope": "Recorded API examples on a modified test guest. No independent media playback or live device pass."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("checked_build", type=Path)
    parser.add_argument("source_tree", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.folder, json.loads(args.checked_build.read_bytes()), args.source_tree), indent=2))
