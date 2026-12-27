"""Explicitly scoped, copy-only local file jobs with checksum and archive proofs."""
from __future__ import annotations

import ast
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
import os
from pathlib import PurePosixPath
import re
import secrets
import shutil
import unicodedata
from zipfile import ZIP_DEFLATED, ZipFile

from .core import Blocked, confined
from .office_tools_utilities import image, save_image
from .productivity_base import (BUDGET, digest, entries, integer, key, load, read,
                                records, report, require, source, target, text, tools, write)
from .productivity_personal import _secret

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    21: ("browse and rename files|move a file", "Create a renamed copy below the job folder. No removals or overwrites."),
    22: ("find files by name|search file names", "Case-insensitive substring search on explicitly selected paths with folder exclusions."),
    23: ("compress files|extract a zip", "Small ZIPs with static data files, bounded expansion and regular files only. No executables."),
    24: ("calculate file checksums|hash this file", "Selected job files, SHA-256, SHA-512 and BLAKE2b."),
    25: ("find exact duplicates|find duplicate files", "Hash group plus byte comparison of selected files. No deletions."),
    26: ("measure disk usage|measure folder size", "Explicit files and direct parent folders. Physical allocation is unknown on hosts without st_blocks."),
    27: ("batch rename files|number my files", "Numbered names for new staged copies with a reversal map. Originals stay in place."),
    28: ("sync two folders|synchronize folders", "Two staged mirror copies of selected flat folders. Divergent same-name files require review."),
    29: ("encrypt a file|encrypt an archive", "AES-256-GCM encryption of one job file using a separately provisioned key. No password input or key export."),
    30: ("create a local backup|make a versioned backup", "Immutable job snapshot of selected static files. Retention policy recorded for review. No automatic pruning."),
    31: ("restore a backup|restore files from a snapshot", "Static files in a HIVE ZIP verified against the original snapshot digest. Restores modification times and bytes only."),
    32: ("copy a disk image|image an owned disk", "Owned, unmounted virtual disk file up to 8 MiB. No physical drive access."),
    33: ("recover a deleted image|recover lost pictures", "Read-only PNG carving on explicitly owned unmounted raw image files. Completeness is unknown."),
    34: ("inspect drive health|check SMART data", "Interpret a supplied smartctl JSON snapshot. No live drive commands or health prediction."),
    35: ("catalog file metadata|index file properties", "Selected file size, time, SHA-256, supplied tags and PNG dimensions."),
    36: ("find similar pictures|compare similar images", "PNG pairs ranked with a difference hash and thumbnail color distance. Human review required."),
    37: ("organize documents by subject|tag my documents", "Keyword scoring for local text with a supplied taxonomy. No automatic moves."),
    38: ("summarize an archive|search inside a zip", "UTF-8 text and Markdown files in a bounded ZIP. Returns exact excerpts, query hits and coverage. No OCR."),
    39: ("find reclaimable storage|review storage savings", "Byte-identical selected files only. Protects dependencies and designated folders. No deletion."),
    40: ("consolidate project copies|combine repositories", "Build a verified source bundle and backup of selected project files. Checks Python syntax and declared dependencies. No checkout, command execution or build."),
}

_DATA = {".txt", ".md", ".csv", ".tsv", ".json", ".png", ".jpg", ".jpeg", ".webp",
         ".pdf", ".docx", ".xlsx", ".pptx", ".wav", ".mp4", ".bin", ".glb"}
_SAFE = _DATA | {".zip", ".img", ".raw", ".enc"}
_CODE = _DATA | {".py", ".toml", ".yaml", ".js", ".mjs", ".ts", ".css"}
MAX_FILES = 48


def _name(root, name, extensions=_SAFE):
    confined(root, name, must_exist=False)
    path = PurePosixPath(name)
    # Only byte readers and metadata queries may inspect arbitrary extensions.
    # Every writer, archive and copy keeps its original file-type allowlist.
    require((extensions is None or path.suffix.lower() in extensions) and all(not part.startswith(".") and len(part) <= 120
            and not any(unicodedata.category(c) == "Cf" for c in part) for part in path.parts),
            "Select regular data files with visible names and supported extensions.")
    return name


def _names(root, names, extensions=_SAFE):
    seen = set()
    for name in entries(names, MAX_FILES):
        _name(root, name, extensions)
        folded = unicodedata.normalize("NFC", name).casefold()
        require(folded not in seen, "Two paths resolve to the same name.")
        seen.add(folded)
    for name in seen:
        require(not any(str(parent) in seen for parent in PurePosixPath(name).parents),
                "A path cannot be both a file and a folder.")
    return sorted(names)


