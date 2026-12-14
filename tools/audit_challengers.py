"""Offline decision evidence. A single ID emits the exact static target object on stdout.

The default aggregate is HI-09 only. "all" reconstructs 24 unsigned rows.
"filed" also checks the actual receipts and their static review evidence.
Candidate measurements are absent. The gates below are proposed comparisons only.
"""
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
from types import SimpleNamespace

ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
ACQ = ROOT.parent / "acquisition"
PRIOR = ROOT.parent.parent / "hexgenie-continuation-20261212/reports"
PACKETS = ROOT / "ledger/overseer/packets"
REGISTER = "adcc489f4bf6e97476da7ddf2da544451ca4713e06b3858600b0886db8a79b97"
INDEX = "331c104f24f6f6e674db63868632a9b00eafe94bebc49ba432d85acb6c52cf25"
HX = PACKETS / "HX-NEXT-06/a1"
COVERAGE = "d9bbab693e833f6ddabee1d86cf630e817eb24106f89bd7d5d943eeec94e0252"
FILED = "4ff795b7ac576a2555a101920e6fadb0fdf571470f73e59334389221a3079788"
IDS = [f"{n:02}" for n in range(1, 25)]
UNFILED = {"01", "02", "03", "05", "07", "08", "09", "17", "21", "22"}  # at preflight
INTEGRATIONS = {
    "A-01": "b8585a16a339950d2941b1c47810e4cb9f3521bad25e18db5ad5787337a3a158",
    "A-02": "66b9be597f89b6b7a1f202917bd66c4c683b0083971edf0dbca3f4e369c9db99",
    "A-03": "c576941952bfe2668a27727af100fd39c01742c06ec83fb325d3e41f65dad7eb",
    "A-04": "7e78d58fe18e847c425c65458f9e6087752a7cb2f28f0c1abf96847a98116a61",
    "HI-02-BASE": "c6463481e22bc2447751e7db728e1bf9e267b00ee9b2b33f9de0df04b36392c6",
}
GATE = {
    "01": "If HI-02 leaves a planning gap, replay identical fork/join DAGs under one W05 budget. "
          "Reduce invalid dependency orders to zero with no extra retries, store or self-promotion.",
    "02": "After containment proof, if scoped retrieval misses labelled facts, compare recall@5 on "
          "identical synthetic namespaces across restart. Require a gain, zero cross-scope results "
          "and zero writes outside the fixture. No live memory.",
    "03": "If HI-02 loses a parked delegation, interrupt both sides of handoff on the same W06 lease. "
          "Recover more delegated jobs with one effect per job and no second ledger or parent retry.",
    "05": "If context loss causes a wrong next step, replay identical interrupted W05 tasks against "
          "DBOS. Improve independent S0-04 completion with zero repeated accepted steps, one receipt "
          "and no budget reset. Retain the surviving-supervisor control.",
    "07": "If W08 research misses required citations, compare the same isolated S0-04 source bundle. "
          "Increase independently verified citation recall with zero false citations or external calls.",
    "08": "Resolve MIT vs NOASSERTION first. If a W11 specialist drops a required action on restart, "
          "recover more exact actions on the same S0-04 fixture with zero auto-promotions or memory writes.",
    "09": "If a parallel W11 change loses a patch, replay identical disjoint edits in disposable "
          "worktrees. Increase independently accepted S0-04 patches with zero conflicts or self-review.",
    "17": "Verify open-edition terms and sandbox ownership first. If W09 misses an isolated repair, "
          "pass more of the same S0-04 repairs with zero out-of-scope writes and exact artifact provenance.",
    "21": "If a W11 recipe fails a contrasting pair, compare fixed variants on the same offline W25 "
          "pairs. Improve blind pair accuracy with zero sandbox exceptions or network access.",
    "22": "If W11 cannot express a required skill, compare static bundles on identical W25 cases. "
          "Cover more cases passing capcontract with zero invalid grants, execution or publication.",
    "04": "If an adapter cannot normalize cancellation, replay the direct start/cancel/finish fixture. "
          "Compare cancel-to-receipt time and require one cancelled receipt, no duplicate effects.",
    "06": "If an approved task or usage field is absent from HIVE, compare identical missing/partial "
          "records. Require more correct fields, zero invented costs, writes or scheduler calls.",
    "10": "If a required local channel drops a routed event, replay duplicates and malformed envelopes "
          "against the gateway mock. Reduce loss to zero with no duplicate delivery or external traffic.",
    "11": "If DBOS resume loses workspace state, interrupt after each checkpoint. Restore all file "
          "hashes and replay fewer completed steps under existing grants, without a second ACP bridge.",
    "12": "Resolve NOASSERTION and prove containment first. If a permitted synthetic browser task "
          "fails, compare exact artifact hashes on identical pages. Improve matches with zero shell or network escapes.",
    "13": "If a typed handoff is rejected or malformed data passes, replay the same valid and invalid "
          "work orders. Reduce misclassifications to zero without adding a durable engine.",
    "14": "If DBOS repeats an inner branch after cancellation, interrupt both sides of a fork/join. "
          "Reduce replayed nodes while retaining one join receipt and one ledger.",
    "15": "If approved offline retrieval fixtures miss required facts, compare recall@5 on the same "
          "labelled corpus. Require higher recall and zero cross-user results. Keep HI-03 on hold, no live store.",
    "16": "If the runner loses an accepted edit on restart, resume a fixed interrupted patch sequence. "
          "Recover more expected file hashes with zero stale edits, live retrieval or new memory service.",
    "18": "If a required local tool chain cannot be composed, replay valid chains and denied-tool variants. "
          "Accept more valid chains while rejecting every denied variant without hosted calls.",
    "19": "If dispatch loses session or tool identity, interleave two fake-provider sessions with reused "
          "tool names. Reduce mismatched handoffs to zero with no external tracing, keys or cloud calls.",
    "20": "If W11 cannot express a required role split, replay the same scoped recipe and rubric. "
          "Cover more required roles with zero self-reviews, duplicate assignments or hosted calls.",
    "23": "If DBOS loses a callback after approval, inject restarts before and after acknowledgement. "
          "Reduce lost callbacks to zero with one approved effect per request and no Temporal server.",
    "24": "Archive only. Zero install, launch or pilot eligibility. Route any coding-flow comparison "
          "to Gas City under HI-04.",
}


