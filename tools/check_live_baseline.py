"""W00 live-baseline checker. Stdlib only, read-only, no git/network/process probes.

Usage: python -IB tools/check_live_baseline.py test|contract|security
Each mode prints measured facts and exits nonzero on any inconsistency.
"""
import copy
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKET = "ledger/overseer/packets/W00/a1"
RECEIPT_KEY = "D:/Plans/hexGenieOS/receipts/HX-S0-01.json"  # exact source entry bound to its digest
LEDGER = "ledger/overseer"
REPORT = "reports/W00_BASELINE.md"
PINNED = {  # coordinator-supplied input hashes (brief.md)
    "observed": "645084316b38777b8e6ed63c078a8274f7a20cd08b4dbf48b8c3088b717a28e9",
    "host": "c5762b1b35c7011724ccf1bdf4737c8100aee457bd21a9fa65017c81123d94f8",
    "frozen": "ccfc11a87b00dbeaad76e57db21b95f2fea3905273d36b25dcf7a6b444f2b8e0",
}
FILES = {
    "observed": f"{PACKET}/observed.json", "host": f"{PACKET}/host.json",
    "frozen": f"{PACKET}/frozen.json", "baseline": f"{LEDGER}/baseline.json",
    "supplement": f"{LEDGER}/baseline-supplement.json", "resume": f"{LEDGER}/resume-I-03.json",
    "sources": f"{LEDGER}/sources.json", "release": f"{LEDGER}/owner-release-20261213.json",
}
EMPTY = hashlib.sha256(b"").hexdigest()
HEX40, HEX64 = re.compile(r"^[0-9a-f]{40}$"), re.compile(r"^[0-9a-f]{64}$")
INTEGRATION = "D:/hive-work/hx-resume-20261213/integration"
# Exact evidence map: every report link, relative to reports/, and nothing else.
EVIDENCE = {"../tools/check_live_baseline.py"} | {f"../{v}" for v in FILES.values()}
LINK_OK = re.compile(r"^\.\./[A-Za-z0-9_][A-Za-z0-9_.-]*(/[A-Za-z0-9_][A-Za-z0-9_.-]*)*$")
FROZEN_FILES = 72
GPU_FREE_MIB = 615


class Fail(Exception):
    pass


def need(cond, msg):
    if not cond:
        raise Fail(msg)


def inside(rel):
    p = (ROOT / rel).resolve()
    need(p.is_relative_to(ROOT), f"path escapes worktree: {rel}")
    need(not (ROOT / rel).is_symlink(), f"symlink input refused: {rel}")
    return p


def load():
    raw = {k: inside(v).read_bytes() for k, v in FILES.items()}
    return {k: hashlib.sha256(b).hexdigest() for k, b in raw.items()}, \
        {k: json.loads(b.decode("utf-8-sig")) for k, b in raw.items()}


def gpu_free(s):
    _, total, used, _ = [x.strip() for x in s.split(",")]
    return int(total.split()[0]) - int(used.split()[0])


