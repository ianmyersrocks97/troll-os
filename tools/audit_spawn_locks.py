"""A-02: offline Windows cross-spawn inventory for one pinned snapshot set.

The readers cover the recorded formats only. They report direct lock edges,
not runtime reachability, exploitability, or an install/upgrade simulation.
"""
import hashlib
import json
from pathlib import Path, PureWindowsPath
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
INDEX = "331c104f24f6f6e674db63868632a9b00eafe94bebc49ba432d85acb6c52cf25"
REPORT = "b9990607b710fc5a71ae0d251e3ed1f167f05b95a85c303293e38db679a9f5cf"
PACKET = "ledger/overseer/packets/A-02/a1/windows-advisories.json"
GHSA1, GHSA2, GHSA3 = "GHSA-ghv9-86vm-4v8m", "GHSA-w3gc-668g-rf8f", "GHSA-m6qr-m48x-3xhh"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def parts(name):
    components = name.replace("\\", "/").split("/")
    for part in components:
        require(part and not part.endswith((" ", ".")) and ":" not in part
                and "\0" not in part and not PureWindowsPath(part).is_reserved(), name)
    return components


def pinned(base, name, digest):
    path = base
    for part in parts(name):
        path /= part
        info = path.lstat()
        require(not path.is_symlink() and not getattr(info, "st_file_attributes", 0) & 1024,
                f"link in evidence path: {path}")
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == digest, f"digest mismatch: {name}")
    return data


def evidence():
    index = json.loads(pinned(ROOT.parent, "acquisition/index.json", INDEX))
    require([row["id"] for row in index] == [f"{n:02}" for n in range(1, 25)], "index IDs")
    snapshots = []
    for row in index:
        target = row["id"]
        receipt = json.loads(pinned(ROOT.parent, "acquisition/" + row["receipt"], row["receipt_sha256"]))
        require(all(row[k] == receipt[k] for k in ("id", "project"))
                and receipt["pin"] == receipt.get("commit", row["commit"]) == row["commit"]
                and receipt["source_status"] == row["status"], f"receipt: {target}")
        recorded = {m["path"]: m for m in receipt.get("dependency_manifests", [])}
        require(len(recorded) == row["manifest_count"], f"receipt count: {target}")
        for scan_ref in row["scans"]:
            name = "acquisition/" + scan_ref["path"]
            scan = json.loads(pinned(ROOT.parent, name, scan_ref["sha256"]))
            if "ingested" in scan:
                require(scan["source_receipt_sha256"] == row["receipt_sha256"]
                        and all(row[k] == scan[k] for k in ("project", "commit")), name)
                entries = scan["ingested"]
            else:
                # 12's skipped requirements.dev.txt was copied under a scanner filename.
                # 02 is installed metadata and 21 is a projection, with no source blob.
                entries = [dict(path=k, manifest="manifests/" + k, sha256=v)
                           for k, v in scan["files"].items()]
            for m in entries:
                original = m["path"]
                if target == "12" and "files" in scan:
                    original = "requirements.dev.txt"
                require(parts(m["manifest"])[0] == "manifests", name)
                data = pinned(ROOT.parent, name.rsplit("/", 1)[0] + "/" + m["manifest"], m["sha256"])
                if "ingested" in scan or target == "12":
                    meta = recorded.pop(original)
                    blob = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
                    require(meta["bytes"] == len(data) and meta["git_blob"] == blob, original)
                snapshots.append((row, original, m["sha256"], data))
        require(not recorded, f"unaccounted paths: {target} {list(recorded)}")
    require(len(snapshots) == 773, "snapshot count")
    return snapshots, sum(len(row["scans"]) for row in index)


def affected(version):
    require(re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version), "version")
    v = tuple(map(int, version.split(".")))
    return sorted(key for key, hit in (
        (GHSA1, v < (6, 0, 7) or (7, 0, 0) <= v < (7, 1, 0)),
        (GHSA2, v < (6, 0, 8) or (7, 0, 0) <= v < (7, 1, 1)),
        (GHSA3, v == (6, 0, 6) or (7, 0, 4) <= v < (7, 1, 0)),
    ) if hit)