def require(ok, where):
    if not ok:
        raise ValueError(where)


def unique(items):
    result = dict(items)
    require(len(result) == len(items), "duplicate key")
    return result


def parse(text):
    return json.loads(text, object_pairs_hook=unique)


def checked_stat(path):
    # Filenames are constructed locally. Reject links, junctions and non-files before opening.
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        linked = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        require(not stat.S_ISLNK(info.st_mode) and not linked, f"linked path: {part}")
    return info


def read(path):
    info = checked_stat(path)
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 1_000_000, path)
    with path.open("rb") as stream:
        require(os.path.samestat(info, os.fstat(stream.fileno())), f"changed file: {path}")
        raw = stream.read(info.st_size + 1)
    require(len(raw) == info.st_size and os.path.samestat(info, path.lstat()), f"changed input: {path}")
    return raw


def pinned(evidence, path, digest):
    raw = read(path)
    require(hashlib.sha256(raw).hexdigest() == digest, f"changed evidence: {path}")
    evidence[path.as_posix()] = digest
    text = raw.decode("utf-8-sig")
    return parse(text) if path.suffix in (".json", ".log") else text


def integration(evidence, name):
    x = pinned(evidence, PACKETS / name / "a1/integration.json", INTEGRATIONS[name])
    require(x["id"] == name and all(x["after"][m]["exit"] == 0 for m in ("test", "contract", "security")),
            f"{name} audit")
    return x


