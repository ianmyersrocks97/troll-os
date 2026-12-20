"""Read-only HIVE-001..500 inventory. Mapping, bindings and task evidence are separate facts."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scaffold.adapters_factory import catalog_registry as catalog
from scaffold.v4_governance import verifier_calibration as vc
from scaffold.learning import router_dataset as routing
from tools.local_report import save_new

STAGE = Path("docs/genesis-1217/stage0")
TABLE = STAGE / "CAPABILITY_500_TO_40_MAP.md"
LEDGER = STAGE / "CAPABILITY_LEDGER.md"
CSV = Path("catalog/HIVE_catalog_620_flagged_v2.csv")
# Ordered [id, name, level, architecture] cells from the approved S07 source.
SOURCE_ROWS_SHA256 = "19fc3478002cf729699add800c4e61c415a9eaf875c881c57d709232ee5200fc"
# All primary and secondary assignments, domains and the speech-only restriction.
MAP_ROWS_SHA256 = "bd57701f4ea53a42bb608e1558b84e8abadd3392546f2aa4483724a2b96c3f73"
IDS = tuple(f"HIVE-{n:03d}" for n in range(1, 501))
RANKS = set(range(1, 41))
LEVELS = {"L1": 86, "L2": 44, "L3": 225, "L4": 22, "L5": 70, "L6": 53}
EVIDENCE = ("proposed", "connected", "demonstrated", "repeatably verified")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def split(line, n):
    cells = [c.strip() for c in line.strip("|").split("|")]
    require(len(cells) == n and all(cells), "missing or extra column")
    return cells


def rank_rows(text, width):
    rows = [split(line, width) for line in text.splitlines() if re.match(r"^\| \d+ \|", line)]
    by_rank = {int(row[0]): row[1:] for row in rows}
    require(set(by_rank) == RANKS and len(rows) == len(RANKS), "missing or duplicate primary rank")
    return by_rank


def inventory(mapping, ledger, entries, *, source=None):
    """Validate against the original IDs, the rank summary, the ledger and the live catalog."""
    summary = rank_rows(mapping, 9)
    ranks = rank_rows(ledger, 8)
    selected = [line for line in mapping.splitlines() if line.startswith("| HIVE-")]
    rows = [split(line, 8) for line in selected]
    require(tuple(row[0] for row in rows) == IDS, "exactly HIVE-001 to HIVE-500 in order required")
    original = [[r[0], r[2], r[3], r[4]] for r in rows]
    canonical = json.dumps(original, ensure_ascii=False, separators=(",", ":")).encode()
    require(digest(canonical) == SOURCE_ROWS_SHA256, "source capability or level drift")
    if source is not None:
        actual = [split(l, 5)[:4] for l in source.splitlines() if re.match(r"^\| HIVE-\d{3} \|", l)]
        require(original == actual, "S07 source differs from the approved rows")
    require(digest(("\n".join(selected) + "\n").encode()) == MAP_ROWS_SHA256,
            "review changed rank mappings and limits before updating the map pin")
    by_id = {e["id"]: e for e in entries}
    require(len(by_id) == len(entries) and set(IDS) <= by_id.keys(), "missing or duplicate catalog ID")
    require(Counter(row[3] for row in rows) == LEVELS, "layer totals changed")
    rank_counts = Counter()
    items = {}
    for key, domain, title, level, architecture, rank, name, secondary in rows:
        rank = int(rank)
        rank_counts[rank, level] += 1
        row = by_id[key]
        require((row["capability"], row["level"]) == (title, level), f"{key} catalog mismatch")
        require(rank in ranks and name == ranks[rank][0], f"{key} wrong rank name")
        items[key] = {
            "capability": title, "level": level, "domain": domain, "rank": rank, "secondary": secondary,
            "minimum_proof": row["minimum_proof"], "catalog_route_updated": row["example_route"] != architecture,
            "binding": "unmapped", "direct_evidence": "NOT_RUN",
        }
    groups = []
    for rank in sorted(RANKS):
        name, mapped, _, _, _, evidence, _ = ranks[rank]
        require(evidence in EVIDENCE, f"rank {rank} unknown evidence")
        bins = [rank_counts[rank, level] for level in LEVELS]
        require(summary[rank] == [name, str(sum(bins)), *map(str, bins)] and mapped == str(sum(bins)),
                f"rank {rank} totals or title mismatch")
        groups.append(dict(rank=rank, name=name, count=int(mapped), rank_evidence=evidence))
    return groups, items


def attach_bindings(items, result):
    """Use the project's existing resolver. Callable presence never promotes a capability."""
    live = {x["id"]: x["callable_ref"] for x in result["verified_entries"]}
    broken = {x["id"] for x in result["failed_bindings"]}
    require(len(live) == len(result["verified_entries"]) and len(broken) == len(result["failed_bindings"]),
            "duplicate binding result")
    require(not (live.keys() & broken), "conflicting binding results")
    require(live.keys() | broken == catalog.CATALOG_BINDINGS.keys(), "partial binding check")
    for key in items:
        if key in live:
            require(live[key] == catalog.CATALOG_BINDINGS[key]["callable_ref"], "stale callable")
            items[key].update(binding="resolved", callable_ref=live[key])
        elif key in broken:
            items[key].update(binding="failed")


