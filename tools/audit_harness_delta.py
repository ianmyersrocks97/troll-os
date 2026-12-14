"""Offline HI-10 evidence audit. No runner imports, subprocesses or writes."""
import ast
from collections import Counter
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
DELTA = "reports/HARNESS_PLAN_DELTA.md"
PLAN = "BUILD_PLAN.md"
ADOPT = "docs/ACQUISITIONS.md"
CATALOG = "catalog/HIVE_catalog_620_flagged_v2.csv"
ADAPTER = "scaffold/runner/harness_adapter.py"
RUNNER = "scaffold/runner/run_workorder.py"
PACKETS = "ledger/overseer/packets/"
OWNERS = PACKETS + "HI-00/a1/after-contract.log"
ADMISSION = PACKETS + "HX-NEXT-06/a1/admission.json"
CHALLENGERS = PACKETS + "HI-09/a1/challengers.json"
HI01 = PACKETS + "HI-01/a1/"
ARCHIVE = "../../hexgenie-continuation-20261212/reports/HARNESS_"
# Raw evidence bytes. Only Git-managed Python source uses LF normalization.
PINS = {
    PLAN: "674a563b7de505e385fcabf988fac43ecc4606233fa50399f6fa5a9d563a3409",
    ADOPT: "ce9ad924626483673f636522c2192f5b0ab00f6b4f88459a18cf659f10e50cee",
    CATALOG: "81db63e5a176721b4f42cdc749f71877553788736ea2792e579b3af90230caae",
    ADAPTER: "57d5991c1a863043447750bf8767e8cb66e8bb9fa1869787ca8059426508ee9e",
    RUNNER: "fd2d4b1ed47c256220bc5b82d4f97aef6d07a1e96a25f1881db78d11cd1037c3",
    OWNERS: "fdc82c7ba7a8859c66870374b3b2f47f8a143f1bdd8916f199d74c4cc7dd1ddf",
    ADMISSION: "1679ac7c69e89837aaa4aea649fbae3aa2982b5c7493fad6c82c3fa2c33d7d7f",
    CHALLENGERS: "adcc489f4bf6e97476da7ddf2da544451ca4713e06b3858600b0886db8a79b97",
    HI01 + "pilot.json": "89cf0e7b21d468a2a2f2275c90f12479e7390aa26b02775180acaa5dc03fbac4",
    HI01 + "integration.json": "c480ce2dbe9948a34b05b3b14d83c078d64e6b182f5596991e714f1391e1faaf",
    HI01 + "review.md": "ae65c2c41ee0bc38abc176158c86e9afd6bd2e3dcf7a0ab26fe7aae00b6414c5",
    HI01 + "after-test.log": "d57115f9009f5e72f29325bba7704bb268910746f4ae4068501f311708b8fc7b",
    HI01 + "after-contract.log": "3045bd20b055f2a108a7dd28ebef9e747dbf151af2de4ecfa1315c4ccc562317",
    ARCHIVE + "PLAN_DELTA.md": "17431eabbe4a1409006160555de9cab8c30b0fa46df1d4035cbdee17a9f7c5e3",
    ARCHIVE + "INTEGRATION_RESULTS.md": "8039438ed0b59d5f52c4d23afc6589b33e630a496660c2287397a7f0636b0b8f",
    ARCHIVE + "OWNERSHIP_MAP.md": "4a4fd266f9b2c7713158f6b9529f47246a4abaa9bd5e3d99d58ceb3dacd000aa",
}

