"""W02: verify pinned design inputs, rehearse in memory, emit only after rollback."""
import csv
import io
import json
import re
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKET = "ledger/overseer/packets/W02/a1/"
CSV = "catalog/HIVE_catalog_620_flagged_v2.csv"
PINS = {
    CSV: "81db63e5a176721b4f42cdc749f71877553788736ea2792e579b3af90230caae",
    "catalog-input.md": "67797bfeeca0787bdfc3a36f69925439d92cdb8157aa8c3ad9d7aba35ed008c3",
    "provenance.json": "e350109f88633cfe6a70c87866131feafd3dad552a319d8b994286c32bb78e64",
    "operation-contract.md": "858e4b1613d390c971ffb5807a0a3a62fc7ca0d5662260d25558c07ba60ddeb7",
    "contract-hashes.json": "53a339c62db3acb1a24abda69f331c666a63e6ab5c3d30e8b71ad33e90a18fba",
}
# Independent reference from Appendix A (not CSV), B, C and E, sorted triples.
EDGES_SHA = "a8914442c43cc96278fa0f35d70fc4c73c556421c783d21887fe250d8ecb7529"
DESIGN_SHA = "e0df3ca9b500c9b19b737fdf730e1c069fb329feb20fd56b178ac29430688b17"
EVIDENCE_SHA = "383b8b3e9cdf714a4c166e0e56072226a3d591c8928dfc72a67cc2aa3e371586"