def _selected(root, names, extensions=_SAFE):
    selected = {}
    total = 0
    for name in _names(root, names, extensions):
        path = source(root, name)
        total += path.stat().st_size
        require(total <= BUDGET, "Split the selection into jobs of at most eight MiB.")
        selected[name] = path.read_bytes()
    return selected


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _copy(root, files):
    _names(root, list(files)) if len(files) <= MAX_FILES else _check_mirrors(root, files)
    destinations = {name: target(root, name) for name in files}
    for name, path in destinations.items():
        path.parent.mkdir(exist_ok=True, parents=True)
        write(root, name, files[name])
    return list(files)


def _check_mirrors(root, files):
    require(0 < len(files) <= 2 * MAX_FILES)
    for prefix in ("merged-left/", "merged-right/"):
        _names(root, [k for k in files if k.startswith(prefix)])
    require(all(k.startswith(("merged-left/", "merged-right/")) for k in files))


def _pack(files):
    buf = BytesIO()
    with ZipFile(buf, mode="w", compression=ZIP_DEFLATED, allowZip64=False) as archive:
        for name, raw in sorted(files.items()):
            archive.writestr(name, raw)
    return buf.getvalue()


def _unpack(root, name, extensions=_DATA):
    from .productivity_archive import read_archive
    path = source(root, name, (".zip",))
    result = read_archive(path, max_files=MAX_FILES, max_total=BUDGET)
    _names(root, list(result), extensions)
    require(all(result.values()), "Use ordinary nonempty data files.")
    return result


def _moves(n, root, d):
    if d.get("overwrite") or d.get("delete"):
        raise Blocked("Only new reversible copies can be created.")
    files = _selected(root, [d["source"]] if n == 21 else d["files"])
    names = {}
    for i, (old, raw) in enumerate(files.items(), 1):
        ext = PurePosixPath(old).suffix
        new = d["destination"] if n == 21 else "renamed/" + key(d["prefix"]) + f"-{i:03d}" + ext
        require(PurePosixPath(new).suffix.lower() == ext.lower(), "Keep the original file extension.")
        names[new] = {"from": old, "sha256": _sha(raw)}
    require(len(names) == len(files))
    _names(root, list(names))
    return {"reverse": names}, {new: files[entry["from"]] for new, entry in names.items()}


def _search(root, d):
    query = text(d["query"], 80).casefold()
    excluded = [key(k).casefold() for k in entries(d.get("exclude", []), 32, empty=True)]
    hits = []
    for name in _names(root, d["files"], None):
        parts = name.casefold().split("/")
        if any(part in excluded for part in parts[:-1]):
            continue
        if query in parts[-1]:
            source(root, name)
            hits.append(name)
    return {"matches": hits}


def _dupes(files):
    groups = defaultdict(list)
    for name, raw in files.items():
        groups[_sha(raw)].append(name)
    return [names for names in groups.values() if len(names) > 1
            and all(files[p] == files[names[0]] for p in names[1:])]


def _usage(root, d):
    rows, errors = {}, []
    for name in _names(root, d["files"], None):
        try:
            info = source(root, name).stat()
        except (PermissionError, FileNotFoundError):
            errors.append(name)
            continue
        group = str(PurePosixPath(name).parent)
        row = rows.setdefault(group, {"logical_bytes": 0, "allocated_bytes": 0 if hasattr(info, "st_blocks") else None})
        row["logical_bytes"] += info.st_size
        if row["allocated_bytes"] is not None:
            row["allocated_bytes"] += info.st_blocks * 512
    return {"folders": rows, "unavailable": errors}


def _sync(root, d):
    require(d["policy"] == "merge-uncontested")
    left, right = key(d["left"]), key(d["right"])
    require(left.casefold() != right.casefold())
    files = _selected(root, d["files"])
    merged, conflicts, sides = {}, [], set()
    for name, raw in files.items():
        folder, leaf = name.split("/")
        require(folder in (left, right))
        sides.add(folder)
        if leaf in merged and merged[leaf] != raw:
            conflicts.append(leaf)
        else:
            merged[leaf] = raw
    require(sides == {left, right})
    _names(root, list(merged))
    copies = {f"merged-{side}/{leaf}": raw for leaf, raw in merged.items()
              for side in ("left", "right") if leaf not in conflicts}
    return {"conflicts": conflicts, "copied": sorted(copies), "originals_unchanged": True}, copies