def register(evidence):
    rows = pinned(evidence, PACKETS / "HI-09/a1/challengers.json", REGISTER)
    index = pinned(evidence, ACQ / "index.json", INDEX)
    owners = pinned(evidence, PACKETS / "HI-00/a1/current-owners.json",
                    "5f2137539894f1a7625abb9ddd0c1da532f25881bfe2ea0474a248eae82dfa49")
    admission = pinned(evidence, PACKETS / "HX-NEXT-06/a1/admission.json",
                       "1679ac7c69e89837aaa4aea649fbae3aa2982b5c7493fad6c82c3fa2c33d7d7f")
    prior = pinned(evidence, PRIOR / "HARNESS_OWNERSHIP_MAP.md",
                   "4a4fd266f9b2c7713158f6b9529f47246a4abaa9bd5e3d99d58ceb3dacd000aa")
    # Keep supplementary checks out of the 14 existing evidence maps.
    extra = {}
    coverage = pinned(extra, HX / "s9-target-coverage.json", COVERAGE)
    checks = coverage["source_checks"]
    windows = pinned(extra, HX / "s9-windows-advisories.json",
                     "50dcffc08b3ec8e6e8149b6934f9286af10916b431b4ff3973a81f48111e559d")
    snapshot = windows["snapshot_check"]
    require(snapshot["sha256"] == integration(extra, "A-02")["after"]["contract"]["sha256"]
            and snapshot["affected_targets"] == [r["id"] for r in rows["rows"] if r["cross_spawn_affected"]]
            and snapshot["snapshots"] == sum(r["scan_files"] for r in rows["rows"]) == 773,
            "cross-spawn inventory")
    require([r["id"] for r in rows["rows"]] == IDS == [r["id"] for r in index] == list(checks)
            and GATE.keys() == set(IDS) == owners["owner_map"].keys() == admission["records"].keys()
            and {k for k in IDS if checks[k]["target_sha256"] is None} == UNFILED
            and coverage["contract"].keys() == GATE.keys() - UNFILED, "coverage")
    require(rows["source_index"] == coverage["index_sha256"] == admission["checksums"]["index"] == INDEX
            and admission["checksums"]["challengers"] == REGISTER, "register linkage")
    require({r["id"] for r in rows["rows"] if r["lane"] == "HI-09"}
            == GATE.keys() - UNFILED - {"04", "06"}, "lane coverage")
    result = {}
    for r, ix in zip(rows["rows"], index):
        k = r["id"]
        a, c = admission["records"][k], checks[k]
        require(r["owner"] == owners["owner_map"][k] == a["owner"]
                and all(name in owners["capability_sources"] for name in r["owner"])
                and r["lane"] == a["lane"] == c["lane"]
                and r["disposition"] == a["disposition"] == c["state_at_inventory"]
                and (a["disposition"] == "ARCHIVE") == (k == "24")
                and r["admission"] == a["admission"] == "No new runtime admission"
                and r["runtime_check"] == a["runtime"] == "NOT_RUN"
                and r["tested_fallback"] is False, f"{k} ownership or runtime")
        line, = [s for s in prior.splitlines() if s.startswith(f"| {k} |")]
        result[k] = r, ix, a, line.split(" | ")[1:5], c, windows["current_ruflo"]
    return result, coverage, extra


def incumbent(k, r, evidence):
    if k == "04":
        p = pinned(evidence, PACKETS / "HI-01/a1/pilot.json",
                   "89cf0e7b21d468a2a2f2275c90f12479e7390aa26b02775180acaa5dc03fbac4")
        require(p["disposition"] == "KEEP_INCUMBENT" and p["adoption"] is False
                and r["pin"] in p["unadmitted"] and p["evidence"]["events"][-1]["state"] == "CANCELLED"
                and all(t["exit"] == 0 for stage in ("before", "after") for t in p[stage].values()),
                "HI-01 pilot")
        return (f"Direct runner synthetic cancel-to-receipt {p['evidence']['cancel_to_receipt_seconds']} s. "
                "No Omnigent comparison or production change.")
    if k == "06":
        review = pinned(evidence, PACKETS / "HI-07/a1/review.md",
                        "d76f82ff7caf729d917207639ec2cc1f0293ebfe20a2c125a70ca53c4ca4232d")
        check = pinned(evidence, PACKETS / "HI-07/a1/before-contract.log",
                       "610c3384117c124ddb0545f33161ca4e97e1334ed397b862bbd8513fa7e06eff")
        require(review.startswith("ACCEPT\n") and check["decision"] == "reuse HIVE summary, skip Paperclip",
                "HI-07 review")
        return "Reuse HIVE summary, skip Paperclip. Static and synthetic projection only, no live parity claim."
    return "Archive only by source order." if k == "24" else "No measured unmet requirement in reviewed evidence."