def npm(text):
    lock = json.loads(text)
    require(lock["lockfileVersion"] == 3 and isinstance(lock["packages"], dict), "npm v3")
    packages = lock["packages"]
    result = {}
    scopes = ("dependencies", "optionalDependencies", "devDependencies", "peerDependencies")
    for key, package in packages.items():
        if ("/" + key).endswith("/node_modules/cross-spawn"):
            line, = [i for i, s in enumerate(text.splitlines(), 1)
                     if s.strip().startswith(json.dumps(key) + ":")]
            result[key] = dict(version=package["version"], line=line, parents=[])
    for key, package in packages.items():
        for scope in scopes:
            deps = package.get(scope, {})
            if "cross-spawn" not in deps:
                continue
            prefix = key
            while True:
                dest = (prefix + "/" if prefix else "") + "node_modules/cross-spawn"
                if dest in result:
                    break
                require(prefix, f"unresolved npm edge: {key}")
                prefix = prefix.rpartition("/node_modules/")[0]
            result[dest]["parents"].append(dict(parent=key, scope=scope, request=deps["cross-spawn"]))
    return result


def pnpm(text):
    require("lockfileVersion: '9.0'" in text and "\nsnapshots:" in text, "pnpm v9")
    versions = {}
    section = parent = ""
    for num, line in enumerate(text.splitlines(), 1):
        if line and not line.startswith(" "):
            section = line
        elif line.startswith("  ") and not line.startswith("   ") and line.endswith(":"):
            parent = line.strip()[:-1].strip("'")
            if section == "packages:" and parent.startswith("cross-spawn@"):
                version = parent.split("@")[1]
                versions[version] = dict(version=version, line=num, parents=[])
        elif line.startswith("      cross-spawn: "):
            require(section == "snapshots:", "pnpm unresolved reference")
            versions[line.split()[1]]["parents"].append(dict(parent=parent, line=num))
    return versions


def yarn(text):
    require("# yarn lockfile v1" in text, "yarn v1")
    versions, selectors, edges = {}, {}, []
    header = ""
    for num, line in enumerate(text.splitlines(), 1):
        if line and not line.startswith(" ") and line.endswith(":"):
            header = line
        elif line.startswith("  version ") and header.startswith("cross-spawn@"):
            versions[header] = dict(version=json.loads(line[10:]), line=num, parents=[])
            for selector in header[:-1].split(", "):
                selectors[selector] = header
        elif line.startswith("    cross-spawn "):
            edges.append((json.loads(line.split(maxsplit=1)[1]), header, num))
    for request, parent, num in edges:
        versions[selectors["cross-spawn@" + request]]["parents"].append(dict(parent=parent, line=num))
    return versions


def bun(text):
    # This pinned Bun v1 file uses trailing commas and one line per package.
    lock = json.loads(re.sub(r",(\s*[}\]])", r"\1", text))
    require(lock["lockfileVersion"] == 1, "bun v1")
    name, version = lock["packages"]["cross-spawn"][0].split("@")
    require(name == "cross-spawn", "bun package")
    parents, location = [], None
    for num, line in enumerate(text.splitlines(), 1):
        if '"cross-spawn": [' in line:
            location = num
        elif '"cross-spawn": ' in line:
            key = line.split('"')[1]
            if key == "cross-spawn":
                require(key in lock["workspaces"][""]["dependencies"], "bun root")
                key = ". (workspace root)"
            else:
                require("cross-spawn" in lock["packages"][key][2]["dependencies"], key)
            parents.append(dict(parent=key, line=num))
    require(location is not None, "missing bun resolution")
    return {version: dict(version=version, line=location, parents=parents)}


READERS = {"package-lock.json": npm, "pnpm-lock.yaml": pnpm, "yarn.lock": yarn, "bun.lock": bun}
LOCKS = set(READERS) | {"npm-shrinkwrap.json", ".package-lock.json", "pnpm-lock.yml",
                       "shrinkwrap.yaml", "bun.lockb", "deno.lock"}