def _snapshot(root, d):
    material = _selected(root, entries(d["files"], MAX_FILES - 1), _DATA)
    version = integer(d["version"], 1, 999999)
    catalog = {name: {"sha256": _sha(raw), "bytes": len(raw), "mtime": int(source(root, name).stat().st_mtime)}
               for name, raw in material.items()}
    manifest = {"version": version, "keep_last": integer(d["keep_last"], 1, 1000), "entries": catalog}
    files = {f"files/{k}": raw for k, raw in material.items()}
    files["manifest.json"] = json.dumps(manifest, sort_keys=True).encode()
    require(sum(map(len, files.values())) <= BUDGET)
    _names(root, list(files), _DATA)
    return f"snapshot-{version:06d}.zip", files


def _restore(root, d):
    from scaffold.coordinator.f17_http import parse_strict_json
    require(digest(source(root, d["archive"])) == d["sha256"], "The backup does not match the original snapshot digest.")
    archive = _unpack(root, d["archive"])
    manifest = parse_strict_json(archive.pop("manifest.json"))
    catalog = manifest["entries"]
    require(set(archive) == {f"files/{k}" for k in catalog})
    _names(root, list(catalog), _DATA)
    files, times = {}, {}
    for item, props in catalog.items():
        raw = archive["files/" + item]
        require(props["sha256"] == _sha(raw) and props["bytes"] == len(raw), "Backup file verification failed.")
        dest = "restored/" + item
        files[dest] = raw
        times[dest] = integer(props["mtime"], 0, 4_102_444_800)
    return {"version": integer(manifest["version"], 1, 999999), "mtime": times}, files


def _owned(root, d):
    if d.get("owned") is not True or d.get("unmounted") is not True or d.get("device"):
        raise Blocked("Select an owned, unmounted raw image file. Physical drives are unavailable.")
    raw = source(root, d["source"], (".raw", ".img")).read_bytes()
    require(len(raw) % 512 == 0, "Expected complete 512-byte sectors.")
    return raw


def _carve(raw):
    from PIL import Image
    sig, end = b"\x89PNG\r\n\x1a\n", b"\x00\x00\x00\x00IEND\xaeB\x60\x82"
    hits, files = [], {}
    cur = 0
    for _ in range(128):
        start = raw.find(sig, cur)
        if start < 0:
            break
        until = raw.find(end, start + len(sig))
        if until < 0:
            break
        segment = raw[start:until + len(end)]
        cur = start + len(sig)
        try:
            with Image.open(BytesIO(segment), formats=["PNG"]) as img:
                if img.width * img.height > 4_000_000:
                    continue
                img.verify()
            with Image.open(BytesIO(segment), formats=["PNG"]) as img:
                img.load()
        except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
            continue
        cur = until + len(end)
        name = f"recovered-{start}.png"
        files[name] = segment
        hits.append({"name": name, "offset": start, "integrity": "PNG decoded and CRC checked", "sha256": _sha(segment)})
        if len(files) == 24:
            break
    return {"matches": hits, "source_sha256": _sha(raw), "complete": False}, files


def _smart(root, d):
    data = load(root, d["source"])
    if not isinstance(data.get("smart_status", {}).get("passed"), bool):
        raise Blocked("This snapshot lacks a supported SMART status field.")
    device = text(data["device"]["name"], 160)
    require(device == d["device"], "Select the matching device snapshot.")
    return {"device": device, "reported_passed": data["smart_status"]["passed"],
            "model": text(data["model_name"], 120), "temperature_c": data.get("temperature", {}).get("current"),
            "reported_power_on_hours": data.get("power_on_time", {}).get("hours"), "source_sha256": digest(source(root, d["source"]))}


def _metadata(root, d):
    rows = []
    tags = d.get("tags", {})
    files = _names(root, d["files"], None)
    require(type(tags) is dict and set(tags) <= set(files))
    for name in files:
        path = source(root, name)
        info = path.stat()
        row = {"path": name, "suffix": path.suffix.lower(), "bytes": info.st_size, "sha256": digest(path),
               "modified_utc": datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat(),
               "tags": sorted({key(t) for t in entries(tags.get(name, []), 20, empty=True)})}
        if path.suffix.lower() == ".png":
            row["dimensions"] = list(image(root, name).size)
        rows.append(row)
    return {"files": rows}