def build(root=ROOT, *, source=None, field=None):
    mapping = (root / TABLE).read_text(encoding="utf-8-sig")
    ledger = (root / LEDGER).read_text(encoding="utf-8-sig")
    groups, items = inventory(mapping, ledger, catalog.load_catalog_rows(root / CSV), source=source)
    resolution = catalog.verify_catalog_bindings(csv_path=root / CSV)
    attach_bindings(items, resolution)
    summary = {
        "mapped": len(items), "ranks": len(groups),
        "levels": dict(Counter(i["level"] for i in items.values())),
        "rank_evidence": dict(Counter(g["rank_evidence"] for g in groups)),
        "bindings": dict(Counter(i["binding"] for i in items.values())),
        "catalog_routes_updated": sum(i["catalog_route_updated"] for i in items.values()),
        "direct_evidence": dict(Counter(i["direct_evidence"] for i in items.values())),
    }
    return {
        "schema": "hexgenie.capabilities.v1", "summary": summary, "ranks": groups, "capabilities": items,
        "catalog_gate": resolution["gate_passed"], "source_rows_sha256": SOURCE_ROWS_SHA256,
        "field_evidence": field if field is not None else field_evidence(),
        "source_files": {p.as_posix(): digest((root / p).read_text(encoding="utf-8-sig").encode())
                         for p in (TABLE, LEDGER, CSV)},
    }


