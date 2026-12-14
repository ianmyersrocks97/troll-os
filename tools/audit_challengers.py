"""Offline decision evidence. A single ID emits the exact static target object on stdout.

The aggregate is scoped to HI-09. 04 and 06 are read-only views of their own lanes.
Candidate measurements are absent. The gates below are proposed comparisons only.
"""
import hashlib
import json
from pathlib import Path
import stat
import sys

ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
ACQ = ROOT.parent / "acquisition"
PRIOR = ROOT.parent.parent / "hexgenie-continuation-20261212/reports"
PACKETS = ROOT / "ledger/overseer/packets"
REGISTER = "adcc489f4bf6e97476da7ddf2da544451ca4713e06b3858600b0886db8a79b97"
INDEX = "331c104f24f6f6e674db63868632a9b00eafe94bebc49ba432d85acb6c52cf25"
RECIPE = {
    "04": "1ae5cac9adee90760200532a6487a623cee75930ac90151eec924db50c39c4bb",
    "06": "bbd37c8913afa6bd7306d9f6420e8b481883f59829a0f8fffbcf3a56537644eb",
    "10": "b40e59af49b5752487235c39e2cb5a5db53a9163399abea5025c70fd047ba18f",
    "11": "dde3ac207f49820ab449acec9255ad164e452da4f4206f60f06d98cdd46d4687",
    "12": "aee0645fa8bffeb9390571c7dee77acbd1b49c282951e404be3f4c32da15c4ef",
    "13": "9f6de964bd77b1eba633cb54f7c80b6f285c8b460c3be9b62fb07249571ad8f8",
    "14": "6f0316e965e796adc8f005357ce679831c63d3f6f6efa6f96bb42ffa3f214be5",
    "15": "26515117abc599ee1436f7990d51c4546a2a7a9c42959f6dc0b0bae6de2d8286",
    "16": "9034c709dc47c3369ddedc872a4ffa9fd8c4d14711d606091721127b110133e0",
    "18": "749dcffbcafc5055eb727c786b487ff725dc2a6b963df397017875075e4c87bb",
    "19": "195fe4215b23a2b856cd3365b28b701d3c29e52f66bcd4e42744723391bfc7f2",
    "20": "52cfb3fbfc8e3ff12f05368cc8bead9ff16759422d713fcc2e92158886d3abe1",
    "23": "6f1a02e5afe49ee35fba04bec82b61603a3ba9c3ad0ef994911bdee0858e4d98",
    "24": "b4a41303f1c0b96016c8a2909568be6daeb5318e227d178635fa4e073893e884",
}
GATE = {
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


def read(path):
    # Filenames are constructed locally. Reject links, junctions and non-files before opening.
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        linked = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        require(not stat.S_ISLNK(info.st_mode) and not linked, f"linked path: {part}")
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 1_000_000, path)
    return path.read_bytes()


def pinned(evidence, path, digest):
    raw = read(path)
    require(hashlib.sha256(raw).hexdigest() == digest, f"changed evidence: {path}")
    evidence[path.as_posix()] = digest
    text = raw.decode("utf-8-sig")
    return parse(text) if path.suffix in (".json", ".log") else text