def _similar(root, d):
    from scaffold.adapters_factory import f13_files_ext as local
    from PIL import ImageStat, ImageChops
    threshold = integer(d["max_hamming"], 0, 12)
    max_color = integer(d["max_color_distance"], 0, 80)
    features = {}
    pairs = []
    for name in _names(root, entries(d["files"], 24), {".png"}):
        slide = image(root, name)
        fingerprint, thumb = local._dhash_64(slide), slide.resize((32, 32))
        for old, (bits, prev) in features.items():
            diff = (fingerprint ^ bits).bit_count()
            delta = sum(ImageStat.Stat(ImageChops.difference(thumb, prev)).mean) / 3
            if diff <= threshold and delta <= max_color:
                pairs.append({"files": [old, name], "hamming": diff, "mean_channel_error": round(delta, 4)})
        features[name] = (fingerprint, thumb)
    require(len(features) >= 2)
    return {"pairs": pairs, "review_only": True}


def _classify(root, d):
    groups = records(d["taxonomy"], "id keywords", 32, unique="id")
    rules = {row["id"]: {text(w, 40).casefold() for w in entries(row["keywords"], 40)} for row in groups}
    labels = []
    for name, raw in _selected(root, d["files"], {".txt", ".md"}).items():
        tokens = set(re.findall(r"[\w-]+", raw.decode("utf-8").casefold()))
        matches = {k: sorted(tokens & words) for k, words in rules.items()}
        top = max(map(len, matches.values()))
        best = [k for k, words in matches.items() if len(words) == top and top > 0]
        labels.append({"path": name, "matches": matches, "suggested_folder": best[0] if len(best) == 1 else None})
    return {"proposals": labels, "moved": False}


def _catalog(root, d):
    from scaffold.docs_pipeline.local_summary import extractive_summary_contract
    entries_in_zip = _unpack(root, d["archive"])
    query = text(d["query"], 80)
    summaries, skipped, found = [], [], []
    for path, raw in entries_in_zip.items():
        if PurePosixPath(path).suffix.lower() not in {".txt", ".md"} or len(raw) > 200_000:
            skipped.append(path)
            continue
        try:
            body = raw.decode("utf-8")
        except UnicodeError:
            skipped.append(path)
            continue
        summary = extractive_summary_contract(body, max_chars=512)
        if not summary["ok"]:
            skipped.append(path)
            continue
        summaries.append({"path": path, "sha256": _sha(raw), "quote": summary["summary"],
                          "source_sentence_indices": summary["source_indices"]})
        hit = re.search(re.escape(query), body, re.I)
        if hit:
            found.append({"path": path, "start": hit.start(), "end": hit.end(), "text": hit.group()})
    return {"total": len(entries_in_zip), "summaries": summaries, "skipped": skipped, "first_matches": found}


def _reclaim(root, d):
    files = _selected(root, d["files"])
    protected = {key(v).casefold() for v in entries(d["protected_roots"], 50, empty=True)}
    deps = set(entries(d["dependencies"], MAX_FILES, empty=True))
    require(deps <= set(files), "Include dependency files in the inventory.")
    safe = deps | {n for n in files if protected & {p.casefold() for p in n.split("/")[:-1]}}
    options = []
    for group in _dupes(files):
        keep = next((name for name in group if name in safe), group[0])
        for name in group:
            if name not in safe and name != keep:
                options.append({"candidate": name, "keep": keep, "bytes": len(files[name])})
    return {"review": options, "protected": sorted(safe), "logical_bytes": sum(x["bytes"] for x in options), "deleted": False}


def _projects(root, d):
    projects = records(d["projects"], "id depends files", 12, unique="id")
    ids = {row["id"] for row in projects}
    require(len(ids) >= 2 and len({p.casefold() for p in ids}) == len(ids))
    graph, owners, order = {}, {}, []
    for row in projects:
        project = row["id"]
        graph[project] = sorted({key(n) for n in entries(row["depends"], 12, empty=True)})
        require(set(graph[project]) <= ids, "A required project is missing.")
        for path in entries(row["files"], 30):
            require(path not in owners and path.startswith(project + "/"), "Keep each file inside its project folder.")
            owners[path] = project
    while len(order) < len(ids):
        ready = sorted(k for k, deps in graph.items() if k not in order and set(deps) <= set(order))
        require(ready, "Resolve the dependency cycle before combining the repositories.")
        order.extend(ready)
    files = _selected(root, list(owners), _CODE)
    rows = []
    for path, raw in files.items():
        if path.endswith(".py"):
            require(len(raw) <= 128_000, "Split large source files before checking syntax.")
            try:
                ast.parse(raw.decode("utf-8"), filename=path)
            except SyntaxError:
                raise ValueError("Python syntax check failed.") from None
        rows.append({"project": owners[path], "path": path, "sha256": _sha(raw)})
    meta = {"files": rows, "order": order, "dependencies": graph, "build_executed": False}
    combined = {"projects/" + k: v for k, v in files.items()}
    combined["projects.json"] = json.dumps(meta, ensure_ascii=False, sort_keys=True).encode()
    _names(root, list(combined), _CODE)
    require(sum(map(len, combined.values())) <= BUDGET)
    return meta, files, combined


