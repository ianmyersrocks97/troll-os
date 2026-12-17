"""W21 / v2 replacement for the 29 size-only public HIVE notes.

Read only fixed public destinations from W21. No site Git, parsing website
content, evaluation, browser, live requests, device or APK operations.
The historical receipt stays immutable. No new historical claim.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scaffold.website.test_static_preview import SITE, canonical, page, read, require

PACKETS = ROOT / "ledger/overseer/packets"
PREVIOUS = "W21/a1/s9-public-links.json"
SITE_BASE = "W00/a1/observed.json"
WITNESS = "HX-MASTER/a1/w21.json"
COUNTS = "HX-MASTER/a2/route-counts.json"
PINS = {
    SITE_BASE: "645084316b38777b8e6ed63c078a8274f7a20cd08b4dbf48b8c3088b717a28e9",
    PREVIOUS: "3aa94e44b5f5b6e31555f7c68a8623d7bae14db78197cd6f4775eef1a27d5629",
    WITNESS: "0bfe88f5def4df1c058696204ba90475a278e85be92ab31f0f14d358608833c2",
    COUNTS: "17d994805975cb6415d9763000917fb45341a6c9d2c5936f8ac3dbadc9abfbb0",
}
HEAD = "37e507d47c7170b6e29d3366ca5daaa42a18f131"
SITE_ROOT = "D:/Repos/mominc-mbs.github.io"
RECEIPT = ROOT / "receipts/g1_asset_baseline_v2.json"


def digest(raw):
    return sha256(raw).hexdigest()


def guard():
    for path in (ROOT, PACKETS.parent, *((PACKETS / x).parent for x in PINS)):
        require(not os.path.lexists(path / "STOP"), "stopped")


def packet(name):
    # Only these two packet files are checked out as uniform CRLF in some
    # Windows worktrees. Never normalize an asset or the later witness.
    raw = (PACKETS / name).read_bytes()
    if digest(raw) != PINS[name] and name in (SITE_BASE, PREVIOUS):
        text = raw.replace(b"\r\n", b"\n")
        require(raw == text.replace(b"\n", b"\r\n"), "mixed packet endings")
        raw = text
    require(digest(raw) == PINS[name], "historical packet mismatch")
    return json.loads(raw)


def approved_inputs():
    base, original, audit, counts = (packet(k) for k in (SITE_BASE, PREVIOUS, WITNESS, COUNTS))
    require(SITE.as_posix() == SITE_ROOT == base["site"] and base["hostname"] == "mominc.online",
            "unexpected source")
    site, = [row for row in base["repos"] if row["root"] == SITE_ROOT]
    require(site["head"] == HEAD and site["dirty"] is False and site["branch"] == "ship-haunt-v7",
            "site witness changed")
    later = audit["result"]
    require(audit["exit"] == 0 and later["root"].replace("\\", "/") == SITE_ROOT
            and later["previous_sha256"] == counts["inputs"] == PINS[PREVIOUS]
            and counts["prior"] == PINS[WITNESS] and counts["exit"] == 0
            and counts["counts"] == dict(found=56, size_matches=56, earlier_available=27,
                                         earlier_match=27, last_session_match=56),
            "unbound witness")
    return original, later


def routes(original, witness):
    public = original["public_targets"]
    active = original["active_game_routes"]
    inventory = public | active
    checked = {row["path"]: row for row in witness["targets"]}
    require(len(public) == 55 and len(active) == 5
            and len(inventory) == len(witness["targets"]) == len(checked) == 56
            and inventory.keys() == checked.keys()
            and all(public[key] == active[key] for key in public.keys() & active.keys()),
            "route set mismatch")
    files = {}
    for route in sorted(inventory):
        raw, seen = inventory[route], checked[route]
        name = page(route)
        size, first, sha = raw["bytes"], raw["sha256"], seen["sha256"]
        note = bool(re.fullmatch(r"/hive/notes/[A-Za-z0-9_-]+/", route))
        require((first is None) == note and note == name.startswith("hive/notes/")
                and raw["found"] is seen["found"] is seen["size_equal"] is True
                and type(size) is int and 0 < size == seen["bytes"] <= 131072
                and re.fullmatch("[0-9a-f]{64}", sha)
                and seen["previous"] == first and (note or first == sha)
                and seen["hash_equal"] is (None if note else True), "route provenance mismatch")
        require(files.setdefault(name, (size, sha)) == (size, sha), "conflicting destination aliases")
        yield route, name, size, sha, note


def capture():
    guard()
    original, witness = approved_inputs()
    approved = list(routes(original, witness))
    files = {name for _, name, *_ in approved}
    require(len(files) == 55 and sum(note for *_, note in approved) == 29, "unexpected inventory")
    rows, replacements = [], []
    for route, name, size, expected, note in approved:
        guard()
        raw = read(SITE / name, expected, size)
        actual = digest(raw)
        require(len(raw) == size and actual == expected, "asset bytes changed")
        # Keep the route as an opaque binding. Do not copy public notes,
        # individual page names, query parameters or any workspace context.
        row = dict(route_sha256=digest(route.encode("ascii")), bytes=size, sha256=actual)
        rows.append(row)
        if note:
            replacements.append(row)
    guard()
    return dict(schema="hexgenie.w21.public-assets/v2", work_id="W21-ASSET-REBASE",
                disposition="EXTEND", status="LOCAL_REPLACEMENT_VERIFIED",
                source_site_w00_commit=HEAD, historical_inputs=PINS,
                observations=dict(w21=original["utc"], later_witness=witness["utc"]),
                checked=dict(routes=len(rows), files=len(files), original_digests=27,
                             original_size_only=29, later_raw_matches=len(rows),
                             replacement_digests=len(replacements)),
                all_routes_sha256=digest(canonical(rows)), replacement=replacements,
                live="NOT_RUN", browser="NOT_RUN", apk="NOT_RUN", device="NOT_RUN",
                scope="Owner-approved replacement for size-only records. Historical W21 nulls remain unknown.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare the new v2 receipt")
    args = parser.parse_args()
    try:
        value = capture()
        raw = json.dumps(value, indent=2) + "\n"
        if args.check:
            require(RECEIPT.read_text(encoding="utf-8") == raw, "replacement baseline mismatch")
            print("PASS W21 v2 | 56 routes | 55 distinct files | 29 replacement digests | local only")
        else:
            print(raw, end="")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(json.dumps(dict(status="EVIDENCE_REJECTED", error=type(exc).__name__)))
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