def register(evidence):
    rows = pinned(evidence, PACKETS / "HI-09/a1/challengers.json", REGISTER)
    index = pinned(evidence, ACQ / "index.json", INDEX)
    owners = pinned(evidence, PACKETS / "HI-00/a1/current-owners.json",
                    "5f2137539894f1a7625abb9ddd0c1da532f25881bfe2ea0474a248eae82dfa49")
    admission = pinned(evidence, PACKETS / "HX-NEXT-06/a1/admission.json",
                       "1679ac7c69e89837aaa4aea649fbae3aa2982b5c7493fad6c82c3fa2c33d7d7f")
    prior = pinned(evidence, PRIOR / "HARNESS_OWNERSHIP_MAP.md",
                   "4a4fd266f9b2c7713158f6b9529f47246a4abaa9bd5e3d99d58ceb3dacd000aa")
    ids = [f"{n:02}" for n in range(1, 25)]
    require([r["id"] for r in rows["rows"]] == ids == [r["id"] for r in index]
            and set(ids) == set(owners["owner_map"]) == set(admission["records"]), "coverage")
    require(rows["source_index"] == admission["checksums"]["index"] == INDEX
            and admission["checksums"]["challengers"] == REGISTER, "register linkage")
    require({r["id"] for r in rows["rows"] if r["lane"] == "HI-09"}
            == GATE.keys() - {"04", "06"} and GATE.keys() == RECIPE.keys(), "lane coverage")
    result = {}
    for r, ix in zip(rows["rows"], index):
        k = r["id"]
        a = admission["records"][k]
        require(r["owner"] == owners["owner_map"][k] == a["owner"]
                and all(name in owners["capability_sources"] for name in r["owner"])
                and r["lane"] == a["lane"] and r["disposition"] == a["disposition"]
                and (a["disposition"] == "ARCHIVE") == (k == "24")
                and r["admission"] == a["admission"] == "No new runtime admission"
                and r["runtime_check"] == a["runtime"] == "NOT_RUN"
                and r["tested_fallback"] is False, f"{k} ownership or runtime")
        if k in GATE:
            line, = [s for s in prior.splitlines() if s.startswith(f"| {k} |")]
            result[k] = r, ix, a, line.split(" | ")[1:5]
    return result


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


def decision(k, data, evidence):
    r, ix, a, (link, owner, use, keep) = data
    stem = "10-tree" if k == "10" else k
    receipt = ACQ / "receipts" / f"{stem}.json"
    report = ACQ / "reports" / f"{k}.md"
    require(ix["receipt"] == r["receipt"] == a["receipt"] == str(receipt.relative_to(ACQ))
            and ix["receipt_sha256"] == r["receipt_sha256"] == a["sha256"]
            and a["report"] == str(report), f"{k} evidence links")
    src = pinned(evidence, receipt, a["sha256"])
    summary = pinned(evidence, report, a["report_sha256"])
    recipe = pinned(evidence, ACQ / "recipes" / f"{k}.md", RECIPE[k])
    require(src["id"] == k and src["project"] == ix["project"] == r["name"] == a["project"]
            and src["pin"] == src["commit"] == ix["commit"] == r["pin"] == a["commit"]
            and src["source_path"] == r["local_source"] == str(ACQ / "sources" / k)
            and src["source_status"] == ix["status"] == r["source_status"] == "SOURCE_ACQUIRED"
            and src["ref"] == ix["ref"] and src["bytes"] == ix["bytes"] == r["hardware_bytes"]
            and link == f"[{r['name']}]({src['upstream']})" and owner.split(", ") == r["owner"]
            and keep == "KEEP_INCUMBENT" and use.startswith(r["fit"] + ". ")
            and ix["fit"] == r["fit"] and r["fit"] in summary and r["fit"] in recipe
            and r["pin"] in summary and ix["next"] in recipe, f"{k} provenance")
    require(src["license_status"] == a["terms_status"] == "REVIEW_REQUIRED"
            and src["license_lead"] == a["source_terms"] and src["api_license"] == a["api_terms"]
            and a["terms"] == r["license_lead"] == ix["license_lead"]
            and [t["path"] for t in src["terms"]] == r["term_files"]
            and len(src["dependency_manifests"]) == ix["manifest_count"]
            and ix["matches"] == a["matches"] == r["advisory_matches"], f"{k} terms and dependencies")
    archive = k == "24"
    require(src["archive_only"] is archive and src["runtime_status"] == "RUNTIME_DEFERRED"
            and ix["runtime"] == ("ARCHIVE_ONLY" if archive else "BLOCKED")
            and r["disposition"] == a["disposition"] == {"04": "BLOCKED", "24": "ARCHIVE"}.get(k, "DEFERRED")
            and src["rollback"] == r["rollback"] == a["fallback"]
            and r["reason"] == a["reason"] and src["spending_usd"] == 0, f"{k} disposition")
    return dict(id=k, name=r["name"], lane=r["lane"], upstream=src["url"], ref=ix["ref"],
                pin=r["pin"], local_source=r["local_source"], tree_sha256=src["tree_sha256"],
                owner=r["owner"], capability=use, source_terms=a["source_terms"], api_terms=a["api_terms"],
                terms_status=a["terms_status"], term_files=r["term_files"], manifests=ix["manifest_count"],
                advisory_matches=ix["matches"], cross_spawn_affected=r["cross_spawn_affected"],
                closure=a["closure"], admission=a["admission"], runtime=a["runtime"], eligible=False,
                disposition=a["disposition"], incumbent_decision=keep, reason=a["reason"],
                baseline=incumbent(k, r, evidence), gate=GATE[k], fallback=a["fallback"],
                pilot_gate=("Archive only" if archive else
                            "Require a measured gap, reviewed terms and dependency pins, then a bounded "
                            "synthetic comparison with egress denied and no credentials. Verify recovery "
                            "and fallback before independent review. No incumbent replacement."),
                tested_fallback=r["tested_fallback"], evidence=evidence)