# Restrict free text to the proposed wording. Validate table decisions separately
# against the fixed evidence below. No hashes of rolling coordinator summaries.
SECTIONS = {
    "summary": "f262dfaef7c08e56509a5b7741244f2a9fc9815b00738952deb1e26e2ea304be",
    "orders": "d74de940c8e250f7f035eb9cd2023d2200635f9f115c7fdec74ff325a293a5a9",
    "pilot": "039f747a35395088083c8b7ac18aaf27032c1554034eb296e708fe4c06cc03b8",
    "plan": "1d3202c290938164c6f6d844a1e9b2437cda5df684ab86e8274af3846c1eb4fe",
    "sources": "2cd21d506fff2f886c82945c400445ee2fad7e73f012d3e5dd516adf08ea552b",
    "gates": "1dd26ef9fd21a2b1863279bad71d3b0f668ecb6cada21f10f6f0abcc4ec20deb",
    "checks": "69322e95d6b37e28eeda0a00ef3163994ccaa9e752510040c66e1fce68cd72a9",
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read(name):
    # No file names, source paths or commands are taken from evidence.
    path = Path(os.path.abspath(ROOT / name))
    require(path.resolve(strict=True) == path and path.is_file(), f"redirect: {name}")
    return path.read_bytes()


def evidence(raw):
    for name, expected in PINS.items():
        body = raw[name]
        if name in (ADAPTER, RUNNER):
            body = body.replace(b"\r\n", b"\n")
        require(sha256(body).hexdigest() == expected, f"evidence drift: {name}")


def runner(raw):
    for name, symbols in (
        (ADAPTER, {"_validate_completion": (7, 20), "direct_step": (23, 75)}),
        (RUNNER, {"validate_verdict": (96, 112), "load_config": (113, 124),
                  "run_order": (125, 211), "persist_attempt": (213, 224), "execute": (226, 249)}),
    ):
        tree = ast.parse(raw[name])
        funcs = {f.name: f for f in tree.body if isinstance(f, ast.FunctionDef)}
        for key, span in symbols.items():
            require((funcs[key].lineno, funcs[key].end_lineno) == span, f"runner span: {key}")
    calls = [n for n in ast.walk(funcs["execute"]) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name) and n.func.id == "direct_step"]
    require(len(calls) == 1 and calls[0].lineno == 242 and calls[0].args[0].id == "owned_run",
            "unexpected direct boundary")


def pilot(raw, section):
    p = json.loads(raw[HI01 + "pilot.json"])
    receipt = json.loads(raw[HI01 + "integration.json"])
    review = raw[HI01 + "review.md"].decode().splitlines()
    built, merged = p["built_commit"], p["merge"]
    require(p["id"] == receipt["id"] == "HI-01" and p["adoption"] is False
            and p["policy"] == "PRODUCTION_UNCHANGED" and p["disposition"] == "KEEP_INCUMBENT",
            "incumbent pilot scope")
    require(built == receipt["built_commit"] and merged == receipt["commit"]
            and built in section and merged in section and review[0] == "ACCEPT"
            and re.fullmatch(r"family=claude model=\S+ built_sha=" + built, review[1]),
            "HI-01 review identity")
    for key, revision in (("before", built), ("after", merged)):
        require(p[key] == receipt[key] and len(p[key]) == 6
                and all(v["revision"] == revision and v["exit"] == 0 for v in p[key].values()),
                f"HI-01 {key} receipt")
    for suite, count in (("test", 11), ("contract", 1)):
        record = p["after"][suite]
        path = HI01 + "after-" + suite + ".log"
        lines = raw[path].decode().splitlines()
        require(HI01 + record["log"] == path and record["sha256"] == PINS[path]
                and lines[-1] == "OK" and sum(s.endswith(" ... ok") for s in lines) == count,
                f"HI-01 {suite} results")
    samples = [p["evidence"], json.loads(raw[HI01 + "after-test.log"].splitlines()[0])]
    for label, sample in zip(("Task build", "Local merge"), samples):
        events = sample["events"]
        require([(e["sequence"], e["event"], e["state"]) for e in events] ==
                [(1, "start", "RUNNING"), (2, "cancel", "CANCELLING"), (3, "finish", "CANCELLED")]
                and all(e["provider"] == "direct" and e["provider_pin"] == "UNKNOWN"
                        and e["run_id"] == events[0]["run_id"] for e in events)
                and all(sample["usage"][k] is None for k in ("input_tokens", "output_tokens", "paid_usd")),
                f"HI-01 direct events: {label}")
        states = " \u2192 ".join(e["state"] for e in events)
        row = f"| {label} | {sample['cancel_to_receipt_seconds']} s | {states} | unknown |"
        require(row in section.splitlines(), f"HI-01 measurement: {label}")


def source_row(target):
    anchors = []
    for owner in target["owners"]:
        path, symbol = owner.split(" / ")
        span = target["preserve_spans"][symbol]
        if symbol == "run_order":
            span = [125, 211]  # HI-01 replaced the preflight span.
        where = f"{span[0]}-{span[1]}" if span else "unknown"
        anchors.append(f"{path} / {symbol} {where}")
    refs = " ".join(s if s.startswith("B") else "A" + s for s in target["plan_lines"].split())
    cells = [
        f"{target['id']} {target['project']} `{target['source_pin'][:12]}`",
        f"{target['lane']} {target['gate']}",
        f"{target['work']} ({refs})",
        ", ".join(target["compare_to"]) or "Unresolved",
        "<br>".join(anchors),
        target["avoid"],
    ]
    return "| " + " | ".join(cells) + " |"


