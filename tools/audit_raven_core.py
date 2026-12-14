"""A-01 offline evidence audit. Exit 0 verifies the snapshot, never authorizes execution."""
from collections import Counter, defaultdict, deque
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import tomllib


ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT.parent / "acquisition/review/01"
PACKET = ROOT / "ledger/overseer/packets/A-01/a1/static-closure.json"
REPORT = ROOT.parent / "acquisition/reports/01.md"
MANIFEST = "manifests/e3b0c44298fc/"
PACKET_SHA = "867c382f34c2db998ec934dd723f947a99b59fded37454bb565636e5659809dc"
SCAN_SHA = "f2fd97ce033cf70e0a868139b1b9158f8ce0981cd3f73b9c2d700ce057450a01"
REPORT_SHA = "e7d611d341a338073ef9157274429dadc928f3711c8101589304bfb868b37ad7"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def verified(path, digest):
    require(path.resolve(strict=True) == path and path.is_file(), f"unsafe path {path}")
    data = path.read_bytes()
    require(sha256(data).hexdigest() == digest, f"SHA-256 mismatch {path}")
    return data.decode("utf-8")


def evidence():
    packet = json.loads(verified(PACKET, PACKET_SHA))
    scan = json.loads(verified(REVIEW / "scan.json", SCAN_SHA))
    report = verified(REPORT, REPORT_SHA)
    require(scan["project"] == "Raven" and scan["commit"] == packet["pin"] in report
            and scan["source_receipt_sha256"] == packet["source_receipt"], "source identity")
    require(all(c["exit"] == 0 for c in scan["commands"])
            and scan["commands"][-1]["sha256"] == packet["advisory_bytes"], "scanner receipt")
    matches = json.loads(verified(REVIEW / "advisories.json", packet["advisory_bytes"]))
    require(matches["descriptor"]["db"]["status"]["valid"] is True, "scanner DB status")
    docs = []
    for file, field in (("pyproject.toml", "pyproject_sha256"), ("uv.lock", "lock_sha256")):
        entry, = [i for i in scan["ingested"] if i["path"] == file]
        require(entry["manifest"].replace("\\", "/") == MANIFEST + file
                and entry["sha256"] == packet[field], f"ingestion mismatch {file}")
        docs.append(tomllib.loads(verified(REVIEW / MANIFEST / file, packet[field])))
    return packet, scan, report, matches["matches"], *docs


def release(value):
    # These direct requirements and constraints use only numeric >= and < bounds.
    require(re.fullmatch(r"\d+(\.\d+)*", value), f"unsupported release {value}")
    parts = list(map(int, value.split(".")))
    while parts and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def satisfies(version, spec):
    for bound in spec.split(","):
        match = re.fullmatch(r"(>=|<)(\d+(?:\.\d+)*)", bound)
        require(match, f"unsupported bound {bound}")
        if (release(version) >= release(match[2])) != (match[1] == ">="):
            return False
    return True


def index_lock(packages):
    index = defaultdict(dict)
    for pkg in packages:
        name, version = pkg["name"], pkg["version"]
        require(version not in index[name], f"ambiguous lock {name} {version}")
        index[name][version] = pkg
    return index


def walk(index, root):
    """Walk base and requested extras per version. Keep every marker, never evaluate it."""
    paths, seen, edges = {}, set(), []
    queue = deque([(root, (), (root,))])
    while queue:
        key, extras, path = queue.popleft()
        if (key, extras) in seen:
            continue
        seen.add((key, extras))
        paths.setdefault(key, path)
        pkg = index[key[0]][key[1]]
        for group in ("", *extras):
            deps = pkg["optional-dependencies"][group] if group else pkg.get("dependencies", [])
            for dep in deps:
                name = dep["name"]
                variants = index.get(name, {})
                version = dep.get("version")
                if version is None:
                    require(len(variants) == 1, f"missing or ambiguous link {name}")
                    version = next(iter(variants))
                require(version in variants and ("source" not in dep or
                        dep["source"] == variants[version]["source"]), f"unresolved {name} {version}")
                target = (name, version)
                requested = tuple(dep.get("extra", []))
                if "marker" in dep or group or requested:
                    edges.append((key, target, group, requested, dep.get("marker", "")))
                queue.append((target, requested, path + (target,)))
    del paths[root]
    return paths, edges