def check_scans(k, ix, src, count, evidence):
    # Construct every allowed path here. Supplemental scans have no commit/receipt fields.
    paths = [] if k == "02" else [f"review/{k}/scan.json"]
    if k in {"02", "12", "21"}:
        paths.append(f"review/{k}-supplement/scan.json")
    require([s["path"] for s in ix["scans"]] == paths, f"{k} scan paths")
    manifests = {d["path"]: d for d in src.get("dependency_manifests", [])}
    require(len(manifests) == ix["manifest_count"], f"{k} manifest count")
    packages = matches = files = 0
    for spec, path in zip(ix["scans"], paths):
        scan = pinned(evidence, ACQ / path, spec["sha256"])
        require(scan["scope"] == spec["scope"] and all(cmd["exit"] == 0 for cmd in scan["commands"])
                and sum(scan["severity"].values()) == scan["matches"], f"{k} scan scope or result")
        if "-supplement" in path:
            expected = {"02": {"package.json", "package-lock.json"},
                        "12": {"requirements.txt"}, "21": {"requirements.txt"}}
            require(scan["files"].keys() == expected[k], f"{k} supplementary scope")
            if k == "12":
                require(scan["files"]["requirements.txt"] == manifests["requirements.dev.txt"]["sha256"],
                        "development projection")
            files += len(scan["files"])
        else:
            inputs = scan["ingested"]
            skipped = ["requirements.dev.txt"] if k == "12" else []
            require(scan["project"] == ix["project"] and scan["commit"] == ix["commit"]
                    and scan["source_receipt_sha256"] == ix["receipt_sha256"]
                    and scan["skipped"] == skipped
                    and sorted([m["path"] for m in inputs] + skipped) == sorted(manifests)
                    and all(manifests[m["path"]].get("sha256", m["sha256"]) == m["sha256"]
                            for m in inputs), f"{k} manifest provenance")
            files += len(inputs)
        packages += scan["packages"]
        matches += scan["matches"]
    require((files, packages, matches) == (count, ix["packages"], ix["matches"]), f"{k} scan totals")


def baseline(k, ix, current, evidence):
    if k == "01":
        integration(evidence, "A-01")
        return ("41 core declarations matched the lock. Windows 3.11.9 is below the floor. "
                "Linux 3.12.3 lacks admitted Raven wheels. No measured planning gap.")
    if k == "02":
        local = pinned(evidence, HX / "ruflo-3.88-reconciliation-s8.json",
                       "d01e9fd68631f7341b2e899577efebbadef85b6165512a47512723e7f651abb7")
        peers = pinned(evidence, HX / "s9-optional-peers.json",
                       "ed8d144c933912dac60957703d13cacb00893f0120d4adc7050a0ac7503c22d9")
        integration(evidence, "A-03")
        integration(evidence, "A-04")
        require(current["version"] == "3.88.0" and current["lock_sha256"] == local["lock_sha256"] == peers["lock"]
                and current["runtime"] == local["runtime"] == peers["runtime"] == "NOT_RUN"
                and current["admission"] == peers["admission"] == "WITHHELD"
                and local["summary"]["manifest_match"] == 621 and len(local["no_terms"]) == 5
                and local["hooks"] == 61 and len(peers["observed_mismatches"]) == 3, "installed observations")
        return ("Historical 3.87.0 identification only, no checkout. The earlier retry stop is historical. "
                "Separate local 3.88.0 evidence leaves native provenance, terms, lifecycle, optional "
                "dependencies and isolation unresolved. Keep the installation unchanged.")
    if k == "05":
        lh = pinned(evidence, HX / "s9-longhorizon.json",
                    "edd900b339e86b0bdff076761622d29f47ebf393e20b0c04a3747815082d2b4b")
        dbos = integration(evidence, "HI-02-BASE")
        obs = pinned(evidence, PACKETS / "HI-02-BASE/a1/observations.json",
                     "eaa6dfdf4aaa6b6b3ad4a2863223dd85727a98d95dee8a97f06db6929b6f5579")
        mapped = list(lh["manifest_map"].values())
        require(lh["source_receipt"] == ix["receipt_sha256"] and lh["revision"] == ix["commit"]
                and lh["scan_sha"] == ix["scans"][0]["sha256"] and lh["runtime"] == "NOT_RUN"
                and lh["admission"] == "WITHHELD" and len(mapped) == ix["manifest_count"]
                and [(m["packages"], m["matches"]) for m in mapped if m["path"] == "pyproject.toml"] == [(0, 0)]
                and sum(m["packages"] for m in mapped) == ix["packages"]
                and sum(m["matches"] for m in mapped if m["path"].startswith("eval/")) == ix["matches"],
                "LongHorizon scope")
        for mode, contexts in (("contract", 1), ("test", 2)):
            t = obs["trials"]["after"][mode]
            require(obs["head"] == dbos["commit"] and t["sha256"] == dbos["after"][mode]["sha256"]
                    and t["contexts"] == contexts and t["prefix_repeated"] == 0
                    and t["receipts"] == 1 and t["replay_unchanged"] is True, "DBOS control")
        return ("Windows DBOS worker crash with surviving supervisor: two contexts, zero accepted steps "
                "repeated, one receipt. No candidate fallback measurement. All 504 matches are evaluation "
                "dependencies. Main pyproject attributed zero packages. Root build and extras unresolved.")
    return "No measured unmet requirement in reviewed evidence."