def check(sha, d):
    """Return measured facts; raise Fail on any inconsistency."""
    o, h, f, b, sup = d["observed"], d["host"], d["frozen"], d["baseline"]["state"], d["supplement"]["state"]
    for k, v in PINNED.items():
        need(sha[k] == v, f"{k}.json hash {sha[k]} != pinned {v}")
    need(o["host_sha256"] == sha["host"], "observed.host_sha256 does not link host.json")
    p = o["protection"]
    need(p["baseline_sha256"] == sha["baseline"], "baseline.json drifted from protection check")
    need(p["supplement_sha256"] == sha["supplement"], "baseline-supplement.json drifted")
    need(p["resume_sha256"] == sha["resume"], "resume-I-03.json drifted")
    need(p["matched"] is True and p["validator_exit"] == 0, "protection check not matched")
    need(p["manifest_drift"] == [] and p["paths_changed"] == [] and p["repository_or_fixture_changes"] == [],
         "protection drift recorded")
    need(p["protected_paths"] == len(b["protected_paths"]) == 29, "protected path count mismatch")
    need(p["coverage"] == len(b["repositories"]), "coverage != baseline repository count")
    need(b["validator_exit"] == 0 and b["manifest_drift"] == [], "baseline validator not clean")
    vanta = [u for u in p["unresolved"] if "VANTA" in u]
    need(vanta and vanta == [u for u in b["unresolved"] if "VANTA" in u], "VANTA must stay unresolved")
    need(d["sources"]["source_sha256"].get(RECEIPT_KEY) == o["inventory_receipt"],
         "sources.json lacks the exact S0-01 receipt entry with the inventory digest")
    rel = d["release"]
    need(p["continuation_head"] == rel["base"], "continuation head != owner release base")
    repos = {r["root"]: r for r in o["repos"]}
    need(repos[INTEGRATION]["head"] == rel["base"], "integration head != owner release base")
    for r in o["repos"]:
        need(HEX40.match(r["head"]) and HEX64.match(r["status_sha256"]), f"malformed repo entry {r['branch']}")
        need(r["dirty"] == (r["status_bytes"] > 0), f"dirty flag inconsistent on {r['branch']}")
        need(r["dirty"] or r["status_sha256"] == EMPTY, f"clean repo with non-empty status hash {r['branch']}")
        base = b["repositories"].get(r["root"])
        if base:
            need((base["head"], base["branch"]) == (r["head"], r["branch"]), f"head/branch drift on {r['branch']}")
    need(sup["D:/"]["head"] == "unborn", "drive-root repo must stay unborn")
    # frozen evidence
    c = o["counts"]
    need(f["file_count"] == f["matched"] == FROZEN_FILES == c["frozen_directory_files"] + c["named_frozen_files"],
         "frozen hash count != 72")
    need(f["source"] == o["historical_snapshot_sha256"], "frozen source != historical snapshot")
    need(bool(HEX40.match(f.get("t4_commit") or "")), "T4 commit missing")
    for k in ("b3", "b4"):
        a = f["archived"][k]
        need(a["present"] is False and a["path"].endswith(f"-{k}") and "/hive-work/tasks/" in a["path"],
             f"{k} absence not bounded to its stated path")
        need(a["path"] not in b["protected_paths"], f"{k} unexpectedly protected")
    # site route / feed
    need(o["site"] in repos and o["site"] != "D:/MBS Pages", "site repo must be distinct from Pages checkout")
    need(set(o["route_hashes"]) >= {"index.html", "CNAME"} and all(map(HEX64.match, o["route_hashes"].values())),
         "route hashes malformed")
    need(o["feed_status"].startswith("No root"), "feed observation changed")
    # host: counts and ports only, never health
    free = gpu_free(h["gpu"])
    need(free == GPU_FREE_MIB, f"GPU free {free} MiB != {GPU_FREE_MIB}")
    need(all(x["loopback"] for x in h["listeners"]), "non-loopback listener")
    return {
        "inputs_hashed": len(sha), "protected_paths": p["protected_paths"], "coverage": p["coverage"],
        "repos": {r["branch"]: (r["head"][:12], "dirty" if r["dirty"] else "clean") for r in o["repos"]},
        "frozen_files": f["file_count"], "t4": f["t4_commit"][:12], "b3_b4": "absent at stated paths",
        "gpu_free_mib": free, "ram_avail_gib": round(o["ram"]["available_bytes"] / 2**30, 1),
        "ports": sorted(x["port"] for x in h["listeners"]), "processes": len(h["process_counts"]),
        "vanta": "UNRESOLVED", "feed": "no root feed in tracked source (limited)", "routes": len(o["route_hashes"]),
    }


def expect_fail(name, sha, d, mutate):
    s, dd = dict(sha), copy.deepcopy(d)
    mutate(s, dd)
    try:
        check(s, dd)
    except Fail as e:
        print(f"  neg {name}: rejected ({e})")
        return
    raise Fail(f"negative control {name} was accepted")


def mode_test():
    sha, d = load()
    for k, v in check(sha, d).items():
        print(f"  {k}: {v}")
    negs = {
        "tampered_observed_hash": lambda s, d: s.__setitem__("observed", "0" * 64),
        "baseline_drift": lambda s, d: s.__setitem__("baseline", "1" * 64),
        "frozen_count_71": lambda s, d: d["frozen"].__setitem__("file_count", 71),
        "t4_missing": lambda s, d: d["frozen"].pop("t4_commit"),
        "b3_present": lambda s, d: d["frozen"]["archived"]["b3"].__setitem__("present", True),
        "vanta_resolved": lambda s, d: d["observed"]["protection"].__setitem__("unresolved", []),
        "head_drift": lambda s, d: d["observed"]["repos"][1].__setitem__("head", "f" * 40),
        "dirty_flag_lie": lambda s, d: d["observed"]["repos"][3].__setitem__("status_bytes", 5),
        "gpu_drift": lambda s, d: d["host"].__setitem__("gpu", "X, 16303 MiB, 15000 MiB, 1"),
        "public_listener": lambda s, d: d["host"]["listeners"][0].__setitem__("loopback", False),
        "site_is_pages": lambda s, d: d["observed"].__setitem__("site", "D:/MBS Pages"),
        "missing_receipt": lambda s, d: d["sources"].__setitem__("source_sha256", {}),
        "receipt_digest_under_other_key": lambda s, d: d["sources"]["source_sha256"].__setitem__(
            "D:/unrelated/key.json", d["sources"]["source_sha256"].pop(RECEIPT_KEY)),
        "receipt_entry_wrong_digest": lambda s, d: d["sources"]["source_sha256"].__setitem__(RECEIPT_KEY, "2" * 64),
    }
    for n, m in negs.items():
        expect_fail(n, sha, d, m)
    # report negatives run on in-memory text; a probe records any filesystem query
    text = inside(REPORT).read_text(encoding="utf-8")
    facts = check(sha, d)
    asked = []
    probe = lambda p: asked.append(p) or True
    check_report(text, facts, probe)
    link = "(../ledger/overseer/sources.json)"
    rneg = {
        "link_removed": text.replace(link, "(../ledger/overseer/baseline.json)", 1),
        "link_dropped_one_remains": text.replace("[observed.json](../ledger/overseer/packets/W00/a1/observed.json)", "observed.json"),
        "integration_dirty_to_clean": text.replace("| 16d92fdec628 | dirty |", "| 16d92fdec628 | clean |"),
        "integration_wrong_branch": text.replace("hx/next03-20261213", "main", 1),
        "wrong_head": text.replace("db59862b82d0", "0" * 12),
        "traversal_link": text.replace(link, "(../../../outside.json)"),
        "unc_link": text.replace(link, "(//host/share/x.json)"),
        "backslash_link": text.replace(link, "(..\\\\ledger\\\\x.json)"),
        "drive_link": text.replace(link, "(C:/Windows/win.ini)"),
        "extra_link": text + "\n[x](../ledger/overseer/packets/W00/a1/review.md)\n",
    }
    for n, t in rneg.items():
        mark = len(asked)
        try:
            check_report(t, facts, probe)
        except Fail as e:
            need(len(asked) == mark or n in ("link_removed", "link_dropped_one_remains", "integration_dirty_to_clean",
                 "integration_wrong_branch", "wrong_head"), f"{n}: filesystem queried before rejection")
            print(f"  neg report {n}: rejected ({e})")
            continue
        raise Fail(f"negative control {n} was accepted")
    need(len(asked) == len(EVIDENCE), "filesystem queried for non-evidence paths")
    print(f"test: PASS ({len(negs)} input + {len(rneg)} report negative controls rejected)")