def wheels(pkg, row):
    name, version = pkg["name"], pkg["version"]
    files = pkg.get("wheels", [])
    require(pkg["source"] == {"registry": row["registry"]} == {"registry": "https://pypi.org/simple"}
            and files and len(files) == row["wheel_count"] and row["wheel_hashes"] is True
            and pkg.get("sdist", {}).get("hash") == row["sdist_sha256"], f"coverage {name}")
    for item in files:
        url = item["url"]
        filename = url.rsplit("/", 1)[-1].lower().replace("_", "-")
        require(url.startswith("https://files.pythonhosted.org/packages/")
                and filename.startswith(f"{name}-{version}-") and filename.endswith(".whl")
                and item["size"] > 0 and re.fullmatch(r"sha256:[0-9a-f]{64}", item["hash"]),
                f"wheel integrity {name}")
    return len(files)


def contract(packet, doc, lock):
    project = doc["project"]
    index = index_lock(lock["package"])
    root = ("raven", project["version"])
    raven = index[root[0]][root[1]]
    meta = raven["metadata"]
    require(project["name"] == "raven" and project["version"] == packet["project_version"]
            and raven["source"] == {"editable": "."} and doc["build-system"] == packet["build_system"]
            and project["requires-python"] == lock["requires-python"] == packet["requires_python"]
            and len(lock["package"]) == packet["packages_in_lock"], "project/lock mismatch")
    require(not any(packet[k] for k in ("missing_lock_declarations", "additional", "unresolved",
                                        "no_hashed_wheels")), "incomplete packet coverage")
    groups = project["optional-dependencies"]
    require(list(groups) == meta["provides-extras"] == packet["optional_groups"]
            and set(raven["optional-dependencies"]) == {g for g in groups if groups[g]}, "extras")
    direct = {d["name"]: d.get("extra", []) for d in raven["dependencies"]}
    metadata = [d for d in meta["requires-dist"] if "marker" not in d]
    require(len(direct) == len(raven["dependencies"]) == len(metadata) == 41
            and project["dependencies"] == packet["direct_declarations"], "direct coverage")
    declarations = []
    for item in metadata:
        name, extras = item["name"], item.get("extras", [])
        require(direct.get(name) == extras, f"direct extra {name}")
        suffix = "[" + ",".join(extras) + "]" if extras else ""
        declarations.append(name + suffix + item["specifier"])
    require(sorted(declarations) == sorted(project["dependencies"]), "declarations differ")
    constraints = lock["manifest"]["constraints"]
    require(sorted(d["name"] + d["specifier"] for d in constraints)
            == sorted(doc["tool"]["uv"]["constraint-dependencies"]), "constraints differ")
    for item in metadata + constraints:
        variants = index.get(item["name"])
        require(variants and all(satisfies(v, item["specifier"]) for v in variants),
                f"uncovered requirement {item['name']}")
    paths, edges = walk(index, root)
    plugins = set(lock["manifest"]["members"]) - {"raven"}
    require(plugins == {p["name"] for p in lock["package"]
                        if p["source"].get("editable", "").startswith("plugins-dist/")}, "plugins")
    names = {n for n, v in paths}
    require(not plugins & names and set(direct) <= names
            and len(names) == packet["core_union_names"], "core scope")
    rows = {(r["package"], r["version"]): r for r in packet["closure"]}
    require(rows.keys() == paths.keys() and len(rows) == len(packet["closure"]), "closure mismatch")
    total = 0
    for key, path in paths.items():
        require([n for n, v in path] == rows[key]["path"], f"broken path {key}")
        total += wheels(index[key[0]][key[1]], rows[key])
    return index, paths, edges, direct, sorted(plugins), total