def validate_sources(raw, rows):
    audit = json.loads(raw[OWNERS])
    gate = json.loads(raw[ADMISSION])
    matrix = json.loads(raw[CHALLENGERS])
    legacy = raw[ARCHIVE + "OWNERSHIP_MAP.md"].decode().splitlines()
    ids = [f"{i:02}" for i in range(1, 25)]
    require(audit["decision"] == "KEEP_INCUMBENT" and audit["runtime_admission"] is False
            and audit["runtime_check"] == "NOT_RUN" and audit["verified_receipts"] == 24
            and gate["checksums"]["challengers"] == PINS[CHALLENGERS]
            and gate["checksums"]["index"] == matrix["source_index"], "admission scope")
    require([t["id"] for t in audit["targets"]] == [r["id"] for r in matrix["rows"]] == ids
            and sorted(gate["records"]) == ids and len(rows) == 24, "source coverage")
    require(Counter(t["gate"] for t in audit["targets"]) ==
            {"BLOCKED": 9, "DEFERRED": 14, "ARCHIVE": 1}, "source dispositions")
    require(audit["catalog"] == CATALOG and len(audit["comparison_ids"]) == 32, "catalog reference")
    catalog = raw[CATALOG].decode("utf-8-sig").splitlines()
    for key, ref in audit["comparison_ids"].items():
        entry = next(csv.DictReader([catalog[0], catalog[ref["line"] - 1]]))
        require(entry["id"] == key and entry["capability"] == ref["capability"], "catalog: " + key)
    lines = {"A": raw[ADOPT].decode().splitlines(), "B": raw[PLAN].decode().splitlines()}
    for t, m, actual in zip(audit["targets"], matrix["rows"], rows):
        i = t["id"]
        g = gate["records"][i]
        require(t["project"] == m["name"] == g["project"]
                and t["source_pin"] == m["pin"] == g["commit"]
                and t["receipt"] == m["receipt"] == g["receipt"]
                and t["sha256"] == m["receipt_sha256"] == g["sha256"]
                and t["source"] == m["source_status"] == ("REUSE_INSTALLED" if i == "02" else "SOURCE_ACQUIRED")
                and t["owners"] == m["owner"] == g["owner"]
                and t["lane"] == m["lane"] == g["lane"]
                and t["gate"] == m["disposition"] == g["disposition"]
                and t["reason"] == m["reason"] == g["reason"], "source identity: " + i)
        require(t["registry_binding"] == "UNRESOLVED" and t["runtime"] == ("ARCHIVE_ONLY" if i == "24" else "BLOCKED")
                and g["runtime"] == m["runtime_check"] == "NOT_RUN"
                and g["admission"] == m["admission"] == "No new runtime admission"
                and g["terms_status"] == "REVIEW_REQUIRED"
                and t["license_leads"] == [g["source_terms"], g["api_terms"]]
                and m["tested_fallback"] is False and m["rollback"] == g["fallback"],
                "source authority: " + i)
        require(any(line.startswith(f"| {i} | [{t['project']}]") and t["work"] in line
                    and "KEEP_INCUMBENT" in line for line in legacy), "archive mapping: " + i)
        for owner in t["owners"]:
            key = owner.split(" / ")[1]
            ref = audit["interfaces"][key]
            span = None if key == "getEntry" else [ref["line"], ref["end"]]
            require(owner == ref["owner"] and t["preserve_spans"][key] == span, "owner: " + i)
        for ref in t["plan_lines"].split():
            doc = "B" if ref.startswith("B") else "A"
            require(lines[doc][int(ref.lstrip("B")) - 1].startswith("| "), "plan: " + i)
        require(set(t["compare_to"]) <= audit["comparison_ids"].keys(), "comparison: " + i)
        require(actual == source_row(t), "decision row: " + i)


