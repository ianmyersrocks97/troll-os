"""Distinguish complete recordings from missed T3 observations or late progress.

The exit code remains 1 when the combined check fails. The per-read diagnostics are
optional on the original run. No retry is substituted for a missed observation.
"""
from copy import deepcopy
from datetime import datetime
from pathlib import Path
import argparse
import json
import math
import re
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import soak_review as review
from soak_review import require, digest


def instant(s):
    d = datetime.fromisoformat(s)
    require(d.utcoffset().total_seconds() == 0, "Require UTC")
    return d


def overlaps(samples, left, right):
    subset = [(t, f) for t, f in samples if left <= t <= right]
    if len(subset) < 2:
        return None
    return {"observations": len(subset), "first_frame": subset[0][1],
            "last_frame": subset[-1][1], "advances": subset[-1][1] > subset[0][1]}


def explain(r, span):
    media = review.verify_recording(r, span)
    period = 15 if span == 1800 else 3
    pages = r["t3"] + [r["post"]]
    duration = r["wall_s"]
    start = instant(r["start"])
    require(len(r["t3"]) >= span // period and pages[0]["s"] <= 1
            and duration-.02 <= pages[-1]["s"] < duration+2
            and all(abs(p["s"]-i*period) <= 6 and p["s"] < duration
                    for i, p in enumerate(r["t3"]))
            and all(0 < y["s"]-x["s"] <= period+6 for x, y in zip(pages, pages[1:])),
            "Controller schedule incomplete")
    details = r.get("page_details")
    require(("observer_sha256" in r) == ("page_details" in r), "Missing detail record")
    if "page_details" in r:
        require(r["observer_sha256"] == digest((ROOT/"soak_watch.py").read_bytes())
                and isinstance(details, list) and len(details) == sum(p["owner"] is True for p in pages),
                "Observer mismatch")
    offset = 0
    misses = []
    for i, p in enumerate(pages):
        require(type(p["owner"]) is bool and type(p["page"]) is bool and (p["owner"] or not p["page"])
                and 0 <= p["seconds"] <= 6 and math.isfinite(p["s"]) and p["s"] >= 0
                and abs((instant(p["utc"])-start).total_seconds()-p["s"]) < 1, "Bad page sample")
        failure = "unrecorded" if p["owner"] else "owner check failed"
        if details is not None and p["owner"]:
            detail = details[offset]
            offset += 1
            res = detail["result"]
            require(0 <= detail["elapsed_s"] <= p["seconds"] + .04
                    and abs((instant(detail["utc"])-instant(p["utc"])).total_seconds()) <= p["seconds"]+.25
                    and type(detail["free_mib"]) is int and detail["free_mib"] > 0,
                    "Timing of detail")
            if set(res) == {"error"}:
                require(re.fullmatch("[A-Za-z_]{1,72}", res["error"]), "Error class")
                failure = res["error"]
            else:
                require(set(res) == {"http", "html", "t3"} and type(res["http"]) is int
                        and 100 <= res["http"] <= 599 and type(res["html"]) is bool
                        and type(res["t3"]) is bool, "Local response details")
                failure = "unexpected page or HTTP status"
            require((res == {"http": 200, "html": True, "t3": True}) == p["page"], "Page evidence mismatch")
        if not p["page"]:
            a, b = p["s"], p["s"] + p["seconds"]
            misses.append({"index": i, "utc": p["utc"], "owner": p["owner"], "seconds": p["seconds"],
                           "reason": failure, "sender": overlaps(r["transfer"][0], a, b),
                           "receiver": overlaps(r["transfer"][1], a, b)})
    controller_ok = not misses
    require(r["page_checks_met"] is controller_ok and r["verified"] is controller_ok,
            "Inconsistent probe result")
    passed = controller_ok and media["within_6s"]
    if passed:
        review.verify(r, span)
    else:
        try:
            review.verify(r, span)
        except ValueError as exc:
            expected = ("Controller observations incomplete" if media["within_6s"]
                        else "Progress offset exceeded 6 seconds")
            require(str(exc) == expected, "Unexpected failure")
        else:
            raise ValueError("Incomplete run passed the strict check")
    return dict(media=media, recording_checks_passed=True, media_checks_passed=media["within_6s"],
                controller_checks_passed=controller_ok, probe_pass=r["verified"], combined_pass=passed,
                controller=dict(during=len(r["t3"]), successful_during=sum(p["page"] for p in r["t3"]),
                                last_page=r["post"]["page"], all_owners_match=all(p["owner"] for p in pages),
                                first_good_after_miss=next((p["utc"] for p in pages[misses[-1]["index"]+1:]
                                                           if p["page"]), None) if misses else None,
                                misses=misses, detailed=details is not None,
                                max_seconds=max(p["seconds"] for p in pages)),
                scope="Real-time generated CPU recording and local MPEG-TS pipe, T3 loopback page. No T3 login, real capture or external stream.")


def controls(r, span):
    # Only media mutations can be credited to the media scorer on a failed run.
    rejected = []
    for name, path, replacement in review.mutations(r, span):
        if path[0] in ("t3", "post", "verified"):
            continue
        altered = deepcopy(r)
        node = altered
        for k in path[:-1]:
            node = node[k]
        node[path[-1]] = replacement
        try:
            review.verify_recording(altered, span)
        except (RuntimeError, ValueError):
            rejected.append(name)
        else:
            raise ValueError("Accepted altered media: "+name)
    require(len(rejected) == 24, "Missing media control")
    changes = [("empty_schedule", ["t3"], []), ("missing_owner", ["t3", 0, "owner"], None),
               ("failed_flag_changed", ["verified"], not r["verified"]),
               ("clock_outside_run", ["post", "s"], 0), ("schedule_gap", ["t3", 1, "s"], 0),
               ("controller_flag_changed", ["page_checks_met"], not r["page_checks_met"])]
    if r.get("page_details"):
        changes += [("truncated_details", ["page_details"], []), ("observer", ["observer_sha256"], "f"*64),
                    ("different_response", ["page_details",0,"result"], {"error":"Missing"})
                    if r["t3"][0]["page"] else ("bad_detail_time", ["page_details",0,"elapsed_s"], 100)]
    for name, path, replacement in changes:
        altered = deepcopy(r)
        node = altered
        for k in path[:-1]:
            node = node[k]
        node[path[-1]] = replacement
        try:
            explain(altered, span)
        except (RuntimeError, ValueError):
            rejected.append(name)
        else:
            raise ValueError("Accepted altered evidence: "+name)
    return rejected


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("--seconds", required=True, type=int, choices=(12,1800))
    args = parser.parse_args()
    raw = args.record.read_bytes()
    record = json.loads(raw)
    answer = explain(record, args.seconds)
    answer.update(controls_rejected=controls(record,args.seconds), record_sha256=digest(raw),
                  scorers={p.name:digest(p.read_bytes()) for p in (Path(__file__), ROOT/"soak_review.py")})
    require(args.record.read_bytes() == raw, "Source changed")
    print(json.dumps(answer, indent=2))
    if not answer["combined_pass"]:
        raise SystemExit(1)