def _plan(n, root, d):
    if n in (21, 27):
        return _moves(n, root, d)
    if n == 22:
        return _search(root, d), {}
    if n == 23:
        require(d["operation"] == "extract")
        files = _unpack(root, d["archive"])
        return {"hashes": {name: _sha(raw) for name, raw in files.items()}}, {"extracted/" + k: v for k, v in files.items()}
    if n == 24:
        from scaffold.adapters_factory import f13_files_ext as local
        alg = d["algorithm"]
        require(alg in ("sha256", "sha512", "blake2b"))
        path = source(root, _name(root, d["source"], None))
        result = local.file_checksum(path, root, algorithm=alg)
        return {"name": d["source"], "algorithm": alg, "digest": result["digest"], "bytes": result["bytes"]}, {}
    if n == 25:
        return {"groups": _dupes(_selected(root, d["files"], None)), "deleted": False}, {}
    if n == 26:
        return _usage(root, d), {}
    if n == 28:
        return _sync(root, d)
    if n == 31:
        return _restore(root, d)
    if n == 32:
        raw = _owned(root, d)
        return {"sectors": len(raw) // 512, "bytes": len(raw), "sha256": _sha(raw)}, {"copy.img": raw}
    if n == 33:
        return _carve(_owned(root, d))
    return {34: _smart, 35: _metadata, 36: _similar, 37: _classify, 38: _catalog, 39: _reclaim}[n](root, d), {}


def operation(n, d, root):
    if d.get("delete") or d.get("overwrite") or d.get("prune") or d.get("build"):
        raise Blocked("Only copy and review operations are available in this job.")
    if n == 23 and d["operation"] == "compress":
        payload = _selected(root, d["files"], _DATA)
        return {"files": [write(root, "archive.zip", _pack(payload))]}
    if n == 29:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        vault = AESGCM(_secret(root, d))
        raw = source(root, _name(root, d["source"])).read_bytes()
        nonce = secrets.token_bytes(12)
        return {"files": [write(root, "encrypted.enc", nonce + vault.encrypt(nonce, raw, b"HIVE-file-v1"))]}
    if n == 30:
        filename, files = _snapshot(root, d)
        return {"files": [write(root, filename, _pack(files))]}
    if n == 40:
        meta, backup, combined = _projects(root, d)
        return {"files": [report(root, "projects", meta), write(root, "backup.zip", _pack(backup)),
                          write(root, "consolidated.zip", _pack(combined))]}
    info, files = _plan(n, root, d)
    if n == 32:
        require(shutil.disk_usage(root).free >= info["bytes"] + 65536, "Not enough free space for the disk image.")
    label = f"file-report-{n:03d}"
    require(label + ".json" not in files)
    target(root, label + ".json")
    extra = _copy(root, files) if files else []
    if n == 31:
        for filename, mtime in info["mtime"].items():
            os.utime(source(root, filename), (mtime, mtime))
    return {"files": [report(root, label, info), *extra]}


def verify(n, d, out, root):
    name, *extra = out["files"]
    if n == 23 and d["operation"] == "compress":
        return not extra and _unpack(root, name) == _selected(root, d["files"], _DATA)
    if n == 29:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        aes = AESGCM(_secret(root, d))
        raw = source(root, name).read_bytes()
        return not extra and aes.decrypt(raw[:12], raw[12:], b"HIVE-file-v1") == source(root, d["source"]).read_bytes()
    if n == 30:
        expected, files = _snapshot(root, d)
        return name == expected and not extra and _unpack(root, name) == files
    info = load(root, name)
    if n == 40:
        meta, backup, combined = _projects(root, d)
        return (info == meta and len(extra) == 2 and _unpack(root, extra[0], _CODE) == backup
                and _unpack(root, extra[1], _CODE) == combined)
    expected, files = _plan(n, root, d)
    if expected != info or extra != list(files) or any(source(root, f).read_bytes() != files[f] for f in extra):
        return False
    if n == 24:
        return info["digest"] == hashlib.new(d["algorithm"], source(root, d["source"]).read_bytes()).hexdigest()
    if n == 28:
        return all(files["merged-right/" + k.split("/")[1]] == v for k, v in files.items() if k.startswith("merged-left/"))
    if n == 31:
        return all(int(source(root, k).stat().st_mtime) == m for k, m in info["mtime"].items())
    if n == 33:
        original = _owned(root, d)
        return all(original[h["offset"]:].startswith(files[h["name"]]) for h in info["matches"])
    if n == 38:
        return len(info["summaries"]) + len(info["skipped"]) == info["total"]
    if n == 39:
        candidates = {x["candidate"] for x in info["review"]}
        return not candidates.intersection(info["protected"]) and len(candidates) == len(info["review"])
    return True


def example(n, root):
    from PIL import Image, ImageDraw
    if n == 32:
        return {"owned": True, "unmounted": True, "source": write(root, "disk.raw", bytes(range(256)) * 8)}
    if n == 33:
        buf = BytesIO()
        Image.new("RGB", (24, 24), "#219ebc").save(buf, "PNG")
        raw = b"disk" + b"\0" * 64 + buf.getvalue()
        return {"owned": True, "unmounted": True, "source": write(root, "disk.img", raw.ljust(1024, b"\0"))}
    if n == 34:
        return {"device": "sample", "source": report(root, "snapshot", {
            "device": {"name": "sample"}, "model_name": "Test Drive", "smart_status": {"passed": True},
            "temperature": {"current": 32}, "power_on_time": {"hours": 332}})}
    if n == 36:
        pic = Image.new("RGB", (120, 120), "white")
        ImageDraw.Draw(pic).ellipse((12, 12, 108, 108), fill="#005577")
        paths = [save_image(root, "a.png", pic), save_image(root, "b.png", pic.resize((100, 100))),
                 save_image(root, "c.png", Image.new("RGB", (120, 120), "red"))]
        return {"files": paths, "max_hamming": 8, "max_color_distance": 10}
    if n == 40:
        for name in ("base", "ui"):
            (root / name).mkdir()
        core = write(root, "base/value.py", "def value():\n    return 3\n")
        app = write(root, "ui/report.py", "from base.value import value\n")
        return {"projects": [{"id": "ui", "depends": ["base"], "files": [app]},
                             {"id": "base", "depends": [], "files": [core]}]}
    if n == 28:
        (root / "a").mkdir()
        (root / "b").mkdir()
        names = [write(root, "a/note.txt", "Check"), write(root, "b/item.txt", "Other"),
                 write(root, "a/conflict.txt", "Version A"), write(root, "b/conflict.txt", "Version B")]
        return {"files": names, "left": "a", "right": "b", "policy": "merge-uncontested"}
    first = write(root, "report.txt", "Review the studio budget. The budget includes supplies.")
    second = write(root, "care.md", "The garden needs watering. Check rose petals.")
    files = [first, second]
    if n in (25, 39):
        files.append(write(root, "copy.txt", read(root, first)))
        return {"files": files, "protected_roots": [], "dependencies": [first]}
    if n == 29:
        return {"source": first, "privacy": "encrypted", "key_file": write(root, "vault.key", secrets.token_bytes(32))}
    if n in (30, 31):
        settings = {"files": files, "version": 3, "keep_last": 4}
        if n == 30:
            return settings
        filename, payload = _snapshot(root, settings)
        write(root, filename, _pack(payload))
        return {"archive": filename, "sha256": digest(source(root, filename))}
    if n == 38:
        return {"archive": write(root, "notes.zip", _pack(_selected(root, files))), "query": "rose"}
    return {
        21: {"source": first, "destination": "review/new.txt"},
        22: {"files": files, "query": "REPORT", "exclude": []},
        23: {"operation": "compress", "files": files},
        24: {"source": first, "algorithm": "sha256"},
        26: {"files": files + ["missing.txt"]},
        27: {"files": files, "prefix": "draft"},
        35: {"files": files, "tags": {first: ["budget"]}},
        37: {"files": files, "taxonomy": [{"id": "garden", "keywords": ["garden", "rose"]},
                                         {"id": "finance", "keywords": ["budget"]}]},
    }[n]


TOOLS = tools(SPECS, operation, example, verify)
