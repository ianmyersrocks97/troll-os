"""A-04. Reconcile installed Ruflo lifecycle declarations as data. Never run a hook."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import stat
import sys
from types import SimpleNamespace

# -I excludes the script directory. Import only our sibling A-03 helper.
sys.path.insert(0, str(Path(__file__).absolute().parent))
from audit_ruflo_outputs import ROOT, REF, REF_SHA, coverage, pinned, rejects, require, verify
sys.path.pop(0)

PREFLIGHT = REF.with_name("s9-hook-preflight.json")
PREFLIGHT_SHA = "b2a57ab99881be7d8ef7ff8002d066e259cfa2e69e003a4084dda1974e79e9c8"
# Two canonical projections of the pinned source_probe_sha256 receipt. No raw log required.
MANIFEST_SHA = "d2a70f0989a1f73f12e8cc8fa5460fbc82ef02916ae5b7443d7415e69ccfdbb0"
LIFECYCLE_SHA = "0aa91d1d299e95962d0cfe8d5d94a751c64e2be457296807d9ff58fcc44b10a3"
EVENTS = {"preinstall": 1, "install": 3, "postinstall": 5, "prepare": 55}
LIMIT = 64 * 1024
CLI = "node_modules/@claude-flow/cli"
GOOGLE = "node_modules/@google/genai"
HNSW = "node_modules/hnswlib-node"
PACKAGE = r"(?:@[a-z0-9_-]+/)?[a-z0-9_-][a-z0-9._-]*"
ENTRIES = {"binding.gyp", "scripts/postinstall.cjs", "scripts/postinstall.js",
           "script/install.js", "scripts/prepare.js"}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def location(key, filename):
    # Inputs come only from the digest-checked lock and preflight, never from a script.
    require(re.fullmatch(rf"node_modules/{PACKAGE}(?:/node_modules/{PACKAGE})*", key)
            and all(not p.endswith(".") and not Path(p).is_reserved() for p in key.split("/"))
            and (filename == "package.json" or filename in ENTRIES), "unsafe path")
    return ROOT / key.removeprefix("node_modules/") / filename


def check_component(meta):
    require(not stat.S_ISLNK(meta.st_mode)
            and not meta.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT, "redirect")


def read_input(key, filename):
    path = location(key, filename)
    require(path.is_absolute(), "Windows path required")
    for part in (*reversed(path.parents), path):
        try:
            meta = part.lstat()
        except FileNotFoundError:
            if part in (path, path.parent) and key == GOOGLE and filename == "scripts/prepare.js":
                return None
            raise
        check_component(meta)
        if part != path:
            require(stat.S_ISDIR(meta.st_mode), "non-directory ancestor")
    require(stat.S_ISREG(meta.st_mode) and meta.st_size <= LIMIT, "file type/size")
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    require(len(data) == meta.st_size, "size changed")
    return data


def scope(ref, lock, pre):
    coverage(ref, lock)
    require(pre["reconciliation"] == REF_SHA and pre["lock"] == ref["lock_sha256"]
            and pre["probe"] == ref["source_probe_sha256"] and pre["runtime"] == "NOT_RUN"
            and pre["admission"] == "WITHHELD", "preflight")
    flags = sorted(k for k, v in lock["packages"].items() if v.get("hasInstallScript") is True)
    require(len(flags) == 10 and flags == sorted(pre["flags"]) == sorted(ref["lock_install_flags"]),
            "install flags")


def inventory(packages, raw):
    require(raw.keys() == packages.keys(), "manifest paths")
    hashes = {k: sha256(data).hexdigest() for k, data in raw.items()}
    verify(canonical(hashes), MANIFEST_SHA, "manifest set")  # before parsing any manifest
    rows = {}
    for key in sorted(packages):
        entry, pkg = packages[key], json.loads(raw[key])
        require(pkg["name"] == key.rsplit("node_modules/", 1)[1]
                and pkg["version"] == entry["version"], "identity")
        hooks = {e: sha256(cmd.encode()).hexdigest()
                 for e, cmd in pkg.get("scripts", {}).items() if e in EVENTS}
        rows[key] = dict(name=pkg["name"], version=entry["version"], installed_version=pkg["version"],
                         bundled=entry.get("inBundle", False), install_flag=entry.get("hasInstallScript", False),
                         manifest_sha256=hashes[key], hooks=hooks)
    return rows


def reconcile(rows, pre, ref):
    verify(canonical(rows), LIFECYCLE_SHA, "probe projection")
    declared = {k for k, row in rows.items() if row["hooks"]}
    flags = {k for k, row in rows.items() if row["install_flag"]}
    install = {k for k in declared if rows[k]["hooks"].keys() - {"prepare"}}
    prepare = {k for k in declared if "prepare" in rows[k]["hooks"]}
    events = Counter(e for row in rows.values() for e in row["hooks"])
    counts = dict(packages=len(rows), declared_paths=len(declared), scripts=events.total(),
                  flags=len(flags), non_prepare=len(install), prepare_only=len(prepare - install),
                  prepare_any=len(prepare))
    require(events == EVENTS and counts == pre["counts"] and len(declared) == ref["hooks"]
            and flags == install | {HNSW} and HNSW in prepare - install, "declarations")
    for key, item in pre["flags"].items():
        require(item["flag"] is rows[key]["install_flag"] is True
                and sorted(item["scripts"]) == sorted(rows[key]["hooks"])
                and item["manifest"] == rows[key]["manifest_sha256"], "flag binding")
    return counts


def check_direct(entry, data):
    require(entry["exists"] is (data is not None), "presence")
    if data is not None:
        verify(data, entry["sha256"], "direct input")
        require(len(data.splitlines()) == entry["lines"], "source lines")
    return {k: v for k, v in entry.items() if k != "hints"}


def main(mode):
    ref = json.loads(pinned(REF, REF_SHA))
    pre = json.loads(pinned(PREFLIGHT, PREFLIGHT_SHA))
    lock = json.loads(pinned(ROOT / ".package-lock.json", ref["lock_sha256"]))
    scope(ref, lock, pre)
    packages = lock["packages"]
    raw = {k: read_input(k, "package.json") for k in packages}
    rows = inventory(packages, raw)
    counts = reconcile(rows, pre, ref)
    direct = {}
    for key, item in pre["flags"].items():
        entry = item["entry"]
        direct[key] = check_direct(entry, read_input(key, entry["path"]))
        if key == GOOGLE:
            direct[key]["role"] = "prepare reference"
        elif key == HNSW:
            direct[key]["role"] = "possible implicit native build"
        elif entry["path"] == "binding.gyp":
            direct[key]["role"] = "install build input"
        else:
            direct[key]["role"] = "postinstall candidate"
    result = dict(mode=mode, counts=counts, events=EVENTS, runtime="NOT_RUN", admission="WITHHELD",
                  preflight_sha256=PREFLIGHT_SHA, reconciliation_sha256=REF_SHA, lock_sha256=pre["lock"],
                  probe_sha256=pre["probe"], manifests_sha256=MANIFEST_SHA, lifecycle_sha256=LIFECYCLE_SHA)
    if mode == "contract":
        result["records"] = [dict(row, key=k, direct=direct.get(k))
                             for k, row in rows.items() if row["hooks"]]
    elif mode == "test":
        rejects("scope", scope, ref, dict(lock, packages=dict(list(packages.items())[1:])), pre)
        rejects("manifest paths", inventory, packages, {**raw, "extra": b""})
        rejects("identity", inventory, {**packages, HNSW: dict(packages[HNSW], version="0")}, raw)
        drift = {**packages, HNSW: dict(packages[HNSW], hasInstallScript=False),
                 "node_modules/ruflo": dict(packages["node_modules/ruflo"], hasInstallScript=True)}
        rejects("install flags", scope, ref, dict(lock, packages=drift), pre)
        hooks = rows[CLI]["hooks"]
        for bad in ({}, {"prepare": hooks["postinstall"]}, {"postinstall": "0" * 64}):
            rejects("digest: probe projection", reconcile, {**rows, CLI: dict(rows[CLI], hooks=bad)}, pre, ref)
        swapped = {**pre["flags"], CLI: pre["flags"][GOOGLE]}
        rejects("flag binding", reconcile, rows, dict(pre, flags=swapped), ref)
        result["rejected"] = ["scope", "extra manifest", "version", "moved flag",
                              "missing hook", "event", "hook hash", "binding"]
    else:
        rejects("digest: manifest set", inventory, packages, {**raw, CLI: b"{"})
        rejects("presence", check_direct, direct[CLI], None)
        rejects("presence", check_direct, direct[GOOGLE], b"")
        rejects("digest: direct input", check_direct, direct[CLI], b"changed")
        for key in ("node_modules/../x", "node_modules/C:/x", "node_modules/x\\y",
                    "node_modules/nul", "node_modules/x.", "//host/share"):
            rejects("unsafe path", location, key, "package.json")
        rejects("unsafe path", location, CLI, "../scripts/postinstall.cjs")
        rejects("redirect", check_component, SimpleNamespace(
            st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT))
        result["rejected"] = ["manifest hash", "missing", "appeared", "changed", "unsafe paths", "reparse"]
    print(json.dumps(dict(result, static="PASS"), sort_keys=True))


if __name__ == "__main__":
    if sys.argv[1:] not in (["test"], ["contract"], ["security"]):
        sys.exit("usage: python -IB tools/audit_ruflo_lifecycle.py test|contract|security")
    try:
        main(sys.argv[1])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit(f"static audit FAIL: {exc}")