def decision(k, data, evidence):
    r, ix, a, (link, owner, use, keep), c, current = data
    stem = "10-tree" if k == "10" else k
    receipt = ACQ / "receipts" / f"{stem}.json"
    report = ACQ / "reports" / f"{k}.md"
    require(ix["receipt"] == r["receipt"] == a["receipt"] == str(receipt.relative_to(ACQ))
            and ix["receipt_sha256"] == r["receipt_sha256"] == a["sha256"] == c["source_record"]
            and a["report"] == str(report) and c["report"] == a["report_sha256"], f"{k} evidence links")
    src = pinned(evidence, receipt, a["sha256"])
    summary = pinned(evidence, report, a["report_sha256"])
    recipe = pinned(evidence, ACQ / "recipes" / f"{k}.md", c["recipe"])
    require(src["id"] == ix["id"] == r["id"] == k
            and src["project"] == ix["project"] == r["name"] == a["project"] == c["project"]
            and src["pin"] == ix["commit"] == r["pin"] == a["commit"] == c["source"]
            and src["source_status"] == ix["status"] == r["source_status"]
            and src["ref"] == ix["ref"] == c["ref"] and ix["bytes"] == r["hardware_bytes"]
            and src["url"] == src["upstream"] + ".git"
            and f"Source transfer used {ix['bytes']:,} bytes" in summary
            and link == f"[{r['name']}]({src['upstream']})" and owner.split(", ") == r["owner"] == a["owner"]
            and keep == "KEEP_INCUMBENT" and use.startswith(r["fit"] + ". ")
            and ix["fit"] == r["fit"] and r["fit"] in summary and r["fit"] in recipe
            and r["pin"] in summary and ix["next"] in recipe, f"{k} provenance")
    if k == "02":
        require(ix["status"] == "REUSE_INSTALLED" and ix["ref"] == "v3.87.0" and ix["bytes"] == 0
                and r["local_source"] == "incumbent identified by eight prior file hashes"
                and not {"commit", "source_path", "tree_sha256", "terms", "license_status"} & src.keys(),
                "installed reference only")
    else:
        require(src["fsck"] == "PASS" and src["commit"] == src["pin"]
                and src["source_status"] == "SOURCE_ACQUIRED"
                and src["source_path"] == r["local_source"] == str(ACQ / "sources" / k)
                and src["bytes"] == ix["bytes"] and src["license_status"] == a["terms_status"]
                and src["tree_sha256"],
                f"{k} acquired source")
    require(a["terms_status"] == "REVIEW_REQUIRED"
            and src["license_lead"] == a["source_terms"] and src["api_license"] == a["api_terms"]
            and c["terms"] == [a["source_terms"], a["api_terms"]]
            and a["terms"] == a["api_terms"] == r["license_lead"] == ix["license_lead"]
            and [t["path"] for t in src.get("terms", [])] == r["term_files"]
            and len(r["term_files"]) == ix["license_files"] and len(ix["scans"]) == c["scans"]
            and ix["matches"] == a["matches"] == r["advisory_matches"] == c["advisory_matches"],
            f"{k} terms and dependencies")
    check_scans(k, ix, src, r["scan_files"], evidence if k in UNFILED else {})
    archive = k == "24"
    require(src["archive_only"] is archive and src["runtime_status"] == "RUNTIME_DEFERRED"
            and ix["runtime"] == ("ARCHIVE_ONLY" if archive else "BLOCKED")
            and r["disposition"] == a["disposition"] == c["state_at_inventory"]
            and r["rollback"] == src["rollback"] == a["fallback"]
            and r["reason"] == a["reason"] and src["spending_usd"] == 0, f"{k} disposition")
    return dict(id=k, name=r["name"], lane=r["lane"], upstream=src["url"], ref=ix["ref"],
                pin=r["pin"], local_source=r["local_source"], tree_sha256=src.get("tree_sha256"),
                owner=r["owner"], capability=use, source_terms=a["source_terms"], api_terms=a["api_terms"],
                terms_status=a["terms_status"], term_files=r["term_files"], manifests=ix["manifest_count"],
                advisory_matches=ix["matches"], cross_spawn_affected=r["cross_spawn_affected"],
                closure=a["closure"], admission=a["admission"], runtime=a["runtime"], eligible=False,
                disposition=a["disposition"], incumbent_decision=keep, reason=a["reason"],
                baseline=baseline(k, ix, current, evidence) if k in UNFILED else incumbent(k, r, evidence),
                gate=GATE[k], fallback=a["fallback"],
                pilot_gate=("Archive only" if archive else
                            "Require a measured gap, reviewed terms and dependency pins, then a bounded "
                            "synthetic comparison with egress denied and no credentials. Verify recovery "
                            "and fallback before independent review. No incumbent replacement."),
                tested_fallback=r["tested_fallback"], evidence=evidence)