def check_links(text, exists):
    """Validate the whole link set lexically, then containment; only then touch the filesystem."""
    links = re.findall(r"\]\(([^)]+)\)", text)
    need(links, "report has no evidence links")
    for ln in links:
        need(LINK_OK.match(ln) and ".." not in ln[3:], f"link outside evidence grammar: {ln}")
    need(set(links) == EVIDENCE, f"evidence links differ from map: missing {sorted(EVIDENCE - set(links))}, "
         f"extra {sorted(set(links) - EVIDENCE)}")
    for ln in sorted(EVIDENCE):
        p = (ROOT / "reports" / ln).resolve()
        need(p.is_relative_to(ROOT), f"link escapes worktree: {ln}")
        need(exists(p), f"dead evidence link {ln}")
    return len(links)


def check_report(text, facts, exists):
    must = ["VANTA", "UNRESOLVED", f"{GPU_FREE_MIB} MiB", f"{FROZEN_FILES}", facts["t4"], "## Gaps",
            "no service health", "No production", "Historical"]
    missing = [m for m in must if m not in text]
    need(not missing, f"report missing: {missing}")
    rows = {tuple(c.strip() for c in m.groups()) for m in re.finditer(r"^\| ([^|]+) \| ([0-9a-f]{12}) \| (clean|dirty) \|", text, re.M)}
    want = {(br.split(" (")[0], h, st) for br, (h, st) in facts["repos"].items()}
    got = {(b.split(" (")[0], h, st) for b, h, st in rows}
    need(got == want, f"report checkout table differs from measurements: {sorted(got ^ want)}")
    return check_links(text, exists)


def mode_contract():
    sha, d = load()
    facts = check(sha, d)
    text = inside(REPORT).read_text(encoding="utf-8")
    n = check_report(text, facts, Path.exists)
    print(f"contract: PASS ({n} exact evidence links, checkout table matches measurements)")


def mode_security():
    text = inside(REPORT).read_text(encoding="utf-8")
    raw = re.findall(r"(?<![\w/])[A-Za-z]:[\\/]\S*", text)
    need(not raw, f"raw absolute paths in report: {raw[:3]}")
    need(not re.search(r"(?i)(api[_-]?key|password|token)\s*[:=]\s*\S{8,}|BEGIN [A-Z ]*PRIVATE KEY", text),
         "secret-like content in report")
    src = Path(__file__).read_text(encoding="utf-8")
    banned = [m for m in ("subprocess", "socket", "urllib", "http.client", "os.system", "shutil")
              if re.search(rf"^\s*(import|from)\s+{re.escape(m)}", src, re.M)]
    need(not banned, f"checker imports banned modules: {banned}")
    for bad in ("../../outside.json", "C:/Windows/win.ini"):
        try:
            inside(bad)
        except Fail as e:
            print(f"  neg traversal {bad}: rejected ({e})")
            continue
        raise Fail(f"traversal {bad} accepted")
    print("security: PASS (no raw paths/secrets in report, no process/network imports, traversal refused)")


if __name__ == "__main__":
    modes = {"test": mode_test, "contract": mode_contract, "security": mode_security}
    if len(sys.argv) != 2 or sys.argv[1] not in modes:
        sys.exit(__doc__)
    try:
        modes[sys.argv[1]]()
    except (Fail, KeyError, ValueError, OSError) as e:
        print(f"{sys.argv[1]}: FAIL {type(e).__name__}: {e}")
        sys.exit(1)