def audit(mode):
    ref = json.loads(pinned(ROOT, PACKET, REPORT))
    snapshots, scans = evidence()
    lock_named = sum("lock" in path.lower() for _, path, _, _ in snapshots)
    require(len(snapshots) == ref["manifest_count"] and lock_named == ref["lock_named_inputs"],
            "manifest coverage")
    expected = {(m["target"], m["path"]): m for m in ref["inputs"]}
    hits, details, count = [], [], 0
    for row, path, digest, data in snapshots:
        name = parts(path)[-1].lower()
        if name not in LOCKS:
            continue
        count += 1
        versions = READERS[name](data.decode("utf-8"))
        for entry in versions.values():
            entry["advisories"] = affected(entry["version"])
            require(entry["parents"], f"missing direct parent: {path}")
        if versions:
            target = row["id"]
            actual = dict(target=target, project=row["project"], commit=row["commit"],
                          path=path, sha256=digest, versions=versions)
            wanted = expected.pop((target, path))
            for entry in wanted["versions"].values():
                entry["advisories"].sort()
            require(actual == wanted, f"reference mismatch: {target} {path}")
            details.append(actual)
            if any(v["advisories"] for v in versions.values()):
                hits.append(target)
    require(not expected and not ref["unresolved"] and len(hits) == ref["matched_files"]
            and sorted(set(hits)) == ref["matched_targets"], "incomplete inventory")
    paths = subprocess.check_output(["git", "--no-optional-locks", "ls-files", "-z"], cwd=ROOT)
    tracked = [p for p in paths.decode("utf-8").split("\0") if p.split("/")[-1].lower() in LOCKS]
    require(not tracked, f"tracked lock requires separate review: {tracked}")
    summary = dict(mode=mode, receipts=24, scans=scans, snapshots=len(snapshots),
                   lock_named_inputs=lock_named, js_locks=count, unresolved=[],
                   with_cross_spawn=len(details), affected_files=len(hits),
                   affected_targets=sorted(set(hits)), tracked_js_locks=tracked, patches=[],
                   scope=ref["scope"], combined_fixes=ref["retained_versions"],
                   limits="Direct lock edges only. Target 02 uses a supplemental cache lock. "
                          "No full source tree or transitive root paths were verified.")
    if mode == "contract":
        summary.update(advisories=ref["advisories"], inputs=details)
    print(json.dumps(summary, sort_keys=True))


def tests():
    for version, matches in (("6.0.5", 2), ("6.0.6", 3), ("6.0.7", 1), ("6.0.8", 0),
                             ("7.0.0", 2), ("7.0.3", 2), ("7.0.4", 3), ("7.0.6", 3),
                             ("7.1.0", 1), ("7.1.1", 0), ("7.1.2", 0)):
        key = "node_modules/cross-spawn"
        lock = {"lockfileVersion": 3, "packages": {key: {"version": version},
                                                 "": {"dependencies": {"cross-spawn": version}}}}
        entry = npm(json.dumps(lock, indent=2))[key]
        require(len(affected(entry["version"])) == matches and len(entry["parents"]) == 1, version)
    for fn, bad in ((npm, "{"), (pnpm, "packages:"), (yarn, "version"), (bun, "{"), (npm, '{"lockfileVersion":3,"packages":[]}'),
                    (affected, "7.1"), (affected, "^7.1.1"), (parts, "../x"),
                    (parts, r"a\..\x"), (parts, "/x"), (parts, "C:/x"), (parts, "x:y")):
        try:
            fn(bad)
        except ValueError:
            continue
        raise ValueError(f"accepted malformed fixture: {bad}")


if __name__ == "__main__":
    if sys.argv[1:] not in (["test"], ["contract"], ["security"]):
        sys.exit("usage: python -IB tools/audit_spawn_locks.py test|contract|security")
    try:
        if sys.argv[1] == "test":
            tests()
        audit(sys.argv[1])
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"inventory failed: {exc}")
