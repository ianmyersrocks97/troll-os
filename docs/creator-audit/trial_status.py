"""Read one snapshot from the private continuity trial. No VM, network or service access.

Supply the expected commit, raw SHA-256 and slot independently. Without --replay
only an unfinished run and a snapshot at most 45 seconds old are accepted.
A live sample reports what was observed, never an access or readiness guarantee.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
PHASES = ("initial", "renderer_exit", "kiosk_process_exit_15s", "sway_exit",
          "coordinator_exit", "down", "during", "still_down", "restored")
SCRIPTS = ("lab.py", "guest_check.py", "media_probe.py", "editor_probe.py", "mov_probe.py")
LIMIT = 8 << 20


def need(value, reason):
    if not value:
        raise ValueError(reason)


def stamp(value):
    d = datetime.fromisoformat(value)
    need(d.tzinfo and d.utcoffset().total_seconds() == 0, "UTC required")
    return d


def unique(items):
    result = dict(items)
    need(len(items) == len(result), "Duplicate data field")
    return result


def describe(raw, commit, disk, slot, now, replay=None):
    need(re.fullmatch("[0-9a-f]{40}", commit) and re.fullmatch("[0-9a-f]{64}", disk)
         and re.fullmatch("[a-z][a-z0-9-]{1,64}", slot) and commit[:10] in slot, "Invalid identity")
    need(0 < len(raw) <= LIMIT and raw.endswith(b"\n"), "Empty, oversized or split write. Read again")
    rows = [json.loads(s, object_pairs_hook=unique) for s in raw.decode("utf-8-sig").splitlines()]
    need(all(isinstance(r.get("event"), str) for r in rows), "Malformed record")
    def by_event(tag):
        return [i for i, r in enumerate(rows) if r["event"] == tag]

    check, = by_event("checking")
    launch, = by_event("launch")
    ident, boot = rows[check], rows[launch]
    need(check < launch and ident["commit"] == commit and ident["raw"] == disk and ident["slot"] == slot,
         "Other run")
    need(boot["mode"] == "continuity" and boot["format"] == "qcow2" and
         boot["scripts"] == {name: hashlib.sha256((HERE/name).read_bytes()).hexdigest() for name in SCRIPTS},
         "Different trial code")
    finished = any(by_event(e) for e in ("vm_end", "backing", "trial_process_exit", "after"))
    last = stamp(boot["observed_utc"])
    need(stamp(ident["observed_utc"]) <= last, "Launch order")
    latest = None
    seen = []
    for i in by_event("guest"):
        event = rows[i]
        r = event["row"]
        need(i > launch and type(r.get("event")) is str, "Bad guest row")
        if r["event"] == "finished":
            finished = True
        if r["event"] not in PHASES:
            continue
        at = stamp(event["host_arrival_utc"])
        need(at > last and abs((at-stamp(event["observed_utc"])).total_seconds()) <= 5,
             "Incomplete timing")
        seen.append(r["event"])
        need(tuple(seen) == PHASES[:len(seen)], "Out of sequence")
        last = at
        if replay is None or r["event"] == replay:
            latest = (r, at)
    need(latest is not None, "Requested status not observed")
    r, at = latest
    age = (now-at).total_seconds()
    if replay is None:
        need(not finished and 0 <= age <= 45, "Ended, stale or future record. No live diagnosis")
    state = r["status"]
    desktop = r["desktop"]
    need(type(r["windows"]) is int and r["windows"] >= -1 and type(r["uds"]) is bool
         and type(r["kiosk"]) is list and all(type(p) is int and p > 0 for p in r["kiosk"])
         and all(type(desktop[k]) is int and desktop[k] >= 0 for k in ("sway", "WebKitWebProcess"))
         and all(type(state[k]) is bool for k in ("live", "loaded", "failure")), "Incomplete status")
    active = r["sway"] == "active" and desktop["sway"] > 0
    coordinator = r["coordinator"] == "active" and r["uds"]
    gui = active and bool(r["kiosk"]) and r["windows"] > 0 and desktop["WebKitWebProcess"] > 0
    page = state["live"] and state["loaded"] and not state["failure"]
    missing = [key for key, ok in (("compositor",active), ("window_and_renderer",gui),
                                   ("page_flag",page), ("coordinator",coordinator)) if not ok]
    return dict(source="archived observation" if replay else "recent trial observation", phase=r["event"],
                commit=commit, disk_sha256=disk, slot=slot, read_utc=now.isoformat(),
                observed_utc=at.isoformat(), age_s=round(age,3) if replay is None else None,
                boot_health_active=r["health"] == "active", compositor=active, kiosk_count=len(r["kiosk"]),
                windows=None if r["windows"] == -1 else r["windows"], renderers=desktop["WebKitWebProcess"],
                page_marked_loaded=page, coordinator_responded=coordinator, missing=missing,
                page_flag_without_window=page and not gui, log_prefix_sha256=hashlib.sha256(raw).hexdigest(),
                scope="Private lab measurements only. Verify page interaction, STOP and authenticated access separately.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    for key in ("commit", "disk", "slot"):
        parser.add_argument(key)
    parser.add_argument("--replay", choices=PHASES)
    args = parser.parse_args()
    try:
        log = args.log
        need(log.suffix == ".jsonl" and log.is_file() and not log.is_symlink() and log.stat().st_size <= LIMIT,
             "Use a bounded, local trial log")
        with log.open("rb") as stream:
            data = stream.read(LIMIT+1)
        report = describe(data, args.commit, args.disk, args.slot, datetime.now(timezone.utc), args.replay)
    except (KeyError, IndexError, ValueError, TypeError, OSError, AttributeError, OverflowError, RecursionError):
        parser.exit(2, "No accepted sample. Check identity, script hashes, log completeness and age. Use --replay for an archive.\n")
    print(json.dumps(report, indent=2))
    if report["missing"]:
        raise SystemExit(1)
