"""Check the guest UART transcript against its VM record and evaluate the display and null-sink exercise."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from session_probe import traffic, views_ok


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def transcript(entries):
    # This OPOST-enabled test UART emits CRLF. Preserve the original key order.
    return b"".join(("HX_CREATOR:" + json.dumps(row, separators=(",", ":"), allow_nan=False)
                     + "\r\n").encode("ascii") for row in entries)


def summarize(buf, commit, disk, slot, serial_only=False):
    rows = [json.loads(line) for line in buf.decode("utf-8-sig").splitlines() if line.strip()]

    def one(event):
        item, = [r for r in rows if r["event"] == event]
        return item

    req, launch, vm, back = map(one, ("checking", "launch", "vm_end", "backing"))
    require([req["commit"], req["raw"], req["slot"]] == [commit, disk, slot]
            and back["unchanged"] is True and back["sha256"] == disk and launch["format"] == "qcow2",
            "Unmatched proof")
    require(vm["rc"] == 0 and vm["health"] is True and vm["completed"] is True,
            "Incomplete guest")
    entries = [r["row"] for r in rows if r["event"] == "guest"]
    require(len(entries) >= 2 and entries[-1]["event"] == "finished"
            and not any(r["event"] == "lab_error" for r in entries)
            and not any(r["event"] == "unreadable_marker" for r in rows), "Incomplete observation")
    require(all(math.isfinite(r["uptime"]) for r in entries)
            and all(a["uptime"] <= b["uptime"] for a, b in zip(entries, entries[1:])), "Bad uptime")
    raw = transcript(entries)
    require(len(raw) == vm["event_bytes"] and sha256(raw).hexdigest() == vm["events_sha256"],
            "Guest UART length or SHA-256 mismatch")
    out = {"commit": commit, "slot": slot, "disk_sha256": disk, "log_sha256": sha256(buf).hexdigest(),
           "uart_records": len(entries), "uart_bytes": len(raw), "uart_sha256": vm["events_sha256"],
           "serial_match": True, "unmodified_base": True}
    if serial_only:
        return out
    require(launch["mode"] == "session_test" and vm["mark_good_rc"] == 0 and not vm["stderr"]
            and not vm["lab_messages"], "Wrong session or bad exit")
    health = {"root_ro", "state_rw", "no_inject_flag", "coordinator_uds", "apparmor_coordinator_enforce",
              "apparmor_sway_enforce", "tcp_listeners_zero", "sway_stop_bound"}
    require(set(vm["checks"]) == health and all(x is True for x in vm["checks"].values()), "Bad boot health")
    files = ("guest_check.py", "lab.py", "session_probe.py")
    require(launch["scripts"] == {k: sha256((HERE / k).read_bytes()).hexdigest() for k in files},
            "Run the replay from the exact probe revision")
    require([r["event"] for r in rows] == ["checking", "launch"] + ["guest"] * len(entries)
            + ["vm_end", "backing"], "Unexpected host records")
    tags = [r["event"] for r in entries]
    events = {r["event"]: r for r in entries}
    require(tags[:4] == ["session_start", "session_paths", "gtk_wayland", "gtk_x11"]
            and tags[4:-2] in (["graph", "pipewire_test"], ["graph", "pipewire_error"], ["pipewire_error"])
            and tags[-2:] == ["session_end", "finished"], "Wrong test phases")
    start, end = events["session_start"], events["session_end"]
    for row in (start, end):
        require(row["uds"] is True and row["windows"] > 0 and len(row["kiosk"]) == 1
                and row["status"]["loaded"] is True and row["status"]["live"] is True
                and row["desktop"]["sway"] == 1 and row["desktop"]["WebKitWebProcess"] > 0
                and row["sway"] == row["coordinator"] == "active"
                and int(row["sway_pid"]) > 1 and int(row["coordinator_pid"]) > 1, "Missing live desktop")
    require(all(start[k] == end[k] for k in ("kiosk", "sway_pid", "coordinator_pid")), "Desktop restarted")
    paths, graph = events["session_paths"], events.get("graph", {})
    require(paths["no_devices"] is True, "Devices detected")
    way, x = events["gtk_wayland"], events["gtk_x11"]
    visual = way.get("rc") == 0 and views_ok(way.get("report", {}))
    require(visual == way.get("views_verified", False), "Inconsistent display result")
    x_result = x.get("report", {}).get("initialized") if x.get("rc") == 0 else None
    keyboard = way.get("report", {}).get("entry", {})
    if keyboard.get("attempted") is True:
        require(0 <= keyboard["sent"] <= keyboard["expected"] == 58 and keyboard["received"] >= 0,
                "Invalid GTK key count")
    exact = (keyboard.get("attempted") is True and keyboard.get("sent") == keyboard.get("received") == 58
             and keyboard.get("still_focused") is True and keyboard.get("exact") is True and "error" not in keyboard)
    audio = events.get("pipewire_test", {})
    score = audio.get("both_100ms", 0)
    if audio.get("attempted"):
        require(paths["no_soundcards"] is True and graph["only_null_sink"] is True and graph["sinks"] == 1
                and graph["audio_sources"] == 0 and sha256(traffic()).hexdigest() == audio["source_sha256"],
                "Unverified monitor target or stimulus")
    if "frames" in audio:
        channels = audio["left_right_100ms"]
        require(len(channels) == 2 and 0 <= score <= min(channels) <= max(channels) <= audio["frames"] // 4800
                and audio["distinct_channels"] is (score >= 15), "Contradictory channel counts")
    stereo = (audio.get("attempted") is True and audio.get("tx_rc") == audio.get("rx_rc") == 0
              and audio.get("capture") == "ffmpeg-pulse" and audio.get("monitor") == "auto_null.monitor"
              and audio.get("forced_stop") is False and audio.get("error_bytes") == 0
              and audio.get("format") == [48000, 2, 2] and audio.get("frames") == 240000 and score >= 15)
    return dict(out, clean_boot=True, same_processes=True, no_physical_devices=True,
                wayland_views_verified=visual, x11_initialized=x_result, x11_exit=x.get("rc"),
                gtk_entry_sent=keyboard.get("sent"), gtk_entry_length=keyboard.get("received"),
                gtk_entry_exact=exact if keyboard.get("attempted") is True else None,
                null_monitor_verified=stereo, simultaneous_100ms_blocks=score,
                scope="Private guest test clients. No physical media, portal or production application.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("commit")
    parser.add_argument("disk")
    parser.add_argument("slot")
    parser.add_argument("--serial-only", action="store_true", help="Only bind the guest log on other trial types")
    args = parser.parse_args()
    verdict = summarize(args.log.read_bytes(), args.commit, args.disk, args.slot, args.serial_only)
    print(json.dumps(verdict, indent=2))
    if not args.serial_only and not (verdict["wayland_views_verified"] and verdict["null_monitor_verified"]):
        raise SystemExit(1)
