"""HI-00. Offline ownership comparison at the pinned preflight input hashes.

Run python -IB tools/audit_harness_owners.py {test,contract,security} in integration.
Only the historical comparison is reproducible. Changed local bytes require separate
review. No challenger, owner module or service is loaded, installed or admitted.
"""
import ast
import csv
import io
import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
PACKETS = ROOT / "ledger/overseer/packets"
ACQ = ROOT.parent / "acquisition"
OLD = ROOT.parent.parent / "hexgenie-continuation-20261212"
BASE = "53da4830952cfd524cfb67676c2d6f83445a96e2"
OWNERS = "5f2137539894f1a7625abb9ddd0c1da532f25881bfe2ea0474a248eae82dfa49"
CHALLENGERS = "adcc489f4bf6e97476da7ddf2da544451ca4713e06b3858600b0886db8a79b97"
INDEX = "331c104f24f6f6e674db63868632a9b00eafe94bebc49ba432d85acb6c52cf25"
CATALOG = "catalog/HIVE_catalog_620_flagged_v2.csv"
IDS = [f"{n:02}" for n in range(1, 25)]

# Interfaces in current-owners.json. Subranges narrow particularly wide symbols.
INTERFACE = {
    "Store": "HIVE canonical artifacts 84-106, queue 107-165, event projection 264-276",
    "eligible_discovered": "HIVE registry resolves and filters verified typed capabilities",
    "validate": "HIVE schema, evaluator files, pinned image and adapter digest checks",
    "run_job": "HIVE lease 787-801, pause/cancel 865-871, attempts/approval 881-908, handoff 909-986",
    "execution_binding": "Pantheon immutable event projection 522-534 and recipe authority 535-546",
    "DecisionGateway": "HIVE model policy 191-225, tool and permission decisions 228-271",
    "source_call": "Local dispatch only, lease reservation 1061-1065 and usage settlement 1092-1121",
    "Router": "Laya Router.route 1175-1201 provides advice only",
    "advise": "HIVE filters advice against eligible IDs and handles unavailable Laya",
    "run_order": "Direct runner pairing and limits 132-149, guarded execution 155-164, receipts 174-209",
    "Driver": "Runner checkpoint 216-225, dependencies 261-269, authorization 281-288 and wake 367-426",
    "review_gate": "Independent review tied to patch identity, deferred on exhaustion",
    "pipeline": "DBOS durable sequence from intake to verification and receipt",
    "execute_once": "DBOS step body with attributed gateway usage",
    "store_receipt": "DBOS write-once receipt and executor checkpoint 182-187",
    "start_gateway": "LiteLLM loopback 127.0.0.1:4000, llama-swap loopback :8080 break-glass only",
    "getEntry": "Ruflo 3.87.0 MCP retrieval/coordinator incumbent. Metadata only, HI-03 exhausted",
}