def describe(path):
    return " -> ".join(f"{name}=={version}" for name, version in path)


def triage(packet, scan, matches, index, paths, direct):
    require(len(matches) == scan["matches"] == len(packet["advisories"]), "match count")
    counts, clusters = defaultdict(Counter), defaultdict(set)
    fixes, critical = defaultdict(set), defaultdict(set)
    # This snapshot has at most one explicit CVE link per GHSA. Never join on free text.
    for match, row in zip(matches, packet["advisories"], strict=True):
        artifact, vuln = match["artifact"], match["vulnerability"]
        name, version = key = artifact["name"], artifact["version"]
        locations = [loc["path"] for loc in artifact["locations"]]
        if locations == ["/e3b0c44298fc/uv.lock"]:
            require(artifact["type"] == "python" and version in index.get(name, {}),
                    f"unlocked scanner match {key}")
            scope = "direct" if name in direct else "transitive" if key in paths else "other_locked"
        else:
            require(locations == ["/17f29b073143/package-lock.json"] and artifact["type"] == "npm",
                    "unexpected scanner location")
            scope = "outside_uv"
        path = [n for n, v in paths[key]] if key in paths else None
        fix = vuln["fix"]["versions"]
        require(row == dict(package=name, version=version, scope=scope, path=path,
                            id=vuln["id"], severity=vuln["severity"], locations=locations,
                            fix=fix), f"advisory mismatch {key}")
        counts[scope][vuln["severity"]] += 1
        related = match["relatedVulnerabilities"]
        alias = vuln["id"]
        if related:
            require(len(related) == 1 and alias.startswith("GHSA-")
                    and related[0]["id"].startswith("CVE-"), "ambiguous aliases")
            alias = related[0]["id"]
        clusters[scope].add((key, alias))
        if path:
            fixes[key].update(fix or ["no fix listed for " + vuln["id"]])
            if vuln["severity"] == "Critical":
                critical[key].add(alias)
    require(counts == packet["counts"] and sum(counts.values(), Counter()) == scan["severity"],
            "scanner severity totals")
    return counts, clusters, fixes, critical


def blockers(packet, doc, report):
    spec = packet["requires_python"]
    require(not satisfies("3.11.9", spec) and satisfies("3.12.3", spec)
            and "Windows runtime is 3.11.9" in report and "Linux environment has 3.12.3" in report
            and "eleven-package DBOS closure does not cover Raven" in report
            and "no S0-02 runtime admission" in report and packet["status"] == "BLOCKED"
            and packet["failure_class"] == "unsafe installation", "runtime gate")
    for tool in ("toolhive", "srt"):
        require(packet["isolation"][tool]["status"] == "PINNED_NOT_INSTALLED", f"isolation {tool}")
    terms = {t["path"]: t["markers"] for t in packet["terms"]}
    require(terms["LICENSE"] == [doc["project"]["license"]] == ["Apache-2.0"]
            and all(re.fullmatch("[0-9a-f]{64}", t["sha256"]) for t in packet["terms"])
            and packet["source_signature"] in report, "terms or source evidence")
    return terms