def verify(text, expected):
    verify_object(parse(text), expected)


def verify_object(actual, expected):
    # Canonical JSON distinguishes false from 0 and integers from floats.
    require(json.dumps(actual, sort_keys=True, allow_nan=False) == json.dumps(expected, sort_keys=True),
            f"{expected['id']} target mismatch")


def target(k, name):
    allowed = f"receipts/targets/TGT-{k}.json"
    require(k in GATE and name == allowed, "unexpected target path")
    return ROOT / allowed


def check_all(rows, data, coverage):
    require([row["id"] for row in rows] == IDS, "missing, duplicate or unordered ID")
    scans = []
    for row in rows:
        k = row["id"]
        ix = data[k][1]
        require(row["pin"] == ix["commit"] and row["name"] == ix["project"]
                and row["evidence"].get((ACQ / ix["receipt"]).as_posix()) == ix["receipt_sha256"]
                and row["advisory_matches"] == ix["matches"], f"{k} substituted source")
        scans.extend(s["path"] for s in ix["scans"])
    require(len(scans) == len(set(scans)) == coverage["scans"] == 26
            and sum(d[1]["packages"] for d in data.values()) == 22329
            and sum(r["advisory_matches"] for r in rows) == coverage["matches"] == 3624, "aggregate totals")


def roster(names):
    # Exact spelling even on Windows. Stop on the first extra or duplicate entry.
    missing = {f"TGT-{k}.json" for k in IDS}
    for name in names:
        require(name in missing, "unexpected target entry")
        missing.remove(name)
    require(not missing, "missing target")


def stdout_digest(value):
    # Preflight captured compact Windows stdout, including the final CRLF.
    raw = (json.dumps(value, separators=(",", ":")) + "\r\n").encode()
    return hashlib.sha256(raw).hexdigest()