def encode(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def digest(value):
    return sha256(encode(value).encode()).hexdigest()


def require(ok, error):
    if not ok:
        raise ValueError(error)


def checked_text(name, raw):
    data = raw.replace(b"\r\n", b"\n")
    require(sha256(data).hexdigest() == PINS[name], f"source digest mismatch: {name}")
    return data.decode("utf-8")


def load():
    files = {}
    for name in PINS:
        path = ROOT / (name if name == CSV else PACKET + name)
        require(path.resolve(strict=True) == path, "unexpected source location")
        files[name] = checked_text(name, path.read_bytes())
    return files


def targets(expression, prefix, width):
    for token in expression.split(","):
        bounds = token.split("\u2013")
        require(len(bounds) <= 2 and all(re.fullmatch(rf"[0-9]{{{width}}}", x)
                                         for x in bounds), "malformed range")
        start, stop = int(bounds[0]), int(bounds[-1])
        require(start <= stop, "reversed range")
        for n in range(start, stop + 1):
            yield f"{prefix}{n:0{width}d}"


def project(files):
    provenance = json.loads(files["provenance.json"])
    require(provenance["slice_sha256"] == PINS["catalog-input.md"]
            and provenance["catalog_sha256"] == PINS[CSV], "provenance mismatch")
    # Preserve original member line numbers. The slice is pinned to lines 174..1003.
    lines = dict(enumerate(files["catalog-input.md"].splitlines(), 174))

    def fields(line):
        return [s.strip() for s in lines[line].split("|")[1:-1]]

    records, edges = {}, []

    def insert(key, expected, kind, payload):
        require(key == expected and key not in records, f"invalid or repeated ID at {expected}")
        records[key] = (kind, payload)

    csv_rows = list(csv.DictReader(io.StringIO(files[CSV]), strict=True))
    require(len(csv_rows) == 620, "catalog size")
    for n, row in enumerate(csv_rows, 1):
        key, title, level, route, io_pair, proof, tracks = fields(179 + n)
        require((key, title, tracks) == (row["id"], row["capability"], row["research_tracks"]),
                f"S06 and v2 differ at row {n}")
        s06 = dict(level_resources=level, route_family=route, input_output=io_pair,
                   minimum_proof=proof, capability=title, research_tracks=tracks, id=key)
        insert(key, f"HIVE-{n:03}", "masters", dict(s06=s06, v2=row))
        edges.extend(("catalog_tracks", key, t) for t in row["research_tracks"].split(", "))

    for n, line in enumerate(range(902, 979), 13):
        key, topic = lines[line].removeprefix("- ").split(" \u2014 ", 1)
        title, priority = topic.split(" \u00b7 ")
        insert(key, f"T{n}", "tracks", dict(title=title, priority=priority))
    for n, line in enumerate(range(819, 899), 501):
        key, title, disposition, refs, delta = fields(line)
        insert(key, f"ALT:HIVE-{n}", "aliases", dict(title=title, disposition=disposition,
               master_targets=refs, integration_delta=delta))
        edges.extend(("alias_masters", key, t) for t in targets(refs, "HIVE-", 3))
    for n, line in enumerate(range(986, 1004), 49):
        key, title, collision, refs, delta = fields(line)
        require(collision == records[f"T{n}"][1]["title"], "same-number track mismatch")
        insert(key, f"ALT:T{n}", "alternate_tracks", dict(title=title, collision=collision,
               master_targets=refs, integration_delta=delta))
        edges.extend(("alt_tracks", key, t) for t in targets(refs, "T", 2))
    for n, line in enumerate(range(805, 812), 621):
        alias, key, name = fields(line)
        require(records[alias][1].get("disposition") == "A", "invalid proposal alias")
        insert(key, f"HIVE-{n}", "conditional", dict(alias=alias, name=name, active=False))
        edges.append(("proposals", alias, key))

    notes = dict(sha256_lf=PINS.copy(), provenance=provenance,
                 recorded_s02={"815": lines[815], "982": lines[982]},
                 licensing_owner="T79", long_work_continuity="T64",
                 site_visible=False, actor=None, authority=None, runtime_admissions=[],
                 live_entries_inspected=False, production_activation=False)
    return json.loads(files["contract-hashes.json"]), records, sorted(edges), notes


def preflight(existing, records, edges, notes):
    # The same ID can legitimately occur in multiple domains. Historical revocations
    # are a sequence, including repeated references with no implementation digest.
    for domain in ("contracts", "typed_ids", "operations", "seed_ids", "revocation_references"):
        ids = [r["id"] if isinstance(r, dict) else r for r in existing[domain]]
        require(records.keys().isdisjoint(ids), f"ID collision with {domain}")
        if domain != "revocation_references":
            require(len(ids) == len(set(ids)), f"duplicate in {domain}")
    require(digest(existing) == EVIDENCE_SHA, "existing evidence changed")
    require(digest((records, notes)) == DESIGN_SHA, "design or scope changed")
    require(digest(edges) == EDGES_SHA, "source links changed")


def snapshot(db):
    evidence = {k: json.loads(v) for k, v in db.execute("SELECT * FROM evidence")}
    records = {k: (kind, json.loads(v)) for k, kind, v in db.execute("SELECT * FROM records")}
    edges = list(db.execute("SELECT * FROM links ORDER BY relation, src, dst"))
    notes = {k: json.loads(v) for k, v in db.execute("SELECT * FROM notes")}
    return evidence, records, edges, notes


def summary(state):
    existing, records, edges, _ = state
    return dict(evidence_sha256=digest(existing), snapshot_sha256=digest(state),
                evidence_counts={k: len(v) for k, v in existing.items() if not isinstance(v, str)},
                records=len(records), links=len(edges),
                record_counts=Counter(kind for kind, _ in records.values()),
                link_counts=Counter(rel for rel, _, _ in edges))


def grouped(rows):
    result = {}
    for rel, src, dst in rows:
        result.setdefault(rel, {}).setdefault(src, []).append(dst)
    return result


def verify_links(index, reverse=False):
    triples = [(rel, dst, src) if reverse else (rel, src, dst)
               for rel, sources in index.items() for src, targets in sources.items()
               for dst in targets]
    require(digest(sorted(triples)) == EDGES_SHA, "emitted links changed")


def rehearse(existing, records, edges, notes):
    preflight(existing, records, edges, notes)
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            PRAGMA temp_store = MEMORY;
            PRAGMA foreign_keys = ON;
            CREATE TABLE evidence(domain TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE notes(name TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE records(id TEXT PRIMARY KEY, kind TEXT, value TEXT);
            CREATE TABLE links(relation TEXT, src TEXT REFERENCES records,
                               dst TEXT REFERENCES records, PRIMARY KEY(relation,src,dst));
        """)
        db.executemany("INSERT INTO evidence VALUES (?,?)",
                       ((k, encode(v)) for k, v in existing.items()))
        db.commit()
        before = snapshot(db)
        require(before == (existing, {}, [], {}), "baseline drift")
        db.execute("BEGIN")
        try:
            db.executemany("INSERT INTO notes VALUES (?,?)",
                           ((k, encode(v)) for k, v in notes.items()))
            db.executemany("INSERT INTO records VALUES (?,?,?)",
                           ((key, kind, encode(data)) for key, (kind, data) in records.items()))
            db.executemany("INSERT INTO links VALUES (?,?,?)", edges)
            staged = snapshot(db)
            require(staged == (existing, records, edges, notes), "staging drift")
            forward = grouped(staged[2])
            reverse = grouped(db.execute("SELECT relation,dst,src FROM links ORDER BY 1,2,3"))
            verify_links(forward)
            verify_links(reverse, reverse=True)
        finally:
            db.rollback()
        restored = snapshot(db)
        require(restored == before, "rollback drift")

    design = {}
    for key, (kind, value) in staged[1].items():
        design.setdefault(kind, {})[key] = value
    v2 = [entry["v2"] for entry in design["masters"].values()]
    return dict(mode="dry-run", scope=staged[3], existing=staged[0], design=design,
                families=len({r["family"] for r in v2}), changed=sum(bool(r["v2_change"]) for r in v2),
                dispositions=Counter(a["disposition"] for a in design["aliases"].values()),
                forward=forward, reverse=reverse, links_sha256=EDGES_SHA,
                rollback=dict(before=summary(before), staged=summary(staged), restored=summary(restored)))


if __name__ == "__main__":
    if sys.argv[1:] != ["dry-run"]:
        sys.exit("usage: catalog_migration.py dry-run")
    print(encode(rehearse(*project(load()))))