def negative_tests(packet, scan, report, matches, doc, lock, index, paths, direct):
    def reject(label, check, *args):
        try:
            check(*args)
        except ValueError:
            print("Rejected", label)
            return
        raise ValueError(f"accepted {label}")

    reject("changed digest", verified, PACKET, "0" * 64)
    reject("malformed constraint", satisfies, "3.12", ">=3.12;unknown")
    reject("missing direct declaration", contract, packet,
           dict(doc, project=dict(doc["project"], dependencies=doc["project"]["dependencies"][1:])),
           lock)
    reject("missing transitive", walk, {k: v for k, v in index.items() if k != "h2"},
           ("raven", doc["project"]["version"]))
    pkg = next(iter(index["pillow"].values()))
    row = next(r for r in packet["closure"] if r["package"] == "pillow")
    reject("missing wheels", wheels, dict(pkg, wheels=[]), row)
    broken = [dict(w, hash="sha256:bad") for w in pkg["wheels"]]
    reject("malformed wheel hash", wheels, dict(pkg, wheels=broken), row)
    reject("missing advisory", triage, packet, scan, matches[1:], index, paths, direct)
    reject("unsupported admission", blockers, dict(packet, status="ADMITTED"), doc, report)
    # Exercise a split absent from today's single-version lock, entirely in memory.
    root = ("raven", doc["project"]["version"])
    deps = [dict(name="dep", version=v, marker=m)
            for v, m in zip(("1", "2"), lock["resolution-markers"][:2], strict=True)]
    graph = {"raven": {root[1]: {"dependencies": deps}}, "dep": {"1": {}, "2": {}}}
    variants, edges = walk(graph, root)
    require(set(variants) == {("dep", "1"), ("dep", "2")}
            and [e[-1] for e in edges] == lock["resolution-markers"][:2], "lost marker split")
    del graph["dep"]["2"]
    reject("missing version", walk, graph, root)


def main(mode):
    packet, scan, report, matches, doc, lock = evidence()
    index, paths, edges, direct, plugins, total = contract(packet, doc, lock)
    print(f"{mode} | Raven {packet['pin']} | {PACKET} | {REVIEW} | {REPORT}")
    print(f"{len(direct)} direct, {len(paths)} core versions, {len(lock['package'])} lock rows, "
          f"{total} SHA-256 wheel records. Runtime and plugins BLOCKED.")
    if mode == "contract":
        print("Matched requirements:", ", ".join(packet["direct_declarations"]))
        print("Excluded optional groups:", ", ".join(packet["optional_groups"]))
        print("Excluded workspace plugins:", ", ".join(plugins))
        print("Marker union only:", lock["resolution-markers"])
        for path in paths.values():
            print(describe(path))
        for src, dst, group, extras, marker in edges:
            print(describe((src, dst)), f"via={group or 'base'} extras={list(extras)}", marker)
        return
    counts, clusters, fixes, critical = triage(packet, scan, matches, index, paths, direct)
    terms = blockers(packet, doc, report)
    if mode == "test":
        negative_tests(packet, scan, report, matches, doc, lock, index, paths, direct)
        return
    print(len(matches), "scanner matches across", len(scan["ingested"]), "manifests.",
          sum(map(len, clusters.values())), "explicit alias clusters. Reachability unknown.")
    for scope, levels in counts.items():
        print(scope, sum(levels.values()), dict(levels), len(clusters[scope]), "clusters")
    core = ("direct", "transitive")
    print("Core:", sum(sum(counts[s].values()) for s in core), "raw,",
          sum(len(clusters[s]) for s in core), "clusters with",
          sum(map(len, critical.values())), "labelled critical by at least one match")
    for key, ids in sorted(critical.items()):
        print(describe(paths[key]), "critical:", sorted(ids))
    for key, hints in sorted(fixes.items()):
        print(describe(paths[key]), "scanner fix metadata:", sorted(hints))
    print("Current lock retains affected versions. Scanner suggestions require re-resolution.")
    print("Terms markers only:", terms, "|", packet["source_signature"])
    print("Dependency and asset terms unresolved. No legal clearance. Exclude AGPL from shipment.")
    print("Python", packet["requires_python"], "excludes Windows 3.11.9.",
          "Linux 3.12.3 meets the floor but its isolated DBOS closure excludes Raven.")
    print("No S0-02 admission.", packet["isolation"])
    print("Raven is editable. Unpinned build requirement:", doc["build-system"]["requires"])
    print("No proof of verified wheel bytes, target ABI/platform coverage or safe resolution.",
          "No installation, source build, plugin activation or execution authorized.")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"test", "contract", "security"}:
        sys.exit("usage: python -IB tools/audit_raven_core.py {test|contract|security}")
    try:
        main(sys.argv[1])
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        sys.exit(f"Audit failed, admission blocked: {exc}")
