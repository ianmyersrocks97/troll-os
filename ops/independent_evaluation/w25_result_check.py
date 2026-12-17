#!/usr/bin/env python3
"""Check the ONE result line from `custodian.py --sealed` before you send it back.

This is the genuine W25 return contract (docs/genesis-1217/IAN-EVALUATION.md sections 6-7;
schema `hexgenie.w25.private-score.v1`). It is exact-span scoring, NOT W03 ratings.
Reads only the file/pipe you name (your own result line), prints a verdict with no case data.
It cannot grant admission and cannot prove custody or independence.

  python3 -I w25_result_check.py result.json --corpus-sha <CORPUS_SHA>
  python3 -I w25_result_check.py result.json --rehearsal

Exit 0 = contract-valid, 2 = problems listed.
"""
import argparse
import hashlib
import json
import re
import sys

SCHEMA = "hexgenie.w25.private-score.v1"
# Public pins from IAN-EVALUATION.md section 4 (runner hash = custodian.py of kit s14).
PINS = {
    "policy": "c105c7f47a8ffc8002e009be3ac72753290008eadcfee1b68b86eb99ef87ce6a",
    "implementation": "2c4fc9ddf5aa52eee8ea50c48259aba7866ddeac123b7740223a804d9305d94f",
    "runner": "6eb2da30861d2776cdecbff1d2c11e739834e2ca66153dcbefb1e41e32348474",
    "rule": "34627e3242f2ca21f540951cb5376600aebba58675654dd5f61e860c6948bffa",
}
HEX = re.compile(r"^[0-9a-f]{64}$")
ARM = {"calls", "exact", "wrong", "unavailable"}


def encode(o):
    return json.dumps(o, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _int(v):
    return type(v) is int and v >= 0


def check(line, corpus_sha=None, rehearsal=False):
    problems = []
    try:
        o = json.loads(line)
    except ValueError:
        return {"valid": False, "problems": ["not_json"], "admission": False}
    if not isinstance(o, dict) or set(o) != {"schema", "rehearsal", "admission", "case_count", "metrics", "hashes", "result_sha256"}:
        return {"valid": False, "problems": ["top_level_keys"], "admission": False}
    if o["schema"] != SCHEMA:
        problems.append("schema")
    if o["admission"] is not False:
        problems.append("admission_not_false")
    if o["rehearsal"] is not rehearsal:
        problems.append("rehearsal_flag_mismatch")
    n = o["case_count"]
    if not _int(n) or not (n == 10 if rehearsal else 20 <= n <= 1000):
        problems.append("case_count")
        n = None
    m = o["metrics"]
    fav = None
    if not isinstance(m, dict) or set(m) != {"baseline", "selected", "wins", "regressions", "tied", "unknown", "exact_delta"}:
        problems.append("metrics_keys")
    else:
        for arm in ("baseline", "selected"):
            a = m[arm]
            if not (isinstance(a, dict) and set(a) == ARM and all(_int(a[k]) for k in ARM)
                    and a["calls"] == a["exact"] + a["wrong"] + a["unavailable"] and (n is None or a["calls"] == n)):
                problems.append("metrics_" + arm)
        if not all(_int(m[k]) for k in ("wins", "regressions", "tied", "unknown")):
            problems.append("metrics_counts")
        else:
            if n is not None and m["wins"] + m["regressions"] + m["tied"] + m["unknown"] != n:
                problems.append("metrics_pair_total")
            if type(m["exact_delta"]) is not int or m["exact_delta"] != m["wins"] - m["regressions"]:
                problems.append("metrics_exact_delta")
            fav = m["exact_delta"] > 0 and m["regressions"] == 0 and m["unknown"] == 0
    h = o["hashes"]
    if not isinstance(h, dict) or set(h) != {"corpus", "policy", "implementation", "runner", "rule"} \
            or not all(isinstance(v, str) and HEX.match(v) for v in h.values()):
        problems.append("hashes_shape")
    else:
        problems += ["pin_mismatch_" + k for k in PINS if h[k] != PINS[k]]
        if not rehearsal:
            if corpus_sha is None:
                problems.append("corpus_sha_not_supplied")
            elif h["corpus"] != corpus_sha:
                problems.append("corpus_sha_mismatch")
    d = o["result_sha256"]
    body = {k: v for k, v in o.items() if k != "result_sha256"}
    digest_ok = isinstance(d, str) and bool(HEX.match(d)) and hashlib.sha256(encode(body)).hexdigest() == d
    if not digest_ok:
        problems.append("result_digest")
    return {"valid": not problems, "problems": problems, "digest_ok": digest_ok, "admission": False,
            "favorable_development_observation": bool(fav) if not problems else None,
            "note": "integrity/shape only; no run here grants admission and custody/independence are not checked"}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("path", help="file holding the single result line, or - for stdin")
    ap.add_argument("--corpus-sha", help="CORPUS_SHA recorded before the sealed run (required unless --rehearsal)")
    ap.add_argument("--rehearsal", action="store_true", help="expect the public rehearsal line")
    a = ap.parse_args(argv)
    raw = sys.stdin.buffer.read(1 << 20) if a.path == "-" else open(a.path, "rb").read(1 << 20)
    lines = [ln for ln in raw.decode("utf-8", "replace").splitlines() if ln.strip()]
    r = check(lines[0], a.corpus_sha, a.rehearsal) if len(lines) == 1 else \
        {"valid": False, "problems": ["need_exactly_one_line"], "admission": False}
    print(json.dumps(r, sort_keys=True))
    return 0 if r["valid"] else 2


if __name__ == "__main__":
    sys.exit(main())