def storage(index):
    require([ix["id"] for ix in index] == IDS, "source count or order")
    require(all(type(ix[field]) is int for ix in index
                for field in ("bytes", "manifest_count", "license_files")),
            "source metadata type")
    stores = [ix for ix in index if ix["status"] == "SOURCE_ACQUIRED"]
    size = sum(ix["bytes"] for ix in stores)
    require(len(stores) == 23 and size == 1_261_031_516
            and index[1]["status"] == "REUSE_INSTALLED" and index[1]["bytes"] == 0,
            "source storage")
    require(sum(ix["manifest_count"] for ix in index) == 770
            and sum(ix["license_files"] for ix in index) == 381, "source metadata")
    return dict(sources=len(index), object_stores=len(stores), source_bytes=size)


def check_filed(rows, data, security):
    directory = ROOT / "receipts/targets"
    info = checked_stat(directory)
    require(stat.S_ISDIR(info.st_mode), "target directory")
    with os.scandir(directory) as entries:
        roster(entry.name for entry in entries)
    snapshot = pinned({}, HX / "s9-decisions.json", FILED)
    records = snapshot["records"]
    require([d["id"] for d in records] == IDS and stdout_digest(rows) == snapshot["a05"], "review coverage")
    index = [data[k][1] for k in IDS]
    totals = storage(index)
    outcomes = []
    for row, d in zip(rows, records):
        k = row["id"]
        path = target(k, d["receipt"])
        task = f"TGT-{k}"
        attempt = 2 if k == "10" else 1
        packet = PACKETS / task / f"a{attempt}"
        require(d["task"] == task and d["attempt"] == attempt
                and d["packet"] == (packet / "integration.json").relative_to(ROOT).as_posix()
                and d["review"] == (packet / "review.md").relative_to(ROOT).as_posix()
                and d["disposition"] == row["disposition"] and d["reason"] == row["reason"],
                f"{k} decision linkage")
        review = pinned({}, packet / "review.md", d["review_sha256"])
        checks = pinned({}, packet / "integration.json", d["evidence_sha256"])
        require(review.startswith("ACCEPT\n") and d["built"] in review and checks["id"] == task
                and checks["built_commit"] == d["built"] and checks["commit"] == d["merged"]
                and all(checks["after"][m]["exit"] == 0 for m in ("test", "contract", "security")),
                f"{k} static review")
        verify_object(pinned({}, path, d["receipt_sha256"]), row)
        require(row["eligible"] is False and row["runtime"] == "NOT_RUN"
                and row["tested_fallback"] is False and row["incumbent_decision"] == "KEEP_INCUMBENT",
                f"{k} activation")
        outcomes.append(dict(id=k, receipt=d["receipt"], pin=row["pin"], disposition=row["disposition"],
                             admission=row["admission"], development_integration="WITHHELD",
                             incumbent_decision=row["incumbent_decision"], runtime=row["runtime"]))
    require(os.path.samestat(info, checked_stat(directory)), "changed target directory")
    if security:
        filed_controls(index)
    return dict(**totals, filed=len(outcomes), counts=snapshot["counts"], eligible=0,
                integrated_dev=0, activated=0, decisions=outcomes)


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise ValueError(f"accepted invalid {fn.__name__} input")


def filed_controls(index):
    names = [f"TGT-{k}.json" for k in IDS]
    for bad in (names[1:], [names[1], *names[1:]], [*names, "TGT-25.json"],
                ["tgt-01.json", *names[1:]], ["../TGT-01.json", *names[1:]]):
        reject(roster, bad)
    reject(storage, index[1:])
    reject(storage, [index[0], dict(index[1], bytes=False), *index[2:]])
    first = index[0]
    for change in (dict(status="REUSE_INSTALLED"), dict(bytes=first["bytes"] + 1),
                   dict(license_files=first["license_files"] + 1), dict(manifest_count=0)):
        reject(storage, [dict(first, **change), *index[1:]])
    for mode, links, attrs in ((stat.S_IFLNK, 1, 0), (stat.S_IFREG, 2, 0),
                               (stat.S_IFDIR, 1, stat.FILE_ATTRIBUTE_REPARSE_POINT)):
        info = SimpleNamespace(st_mode=mode, st_nlink=links, st_file_attributes=attrs)
        reject(read, SimpleNamespace(parents=(), lstat=lambda: info))