def verify(text, expected):
    # Canonical JSON distinguishes false from 0 and integers from floats.
    actual = parse(text)
    require(json.dumps(actual, sort_keys=True, allow_nan=False) == json.dumps(expected, sort_keys=True),
            f"{expected['id']} target mismatch")


def target(k, name):
    allowed = f"receipts/targets/TGT-{k}.json"
    require(k in GATE and name == allowed, "unexpected target path")
    return ROOT / allowed


def controls(row, data):
    k = row["id"]
    r, ix, a, prior = data
    for changed in (dict(r, pin="0" * 40), dict(r, owner=[]), dict(r, rollback="activate"),
                    dict(r, disposition="DEFERRED" if k == "24" else "ARCHIVE")):
        try:
            decision(k, (changed, ix, a, prior), {})
        except ValueError:
            continue
        raise ValueError("accepted changed source register")
    bad = [dict(row, **{field: None}) for field in row]
    bad += [dict(row, eligible=0), dict(row, eligible=True), dict(row, launch=True),
            dict(row, disposition="INTEGRATED_DEV"), dict(row, evidence={}), dict(row, owner=[])]
    for text in [json.dumps(v) for v in bad] + ['{}', '{', '{"id":0,' + json.dumps(row)[1:]]:
        try:
            verify(text, row)
        except ValueError:
            continue
        raise ValueError("accepted changed or malformed record")
    for name in ("../targets", "receipts/targets/TGT-00.json", str(ROOT / "targets"),
                 f"receipts/targets/../targets/TGT-{k}.json", f"receipts/targets/TGT-{k}.json:stream"):
        try:
            target(k, name)
        except ValueError:
            continue
        raise ValueError("accepted unsafe target path")


def main(args):
    require(Path.cwd() == ROOT and Path(__file__) == ROOT / "tools/audit_challengers.py", "checkout")
    require(1 <= len(args) <= 3 and args[0] in ("test", "contract", "security")
            and (len(args) == 1 or args[1] in GATE), "expected test|contract|security [ID [target]]")
    path = target(args[1], args[2]) if len(args) == 3 else None
    evidence = {}
    data = register(evidence)
    ids = [args[1]] if len(args) > 1 else [k for k in data if data[k][0]["lane"] == "HI-09"]
    result = []
    for k in ids:
        row = decision(k, data[k], evidence.copy())
        verify(read(path).decode("utf-8-sig") if path else json.dumps(row), row)
        if args[0] == "security":
            controls(row, data[k])
        result.append(row)
    if len(args) == 1 and args[0] != "contract":
        fields = ("id", "name", "disposition", "eligible", "reason", "gate")
        result = [{name: row[name] for name in fields} for row in result]
    print(json.dumps(result[0] if len(args) > 1 else result, separators=(",", ":")))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (ValueError, OSError, KeyError, TypeError, RecursionError) as exc:
        sys.exit(f"challenger audit failed: {exc}")
