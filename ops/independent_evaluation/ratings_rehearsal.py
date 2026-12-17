#!/usr/bin/env python3
"""W03 human-rating REHEARSAL helper. It is NOT a W03 return and grants no admission.

The public repo defines no W03 human-ratings aggregate return contract (run `missing`).
reports/W03_RUBRIC.md: score stays None, example thresholds "carry no operational authority",
"no human authorization path"; IAN-EVALUATION.md section 8: no offline ratings validator exists.
So this tool only validates a file in OUR OWN rehearsal shape (below) and prints a clearly
labelled draft summary. Nothing here may be sent back as a W03 or W25 result.

Rehearsal input: JSON array, <= 8 MiB, records with exactly {"item": str, "reviewer": str, "grade": int}.
`--scale-max` (default 2, the W03_RUBRIC example 0/1/2) is an example control, not a project fact.
Output never contains item ids, reviewer names or any per-record value; errors give a code and
record index only. Reads one input; writes nothing unless --out (create-only, *.rehearsal-draft.json).
"""
import argparse
import hashlib
import json
import sys
from fractions import Fraction
from itertools import combinations
from pathlib import Path

SCHEMA = "hexgenie.w03.rating-rehearsal-draft.v0"  # ours; NOT a project schema
MAX_BYTES, MAX_RECORDS = 8 * 1024 * 1024, 100_000
MISSING = [
    "No named W03 human-rating return schema or version (only W25 `hexgenie.w25.private-score.v1` exists, and it carries exact-span scores, not ratings).",
    "No authoritative rating scale or rubric: 0/1/2 city coverage/support grades are 'example controls' in reports/W03_RUBRIC.md.",
    "No authoritative aggregate metrics or thresholds: the 80/75/75/20 bounds are labelled examples with no operational authority.",
    "No definition of reviewer roles and count, anchor items, pairing, cohorts, held-out provenance, or maximum evidence ages for a genuine run.",
    "No policy / rubric / calibration version pins or canonical encoding + digest rule for a ratings return.",
    "No rule stating what may leave Ian's device for ratings (W25 allows only counts and hashes; nothing equivalent is stated for W03).",
    "No identity, independence or custody confirmation path for raters ('There is no human authorization path here').",
    "No offline ratings validator or importer in the kit (IAN-EVALUATION.md section 8), and no admission path: W03 rubric status is NOT_RUN.",
]


class Reject(Exception):
    def __init__(self, code, index=None):
        super().__init__(code)
        self.code, self.index = code, index


def encode(o):
    return json.dumps(o, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _pairs(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise Reject("duplicate_key")
        d[k] = v
    return d


def _bad_const(_):
    raise Reject("not_json")


def parse(raw, scale_max):
    """bytes -> list of (item, reviewer, grade). Raises Reject(code, index) without echoing values."""
    if not 1 <= scale_max <= 100:
        raise Reject("bad_scale_max")
    if len(raw) > MAX_BYTES:
        raise Reject("too_large")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_bad_const)
    except UnicodeDecodeError:
        raise Reject("not_utf8")
    except RecursionError:
        raise Reject("not_json")
    except ValueError:
        raise Reject("not_json")
    if not isinstance(data, list):
        raise Reject("not_array")
    if not data or len(data) > MAX_RECORDS:
        raise Reject("record_count")
    out, seen = [], set()
    for i, r in enumerate(data):
        if not isinstance(r, dict):
            raise Reject("record_not_object", i)
        if set(r) != {"item", "reviewer", "grade"}:
            raise Reject("record_keys", i)
        item, rev, g = r["item"], r["reviewer"], r["grade"]
        if not isinstance(item, str) or not 1 <= len(item) <= 128:
            raise Reject("item", i)
        if not isinstance(rev, str) or not 1 <= len(rev) <= 64:
            raise Reject("reviewer", i)
        if type(g) is not int or not 0 <= g <= scale_max:
            raise Reject("grade", i)
        if (item, rev) in seen:
            raise Reject("duplicate_pair", i)
        seen.add((item, rev))
        out.append((item, rev, g))
    return out


def _frac(f):
    return None if f is None else "%d/%d" % (f.numerator, f.denominator)


def aggregate(recs, scale_max, input_sha256):
    by_item, by_rev = {}, {}
    for item, rev, g in recs:
        by_item.setdefault(item, {})[rev] = g
        by_rev.setdefault(rev, {})[item] = g
    hist = [0] * (scale_max + 1)
    for _, _, g in recs:
        hist[g] += 1
    n_items, revs = len(by_item), sorted(by_rev)
    rates = []
    for a, b in combinations(revs, 2):
        both = set(by_rev[a]) & set(by_rev[b])
        if both:
            rates.append(Fraction(sum(by_rev[a][k] == by_rev[b][k] for k in both), len(both)))
    obj = {
        "schema": SCHEMA, "rehearsal_draft": True, "genuine_return": False, "admission": False,
        "contract": None, "score": None,
        "reason": "no genuine W03 ratings return contract exists; run `missing`. Do not return this.",
        "input_sha256": input_sha256,
        "scale": {"min": 0, "max": scale_max, "authority": "example control only"},
        "counts": {"records": len(recs), "items": n_items, "reviewers": len(revs),
                   "complete_items": sum(len(v) == len(revs) for v in by_item.values())},
        "grade_histogram": hist,
        "min_reviewer_coverage": _frac(Fraction(min(len(v) for v in by_rev.values()), n_items)),
        "pair_agreement": {"pairs_compared": len(rates), "min": _frac(min(rates, default=None)),
                           "max": _frac(max(rates, default=None))},
    }
    obj["draft_sha256"] = hashlib.sha256(encode(obj)).hexdigest()
    return obj


def read_input(path):
    if path == "-":
        return sys.stdin.buffer.read(MAX_BYTES + 1)
    with open(path, "rb") as fh:
        return fh.read(MAX_BYTES + 1)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("missing", help="print the facts the project has not supplied")
    ag = sub.add_parser("aggregate", help="validate + summarise a rehearsal file as a labelled draft")
    ag.add_argument("path", help="rehearsal JSON file, or - for stdin")
    ag.add_argument("--scale-max", type=int, default=2)
    ag.add_argument("--out", help="create-only; name must end .rehearsal-draft.json")
    a = ap.parse_args(argv)
    if a.cmd == "missing":
        print(json.dumps({"genuine_contract": None, "missing": MISSING}, indent=2))
        return 0
    try:
        if a.out and not a.out.endswith(".rehearsal-draft.json"):
            raise Reject("out_name")
        raw = read_input(a.path)
        draft = aggregate(parse(raw, a.scale_max), a.scale_max, hashlib.sha256(raw).hexdigest())
        text = encode(draft).decode("utf-8")
        if a.out:
            with open(a.out, "x", encoding="utf-8", newline="\n") as fh:
                fh.write(text + "\n")
        print(text)
        return 0
    except Reject as e:
        err = {"status": "REJECTED", "admission": False, "code": e.code}
        if e.index is not None:
            err["record_index"] = e.index
        print(json.dumps(err), file=sys.stderr)
        return 2
    except OSError:
        print(json.dumps({"status": "REJECTED", "admission": False, "code": "io"}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