def verify(raw):
    evidence(raw)
    parts = raw[DELTA].decode().replace("\r\n", "\n").split("\n## ")
    require(len(parts) == len(SECTIONS), "report sections")
    sections = dict(zip(SECTIONS, parts))
    prefix, sep, body = sections["sources"].partition("\n| 01 ")
    require(sep and body.endswith("\n"), "source table")
    sections["sources"] = prefix + "\n"
    validate_sources(raw, ("| 01 " + body[:-1]).split("\n"))
    runner(raw)
    pilot(raw, sections["pilot"])
    choices = "REUSE WRAP DEFER KEEP DEFER DEFER KEEP REUSE DEFER DEFER KEEP".split()
    orders = [row.split(" | ") for row in sections["orders"].splitlines() if row.startswith("| HI-")]
    require(len(orders) == 11, "HI coverage")
    for i, (row, choice) in enumerate(zip(orders, choices)):
        require(row[0] == f"| HI-{i:02}" and row[1].split()[0] == choice, f"HI-{i:02} decision")
    for name, part in sections.items():
        require(sha256(part.encode()).hexdigest() == SECTIONS[name], f"proposal drift: {name}")


def security(raw):
    # Use the same entry point for positive and negative checks. Never modify disk.
    cases = [
        (DELTA, "HI-01 BLOCKED", "HI-01 ADOPT", "decision row: 04"),
        (DELTA, "HI-09 ARCHIVE", "HI-09 WRAP", "decision row: 24"),
        (DELTA, "HIVE-426, HIVE-535", "HIVE-426, HIVE-534", "decision row: 04"),
        (DELTA, "run_order 125-211", "run_order 123-209", "decision row: 04"),
        (DELTA, "HI-01 | WRAP", "HI-01 | ADOPT", "HI-01 decision"),
        (DELTA, "0.063 s", "0.001 s", "HI-01 measurement"),
        (DELTA, "One observation", "Twice as fast. One observation", "proposal drift: pilot"),
        (DELTA, "PRODUCTION_UNCHANGED", "PRODUCTION_ACTIVE", "proposal drift: summary"),
        (DELTA, "different-family PASS", "self-approval", "proposal drift: orders"),
        (DELTA, "No AGPL ships", "AGPL ships", "proposal drift: gates"),
        (DELTA, "No second router", "Replace the router", "proposal drift: plan"),
        (PLAN, "S0-08", "AUTO", "evidence drift"),
        (ADOPT, "DBOS", "Other", "evidence drift"),
        (CATALOG, "HIVE-426", "HIVE-999", "evidence drift"),
        (RUNNER, "validate_verdict", "skip_verdict", "evidence drift"),
        (ADAPTER, "checked_guard", "ignore_guard", "evidence drift"),
        (ADMISSION, "NOT_RUN", "ADMITTED", "evidence drift"),
        (CHALLENGERS, "BLOCKED", "ADOPT", "evidence drift"),
        (HI01 + "review.md", "family=claude", "family=openai", "evidence drift"),
        (HI01 + "after-test.log", "0.063", "0.001", "evidence drift"),
    ]
    line = next(s for s in raw[DELTA].decode().splitlines(keepends=True) if s.startswith("| 04 "))
    cases.extend((DELTA, line, replacement, "source coverage") for replacement in ("", line * 2))
    for name, old, new, error in cases:
        require(old.encode() in raw[name], "unexercised control: " + old)
        changed = raw[name].replace(old.encode(), new.encode(), 1)
        try:
            verify({**raw, name: changed})
        except ValueError as exc:
            require(str(exc).startswith(error), f"wrong refusal: {exc}")
        else:
            raise ValueError("accepted mutation: " + old)
    return len(cases)


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("test", "contract", "security"):
        raise SystemExit("usage: python -IB tools/audit_harness_delta.py {test|contract|security}")
    raw = {name: read(name) for name in (*PINS, DELTA)}
    verify(raw)
    mode = sys.argv[1]
    if mode == "test":
        print("HI-01 direct only | 11 integrated tests | 0.031/0.063 s samples | no replacement trial")
    elif mode == "contract":
        print("HI-00..10 | 24 targets: 9 blocked, 14 deferred, 1 archive | 32 catalog references")
        print("KEEP_INCUMBENT | PRODUCTION_UNCHANGED | separate different-family review required")
    else:
        print(f"{security(raw)} negative mutations rejected | offline evidence only")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, IndexError, TypeError, SyntaxError) as exc:
        raise SystemExit(f"HI-10 rejected: {exc}") from None