def read_snapshot(path, query):
    """Use one immutable, closed SQLite snapshot. Never open the live coordinator by default."""
    import sqlite3
    from contextlib import closing
    from scaffold.v4_governance.sqlite_ledger import assert_local_sqlite_path

    p = assert_local_sqlite_path(Path(path).absolute())
    vc._reject_links(p)
    require(p.is_file(), "snapshot missing")
    for suffix in ("-wal", "-journal"):
        other = p.with_name(p.name + suffix)
        require(not other.exists() or other.stat().st_size == 0, "use a checkpointed snapshot")
    with closing(sqlite3.connect(p.as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA trusted_schema = OFF")
        return [dict(r) for r in conn.execute(query)]


def episode_counts(db, public_key):
    from scaffold.v4_governance.episodes_and_reports import (
        DOMAIN_EPISODE, Ed25519Verifier, OUTCOMES, _episode_message)

    verifier = Ed25519Verifier(bytes.fromhex(public_key))
    rows = read_snapshot(db, "SELECT episode_id,task_id,capability_id,outcome,edit_diff,origin,ts_utc,signature "
                             "FROM episodes ORDER BY episode_id")
    unique = set()
    groups = set()
    declines = 0
    for ep in rows:
        require(ep["origin"] == "user" and ep["outcome"] in OUTCOMES, "invalid B1 origin or action")
        require(all(isinstance(ep[k], str) and ep[k].strip() for k in ("task_id", "capability_id", "signature")),
                "incomplete episode")
        sig = bytes.fromhex(ep["signature"])
        require(sig not in unique, "replayed episode")
        unique.add(sig)
        msg = _episode_message(ep["task_id"], ep["capability_id"], ep["outcome"], ep["edit_diff"], ep["ts_utc"])
        verifier.verify(DOMAIN_EPISODE, msg, ep["signature"])
        declines += routing._default_label_for_episode(ep) == "decline"
        groups.add(routing._default_group_for_episode(ep))
    return {"signed": len(unique), "declines": declines, "groups": len(groups)}


def adjudication_counts(db):
    # Evaluate each verifier separately. Never pool accepts to reach a confidence threshold.
    rows = read_snapshot(db, "SELECT a.verifier_id,a.case_id,a.builder_family,v.model_family,"
                             "a.verifier_verdict,a.ground_truth FROM adjudications a LEFT JOIN verifiers v "
                             "ON a.verifier_id=v.verifier_id ORDER BY a.verifier_id,a.case_id")
    stats = {}
    seen = set()
    for r in rows:
        require(all(isinstance(r[k], str) and r[k].strip() for k in
                    ("verifier_id", "case_id", "model_family", "builder_family")), "missing verifier metadata")
        require(all(type(r[k]) is int and r[k] in (0, 1) for k in ("verifier_verdict", "ground_truth")),
                "invalid verdict")
        verifier = r["verifier_id"]
        pair = (verifier, r["case_id"].strip())
        require(pair not in seen, "duplicate adjudication")
        seen.add(pair)
        counts = stats.setdefault(verifier, Counter())
        counts["all"] += 1
        if r["model_family"].strip().casefold() == r["builder_family"].strip().casefold():
            counts["dependent"] += 1
        elif r["verifier_verdict"]:
            counts["accepted"] += 1
            counts["error"] += 1 - r["ground_truth"]
    report = []
    for counts in stats.values():
        n, errors = counts["accepted"], counts["error"]
        upper = vc.clopper_pearson_upper(errors, n) if n else None
        valid = not counts["dependent"]
        report.append({
            "adjudicated": counts["all"], "independent_accepts": n, "dependent_rows": counts["dependent"],
            "false_accepts": errors, "upper_95": upper,
            "stage_5pct": valid and n >= vc.STAGE_5PCT_FLOOR and upper <= .05,
            "stage_1pct": valid and n >= vc.STAGE_1PCT_FLOOR and upper <= .01,
        })
    return report


def field_evidence(*, episodes=None, public_key=None, adjudications=None):
    """Only counts leave this function. Signing identifies the logger, not the human behind it."""
    require(bool(episodes) == bool(public_key), "supply both episode snapshot and trusted public key")
    floors = dict(signed=routing.MIN_EXAMPLES, declines=routing.MIN_DECLINES, groups=routing.MIN_SOURCE_GROUPS)
    human = dict(status="NOT_RUN", floors=floors, observed=None)
    if episodes:
        counts = episode_counts(episodes, public_key)
        ready = all(counts[k] >= floor for k, floor in floors.items())
        if counts["signed"]:
            human.update(status="BLOCKED", observed=counts,
                         reason="human_origin_review" if ready else "below_floor")
    verifiers = adjudication_counts(adjudications) if adjudications else []
    calibration = dict(status="BLOCKED" if verifiers else "NOT_RUN", verifiers=verifiers,
                       floors={"5pct": vc.STAGE_5PCT_FLOOR, "1pct": vc.STAGE_1PCT_FLOOR})
    if verifiers:
        calibration["reason"] = ("adjudication_provenance_review" if any(v["stage_1pct"] for v in verifiers)
                                 else "confidence_or_independence_requirement")
    return {"human_B1": human, "independent_adjudication": calibration}


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, help="cross-check the owner-supplied S07 Markdown")
    cli.add_argument("--episodes-db", type=Path, help="explicit checkpointed B1 SQLite snapshot")
    cli.add_argument("--episode-public-key", help="trusted raw episode verification key in hex")
    cli.add_argument("--verifier-db", type=Path, help="explicit checkpointed calibration SQLite snapshot")
    cli.add_argument("--out", type=Path, help="create a new local JSON report with all 500 rows")
    cli.add_argument("--id", help="show one HIVE-### by stable ID")
    args = cli.parse_args(argv)
    if args.id and args.id not in IDS:
        cli.error("unknown HIVE identifier")
    try:
        field = field_evidence(episodes=args.episodes_db, public_key=args.episode_public_key,
                               adjudications=args.verifier_db)
        report = build(source=args.source.read_text(encoding="utf-8-sig") if args.source else None, field=field)
        if args.out:
            save_new(report, args.out)
    except Exception as exc:
        # SQLite errors, task content, identities and signature material stay out of logs.
        print(f"Evidence check failed ({type(exc).__name__})", file=sys.stderr)
        return 2
    display = {k: report[k] for k in ("summary", "catalog_gate", "field_evidence")}
    if args.id:
        display[args.id] = report["capabilities"][args.id]
    print(json.dumps(display, indent=2, ensure_ascii=False))
    return 0 if report["catalog_gate"] is True else 1


if __name__ == "__main__":
    raise SystemExit(main())