# Capability numbers reference catalog v2 comparison targets, never registry assignments.
# Plan lines reference docs/ACQUISITIONS.md unless prefixed with B (BUILD_PLAN.md).
OVERLAP = {
    "01": ("508 437", "12 38 B110", "Avoid a second graph dispatcher, recipe optimizer or ranking authority", "Driver Router"),
    "02": ("423 425", "39 25", "Reuse installed Ruflo and Laya filtering. No second memory service", "Router"),
    "03": ("510 512", "12 16", "Avoid a parallel job ledger, lease manager and park/resume engine", "Store"),
    "04": ("426 535", "15 13", "Avoid another CLI launcher, session receipt or model accounting path", "review_gate"),
    "05": ("510 531", "12 15", "Keep checkpoints and review independent of the inner planner", "Driver review_gate store_receipt"),
    "06": ("581 582", "13 B111", "Keep Pantheon and Store authoritative. No new UI scheduler or cost ledger", ""),
    "07": ("060 507", "17 B110", "Avoid bypassing registry eligibility, runner or artifact storage", "Store"),
    "08": ("419 425", "25 15", "Avoid a second session dispatcher, skill registry and promotion path", "eligible_discovered"),
    "09": ("164 425", "15 B144", "Keep coding worktrees, attempt budgets and independent review in HIVE", "review_gate"),
    "10": ("412 513", "8 B111", "Keep the local gateway and Pantheon binding. No channel authority or public listener", "DecisionGateway"),
    "11": ("510 589", "12 15", "Avoid another workspace bridge or resume controller", "Driver"),
    "12": ("516 541", "17 43", "Avoid a second privilege broker or arbitrary shell", "DecisionGateway"),
    "13": ("502 509", "12 B110", "Avoid another typed handoff schema or executor", "execution_binding"),
    "14": ("427 510", "12", "Avoid parallel durable state and retry graphs", "store_receipt"),
    "15": ("423 430", "39", "Keep retrieval separate from canonical persistence. No competing memory store", ""),
    "16": ("426 589", "15 39", "Keep runner session records and incumbent retrieval. No coding memory daemon", "Driver"),
    "17": ("162 541 507", "15 17", "Avoid a parallel code launcher, admission path or artifact store", "Store"),
    "18": ("502 505", "25 B110", "Avoid a second contract and tool composition registry", ""),
    "19": ("411 509", "8 B110", "Preserve pinned tool handoffs, local leases and usage accounting", "DecisionGateway"),
    "20": ("425", "25 B144", "Avoid another role recipe format, dispatcher and review policy", "execution_binding"),
    "21": ("568 570", "11 38 B113", "Keep offline analysis outside eligibility and promotion decisions", "review_gate"),
    "22": ("572 593", "25 B144", "Keep generated skills in quarantine. No automatic registration or promotion", "review_gate"),
    "23": ("531 510 544", "12", "Avoid a second recovery, retry and approval service", "execute_once store_receipt"),
    "24": ("", "15 B147", "Archive only. No duplicate coding control plane or worktree manager", "review_gate"),
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def checked(raw, expected, label):
    require(sha256(raw).hexdigest() == expected, f"hash mismatch {label}")
    return raw


def read(path):
    require(path.resolve(strict=True) == path and path.is_file(), f"redirected input {path.name}")
    return path.read_bytes()


def pinned(path, expected):
    return json.loads(checked(read(path), expected, path.name))


def archived(name, expected):
    raw = subprocess.check_output(
        ["git", "--no-optional-locks", "--no-lazy-fetch", "--no-replace-objects",
         "show", f"{BASE}:{name}"], cwd=ROOT, timeout=10, stderr=subprocess.DEVNULL)
    return checked(raw, expected, name)


def compare(raw, frozen):
    if raw == frozen:
        return None
    return ("EOL_ONLY" if raw.replace(b"\r\n", b"\n") == frozen.replace(b"\r\n", b"\n")
            else "REVIEW_REQUIRED")


def symbol(raw, spec, name):
    start, stop = spec["line"], spec["end"]
    block = b"\n".join(raw.splitlines()[start-1:stop]).decode("utf-8")
    body = ast.parse(block).body
    require(len(body) == 1 and isinstance(body[0], (ast.ClassDef, ast.FunctionDef))
            and body[0].name == name and body[0].lineno == 1
            and body[0].end_lineno == stop-start+1, f"symbol mismatch {name}")


def inventory(owners):
    files, drift, evidence = {}, {}, {}
    for filename, spec in owners["files"].items():
        path = Path(filename)
        raw = read(path)
        if "head_blob" in spec:
            name = path.relative_to(ROOT).as_posix()
            frozen = archived(name, spec["head_blob"])
            change = compare(raw, frozen)
            if change:
                drift[name] = dict(status=change, preflight=spec["current"], now=sha256(raw).hexdigest())
        else:
            frozen = raw  # No archived fallback. External evidence must still match exactly.
        files[filename] = checked(frozen, spec["current"], path.name)

    previous = pinned(OLD / "evidence/resume-2043/hi-00.json",
                      "01c3dea70ed22a2a90bef8eef5c3791e912e1b1d2b717b5c567b700b19894a34")
    for key, spec in owners["capability_sources"].items():
        name = key.split(" / ")[1]
        if name == "getEntry":
            matches = owners["incumbent_matches"]
            require(previous["ruflo"]["path"] == spec["receipt"] and len(matches) == 8
                    and all(v is True for v in matches.values()), "Ruflo metadata")
            spec = dict(spec, **previous["ruflo"], matches_at_preflight=len(matches),
                        lines="UNRESOLVED. No implementation span in approved evidence")
        else:
            symbol(checked(files[spec["path"]], spec["sha256"], key), spec, name)
        evidence[name] = dict(spec, owner=key, interface=INTERFACE[name])
    require(evidence.keys() == INTERFACE.keys(), "incomplete interfaces")
    return evidence, drift


def receipt_path(number, row, target):
    stem = "10-tree" if number == "10" else number
    require(number == row["id"] == target["id"]
            and row["receipt"] == target["receipt"] == f"receipts\\{stem}.json"
            and row["receipt_sha256"] == target["receipt_sha256"], "receipt identity")
    return ACQ / row["receipt"]


def reconcile(number, row, target, receipt, owners, prior):
    require(number == receipt["id"] == prior[1], "source identity")
    require(receipt["project"] == row["project"] == target["name"] == prior[2].split("]")[0][1:]
            and row["commit"] == target["pin"] == receipt["pin"]
            and (number == "02" or receipt["commit"] == row["commit"])
            and row["ref"] == receipt["ref"] and row["license_lead"] == target["license_lead"]
            and row["status"] == receipt["source_status"] == target["source_status"]
            == ("REUSE_INSTALLED" if number == "02" else "SOURCE_ACQUIRED"), "source identity")
    require(row["fit"] == target["fit"] == prior[4].split(". ")[0]
            and target["owner"] == owners["owner_map"][number] == prior[3].split(", ")
            and prior[5] == "KEEP_INCUMBENT", "ownership")
    archive = number == "24"
    require(receipt["archive_only"] is archive and receipt["spending_usd"] == 0
            and receipt["runtime_status"] == "RUNTIME_DEFERRED"
            and row["runtime"] == ("ARCHIVE_ONLY" if archive else "BLOCKED")
            and target["disposition"] in ({"ARCHIVE"} if archive else {"BLOCKED", "DEFERRED"})
            and target["admission"] == "No new runtime admission"
            and target["runtime_check"] == "NOT_RUN" and target["tested_fallback"] is False,
            "runtime gate")


def controls(owners, row, target, receipt, prior):
    rejected = []

    def deny(label, reason, call):
        try:
            call()
        except ValueError as error:
            require(str(error) == reason, f"wrong refusal {label}")
            rejected.append(label)
        else:
            raise ValueError(f"accepted {label}")

    def altered(**changes):
        changed = dict(target, **changes)
        receipt_path("01", row, changed)
        reconcile("01", row, changed, receipt, owners, prior)

    deny("forged receipt", "hash mismatch receipt", lambda: checked(b"{}", row["receipt_sha256"], "receipt"))
    deny("path escape", "receipt identity", lambda: altered(receipt="../other.json"))
    deny("duplicate ID", "receipt identity", lambda: altered(id="02"))
    deny("archive flag mismatch", "runtime gate", lambda: reconcile(
        "01", row, target, dict(receipt, archive_only=True), owners, prior))
    deny("wrong pin", "source identity", lambda: altered(pin="0"*40))
    deny("missing owner", "ownership", lambda: altered(owner=[]))
    deny("admitted", "runtime gate", lambda: altered(disposition="ADMITTED"))
    deny("false fallback", "runtime gate", lambda: altered(tested_fallback=True))
    deny("changed symbol", "symbol mismatch Store",
         lambda: symbol(b"class Fake: pass", {"line": 1, "end": 1}, "Store"))
    require(compare(b"x\r\n", b"x\n") == "EOL_ONLY" and compare(b"x", b"y") == "REVIEW_REQUIRED",
            "drift control")
    return rejected


def audit(mode):
    require(Path.cwd() == ROOT and ROOT.resolve() == ROOT, "wrong checkout")
    owners = pinned(PACKETS / "HI-00/a1/current-owners.json", OWNERS)
    challengers = pinned(PACKETS / "HI-09/a1/challengers.json", CHALLENGERS)
    index = pinned(ACQ / "index.json", INDEX)
    require(owners["base"] == challengers["head"] == BASE and challengers["source_index"] == INDEX
            and len(index) == len(challengers["rows"]) == len(IDS)
            and list(owners["owner_map"]) == list(OVERLAP) == IDS, "preflight scope")
    old_map = checked(read(OLD / "reports/HARNESS_OWNERSHIP_MAP.md"), owners["input_sha256"],
                      "prior ownership").decode("utf-8").splitlines()
    evidence, drift = inventory(owners)
    catalog = archived(CATALOG, "81db63e5a176721b4f42cdc749f71877553788736ea2792e579b3af90230caae")
    plan_lengths = {}
    for prefix, path, digest in [
        ("B", "BUILD_PLAN.md", "674a563b7de505e385fcabf988fac43ecc4606233fa50399f6fa5a9d563a3409"),
        ("", "docs/ACQUISITIONS.md", "ce9ad924626483673f636522c2192f5b0ab00f6b4f88459a18cf659f10e50cee"),
    ]:
        plan_lengths[prefix] = len(archived(path, digest).splitlines())
    entries = {r["id"]: dict(line=i, capability=r["capability"])
               for i, r in enumerate(csv.DictReader(io.StringIO(catalog.decode("utf-8-sig"))), 2)}
    rows, used = [], {}
    for n, number in enumerate(IDS):
        row, target = index[n], challengers["rows"][n]
        receipt = pinned(receipt_path(number, row, target), row["receipt_sha256"])
        prior = [s.strip() for s in old_map[24+n].split("|")]
        reconcile(number, row, target, receipt, owners, prior)
        if n == 0:
            negatives = controls(owners, row, target, receipt, prior)
        ids, plan, avoid, related = OVERLAP[number]
        for ref in plan.split():
            require(0 < int(ref.lstrip("B")) <= plan_lengths[ref.rstrip("0123456789")], "plan span")
        capabilities = ["HIVE-" + code for code in ids.split()]
        used.update({code: entries[code] for code in capabilities})
        names = [s.split(" / ")[1] for s in target["owner"]] + related.split()
        refs = {name: [evidence[name]["line"], evidence[name]["end"]]
                if "line" in evidence[name] else None for name in names}
        rows.append(dict(id=number, project=row["project"], receipt=row["receipt"],
                         sha256=row["receipt_sha256"], source_pin=row["commit"], source=row["status"],
                         fit=row["fit"], work=prior[4].split(". ")[1], lane=target["lane"],
                         owners=target["owner"], preserve_spans=refs, avoid=avoid, plan_lines=plan,
                         compare_to=capabilities, registry_binding="UNRESOLVED",
                         license_leads=[receipt["license_lead"], row["license_lead"]],
                         runtime=row["runtime"], gate=target["disposition"], reason=target["reason"]))
    report = dict(preflight=BASE, verified_files=len(owners["files"]), verified_receipts=len(rows),
                  current_drift=drift, unknown=owners["unresolved"] + ["HIVE-specific Ruflo retrieval"],
                  decision="KEEP_INCUMBENT", runtime_admission=False, runtime_check="NOT_RUN",
                  holds="No activation, removal, fallback claim, AGPL image, paid calls, public ports, "
                        "streaming, physical boot, publication or release. Owner-started runner only.",
                  negative_controls_rejected=negatives)
    report["license_label_differences"] = [r["id"] for r in rows if len(set(r["license_leads"])) > 1]
    if mode == "test":
        report["incumbent_receipts"] = {
            owner: [evidence[name] for name in names.split()] for owner, names in {
                "Ruflo": "getEntry", "Laya": "Router advise", "runner": "run_order Driver review_gate",
                "DBOS": "pipeline execute_once store_receipt",
            }.items()}
        report["gates"] = {r["id"]: r["gate"] for r in rows}
    elif mode == "contract":
        report.update(interfaces=evidence, targets=rows, catalog=CATALOG, comparison_ids=used,
                      scope="Catalog comparisons only. No registered candidate bindings established. "
                            "Store owns truth. DBOS state is private infrastructure. Laya ranks only. "
                            "Pantheon owns the UI boundary. VANTA binding unknown.",
                      plan_key="docs/ACQUISITIONS.md lines, B for BUILD_PLAN.md at preflight",
                      license_key="Receipt then index. Leads only, no clearance.")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("test", "contract", "security"):
        sys.exit("Expected test, contract or security")
    try:
        print(json.dumps(audit(sys.argv[1]), indent=2, sort_keys=True))
    except (OSError, ValueError, SyntaxError, KeyError, IndexError, TypeError, subprocess.SubprocessError) as exc:
        sys.exit(f"HI-00 verification failed ({type(exc).__name__}): {exc}")
