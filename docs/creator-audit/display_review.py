"""Replay the isolated display drill. Keep keyboard, geometry and sampled output verdicts separate."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import display_lab
import session_summary
from session_probe import views_ok


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def score_view(event, clients):
    report = event["report"]
    require(event["rc"] == 0 and isinstance(report,dict) and report.get("initialized") is True
            and report.get("backend") == "GdkWaylandDisplay" and "error" not in report
            and event["pattern_sha256"] == sha256(display_lab.session_probe.GTK.encode()).hexdigest(),
            "Missing or different test program")
    entry = report.get("entry", {})
    exact = entry.get("exact") is True and entry.get("still_focused") is True
    if exact:
        require(entry["attempted"] is True and entry["expected"] == entry["sent"] == entry["received"] == 58,
                "Missing keyboard proof")
    frames = report["frames"]
    require(len(frames) == 2, "Missing picture samples")
    times, colors, hits = [], [], []
    for f in frames:
        require(f["size"] == [1280,720] and f["rc"] == 0 and len(f["rgb"]) == 2
                and len(f["grid_red_blue"]) == 2 and all(type(n) is int and 0 <= n <= 3600
                for n in f["grid_red_blue"]), "Invalid capture geometry")
        require(all(len(p)==3 and all(type(c) is int and 0<=c<=255 for c in p) for p in f["rgb"]),
                "Invalid pixel values")
        for sample in (f,f["end"]):
            state = sample["sway"]
            require(all(sample[k] is True for k in ("active","fullscreen","mapped","owner","field_focus"))
                    and state["visible"] is True and state["mode"] == 1 and state["clients"] == clients
                    and state["rect"] == [0,0,1280,720] and state["other_visible"] == 0,
                    "Unknown foreground")
            n = sample["frame"]
            require(type(n) is int and n >= 0 and (not times or n>=times[-1]), "Frame clock")
            times.append(n)
        colors.append(f["rgb"])
        hits.append(f["grid_red_blue"])
    return dict(entry_exact=exact, clients=clients, clock=times, centers=colors, grid=hits,
                swapped=views_ok(report), both_colors=all(min(g)>0 for g in hits),
                advancing=times[2]>times[0], stderr_bytes=event["stderr_bytes"])


def review(raw, commit, disk, slot):
    out = session_summary.summarize(raw, commit, disk, slot, True)
    rows = [json.loads(s) for s in raw.splitlines() if s.strip()]
    phases = ("state_initial","state_launch","test_initial","state_returned","test_reopened",
              "state_second_return","state_stopped","test_stopped",
              "state_before_exit","state_empty","test_empty","state_finished","finished")
    require([x["event"] for x in rows] == ["checking","launch"]+["guest"]*len(phases)+["vm_end","backing"],
            "Host order")
    launch, vm = rows[1], rows[-2]
    require(launch["mode"] == "display_isolation" and launch["scripts"] == display_lab.signatures()
            and 0 < launch["file_limit"] <= 256 << 20
            and launch["widget_sha256"] == sha256(display_lab.session_probe.GTK.encode()).hexdigest(),
            "Source or launch mismatch")
    require(vm["mark_good_rc"] == vm["stderr_bytes"] == 0 and 0 < vm["qcow_bytes"] <= launch["file_limit"]
            and set(vm["checks"]) == {"root_ro","state_rw","no_inject_flag","coordinator_uds",
                "apparmor_coordinator_enforce","apparmor_sway_enforce","tcp_listeners_zero","sway_stop_bound"}
            and all(x is True for x in vm["checks"].values()),"Startup checks")
    entries = [x["row"] for x in rows[2:-2]]
    require(tuple(r["event"] for r in entries)==phases, "Guest order")
    v = {r["event"]:r for r in entries}
    start = v["state_initial"]
    delay = launch["delay"]
    elapsed = v["state_launch"]["uptime"]-start["uptime"]
    require(type(delay) is int and delay in (0,45) and delay <= elapsed < delay+5,
            "Unknown or conflicting delay")
    require(len(start["kiosk"]) == 1 and start["kiosk"][0]>1 and start["status"]["loaded"] is True
            and start["status"]["live"] is True and all(int(start[k])>1 for k in ("sway_pid","coordinator_pid")),
            "Missing baseline")
    for name in (k for k in phases if k.startswith("state_")):
        r = v[name]
        latched = name not in ("state_initial","state_launch","state_returned","state_second_return")
        empty = name in ("state_empty","state_finished")
        require(r["marker"] is latched and r["latched"] is latched and r["uds"] is True
                and r["sway"] == r["coordinator"] == "active" and r["desktop"]["sway"] == 1
                and r["windows"] == (0 if empty else 1) and r["kiosk"] == ([] if empty else start["kiosk"])
                and r["health"] == "active" and len(r["displays"]) == 1
                and r["displays"][0]["active"] is True and r["displays"][0]["dimensions"] == [1280,720]
                and all(r[k] == start[k] for k in ("sway_pid","coordinator_pid","displays")),
                "Changed session, display, kiosk or STOP")
    require(v["state_empty"]["uptime"]-v["state_before_exit"]["uptime"] >= 15, "Short observation")
    tests = {name:score_view(v["test_"+name], 1 if name=="empty" else 2)
             for name in ("initial","reopened","stopped","empty")}
    passed = all(t["entry_exact"] and t["swapped"] and t["both_colors"] and t["advancing"] for t in tests.values())
    out.update(same_sway_coordinator=True, stop_preserved=True, displays=start["displays"],
               delay=delay, elapsed_to_first_window=round(elapsed,3),
               tests=tests, all_views_verified=passed,
               scope="Guest virtual display and private GTK client only. No video capture devices or external output.")
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log", type=Path)
    p.add_argument("commit")
    p.add_argument("disk")
    p.add_argument("slot")
    a = p.parse_args()
    result = review(a.log.read_bytes(),a.commit,a.disk,a.slot)
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result["all_views_verified"] else 1)