def controls(row, data):
    k = row["id"]
    r, ix, *rest = data
    for changed in (dict(r, pin="0" * 40), dict(r, owner=[]), dict(r, rollback="activate"),
                    dict(r, license_lead="cleared"), dict(r, scan_files=0),
                    dict(r, hardware_bytes=r["hardware_bytes"] + 1), dict(r, source_status="ADMITTED"),
                    dict(r, disposition="DEFERRED" if k == "24" else "ARCHIVE")):
        reject(decision, k, (changed, ix, *rest), {})
    scan, *tail = ix["scans"]
    for scans in (tail, [scan, *ix["scans"]], [dict(scan, scope="complete"), *tail],
                  [dict(scan, sha256="0" * 64), *tail], [dict(scan, path="../scan.json"), *tail]):
        reject(decision, k, (r, dict(ix, scans=scans), *rest), {})
    reject(decision, k, (r, dict(ix, packages=ix["packages"] + 1), *rest), {})
    bad = [dict(row, **{field: None if value is not None else "invented"}) for field, value in row.items()]
    bad += [dict(row, eligible=0), dict(row, eligible=True), dict(row, launch=True),
            dict(row, disposition="INTEGRATED_DEV"), dict(row, evidence={}), dict(row, owner=[]),
            dict(row, runtime="PASS"), dict(row, tested_fallback=True), dict(row, invoked="fixture"),
            dict(row, pin="0" * 40), dict(row, source_terms="cleared"), dict(row, admission="allowed"),
            dict(row, evidence=dict(row["evidence"], substituted="0" * 64))]
    for text in [json.dumps(v) for v in bad] + ['{}', '{', '{"id":0,' + json.dumps(row)[1:]]:
        reject(verify, text, row)
    for name in ("../targets", "receipts/targets/TGT-00.json", str(ROOT / "targets"),
                 f"receipts/targets/../targets/TGT-{k}.json", f"receipts/targets/TGT-{k}.json:stream",
                 f"receipts/targets/TGT-{'02' if k == '01' else '01'}.json"):
        reject(target, k, name)


def main(args):
    require(Path.cwd() == ROOT and Path(__file__) == ROOT / "tools/audit_challengers.py", "checkout")
    require(1 <= len(args) <= 3 and args[0] in ("test", "contract", "security")
            and (len(args) == 1 or args[1] in GATE or args[1:] in (["all"], ["filed"])),
            "expected test|contract|security [all|filed|ID [target]]")
    path = target(args[1], args[2]) if len(args) == 3 else None
    evidence = {}
    data, coverage, extra = register(evidence)
    legacy = len(args) == 1
    filed = args[1:] == ["filed"]
    aggregate = filed or args[1:] == ["all"]
    if legacy:
        ids = [k for k in data if data[k][0]["lane"] == "HI-09"]
    else:
        ids = IDS if aggregate else [args[1]]
    result = []
    for k in ids:
        row = decision(k, data[k], evidence | extra if k in UNFILED else evidence.copy())
        if k not in UNFILED:
            require(stdout_digest(row) == coverage["contract"][k]["stdout_sha256"],
                    f"{k} historical contract drift")
        verify(read(path).decode("utf-8-sig") if path else json.dumps(row), row)
        if args[0] == "security":
            controls(row, data[k])
        result.append(row)
    if aggregate:
        check_all(result, data, coverage)
        if args[0] == "security":
            reject(check_all, result[1:], data, coverage)
            reject(check_all, [result[1], *result[1:]], data, coverage)
            reject(check_all, [dict(result[1], id="01"), *result[1:]], data, coverage)
    if filed:
        result = check_filed(result, data, args[0] == "security")
    if legacy and args[0] != "contract":
        fields = ("id", "name", "disposition", "eligible", "reason", "gate")
        result = [{name: row[name] for name in fields} for row in result]
    print(json.dumps(result if legacy or aggregate else result[0], separators=(",", ":")))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (ValueError, OSError, KeyError, TypeError, RecursionError) as exc:
        sys.exit(f"challenger audit failed: {exc}")
