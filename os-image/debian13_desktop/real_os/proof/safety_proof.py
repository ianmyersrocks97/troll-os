"""Virtual PC proof of the safety work (lane S). It needs the proof image:  python3 build.py build --proof

  python3 proof/safety_proof.py            every part, in this order
  python3 proof/safety_proof.py stop kill  only these:  stop stop-time stop-load stop-clear stop-gap stop-core stop-answers stop-broken stop-hangs hive copy kill graphics no-screen no-copy update-back update backup evidence sleep

One virtual PC at a time, on throwaway layers in build.py's own work folder. A part passes only when every fact is there and
right. A time limit, a missing tool, a step that broke or a start that never came is a failure, never a pass. Every "it was
refused" or "it ended" has a fact beside it that shows the same thing worked before or afterwards.
What a virtual PC cannot show is printed as NOT_RUN: an NVIDIA card, Secure Boot with an own key, a real keyboard's STOP key."""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "release")]
import build as B
import make_release

need, WORK = B.need, B.WORK
NOT_RUN = {"nvidia_driver_failure": "no NVIDIA card in a virtual PC; the decision is in test_safety.py", "secure_boot_own_key": "the blue screen needs a person and this PC's own firmware",
           "remote_help_with_real_t3": "needs the owner's own T3 account; a stand-in program is used", "real_sleep": "the virtual PC's sleep is not this PC's sleep"}
INTO = {"choose": ["2 ret"]}                                  # storage without a passphrase
PLACES = ("home", "hexgenie", "system/etc/upper", "system/var/upper")      # troll-backup.py's PARTS, in its order
MOVES = 2 * len(PLACES)                                       # renames in one restore
EVERY_PART = ["etc", "hexgenie", "home", "var"]
SLOW = ",throttling.bps-write=60000000,throttling.iops-write=1500"      # a slow drive, so that the PC is busy and this one is not
FAIL = {"broken": "no answer from inside"}


def query(mon, command):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(30); s.connect(str(mon)); f = s.makefile("rw")
        f.readline()
        for c in ("qmp_capabilities", command):
            f.write(json.dumps({"execute": c}) + "\n"); f.flush()
            while "return" not in (row := json.loads(f.readline())) and "error" not in row:
                pass
    return row.get("return")


def boot(name, target, other, word="", *, until=None, seconds=3600, second=None, act=None, cut=None, answers=INTO, slow=""):
    """One start. It ends when the PC goes off, or as soon as until(log) is true (then the plug is pulled, after `cut` s).
    act(log, press, mon) is called again and again, for what a person at the keyboard does."""
    for old in (".log", ".ppm"):
        (WORK / (name + old)).unlink(missing_ok=True)
    pc, serial, mon = B.turn_on(name, target, other, cut=cut is not None or None, smbios=f"troll-safety={word}" if word else None, second=second, slow=slow)
    begin, asked, pressed, kept, log, ended = time.monotonic(), 0, 0, 0, "", None
    def press(text, wait=0.4):
        for k in B.keys(text):
            B.qmp(mon, k); time.sleep(wait)
    try:
        while ended is None:
            time.sleep(1)
            log = serial.read_text("utf8", "replace") if serial.exists() else ""
            if pc.poll() is not None:
                ended = "off"
            elif time.monotonic() - begin > seconds:
                ended = "too long"
            elif shutil.disk_usage("/mnt/d").free < 5e9:
                ended = "D: is almost full"
            elif until and until(log):
                time.sleep(cut or 0); ended = "seen"
            else:
                asked = B.answer(mon, log, asked, answers)
                lines = re.findall(r"(?m)^HX_TROLL_KEY:([a-z0-9_+ ]+)\r?$", log)
                for line in lines[pressed:]:
                    press(line)
                pressed = len(lines)
                looks = re.findall(r"(?m)^HX_TROLL_SHOT:([a-z-]+)\r?$", log)
                for page in looks[kept:]:
                    B.qmp(mon, {"execute": "screendump", "arguments": {"filename": str(WORK / f"{name}-{page}.png"), "format": "png"}})
                kept = len(looks)
                if act:
                    act(log, press, mon)
        if pc.poll() is None:
            B.qmp(mon, {"execute": "screendump", "arguments": {"filename": str(WORK / f"{name}.ppm")}}); time.sleep(2)
    finally:
        if pc.poll() is None:
            pc.kill()
        pc.wait()
    log = serial.read_text("utf8", "replace")
    return {"name": name, "ended": ended, "seconds": round(time.monotonic() - begin), "facts": B.disk.marker(log, "HX_SAFETY:") or dict(FAIL),
            "grub": (re.findall(r"HX_GRUB: (.*)", log) or [""])[-1].strip(), "graphics": B.disk.marker(log, "HX_TROLL_GRAPHICS:"), "health": B.disk.marker(log, "HX_TROLL_HEALTH:"),
            "rescue": [json.loads(x) for x in re.findall(r"HX_TROLL_RESCUE:(\{.*?\})", log)],
            "first": re.findall(r"HX_TROLL_FIRST:(\w+)", log), "moved": [json.loads(x) for x in re.findall(r"HX_TROLL_MOVED:(\[.*\])", log)], "colours": B.colours(WORK / f"{name}.ppm")}


def true(row, *names):
    """Every one of these facts was really found to be true."""
    return {n: row["facts"].get(n) is True for n in names}


def in_seconds(each):
    """Every step of STOP was timed from the key itself, and each took under 15 seconds. Before the key is not after it."""
    return isinstance(each, dict) and set(each) == {"kill_sent", "process_gone", "own_mark", "core_mark", "saved", "core_settled", "systemd_says_so", "page_updated"} and \
        all(type(v) in (int, float) and 0 <= v < 15 for v in each.values())


def refused(row, name):
    """The door was locked, or the service answered and the answer was no. Silence and a missing tool are not a no."""
    got = row["facts"].get(name) or {}
    says = str(got.get("says"))
    return got.get("ran") is True and (got.get("code") == 0 and '"ok": false' in says.lower() or got.get("code") == 1 and "PermissionError" in says)


UP = ("core_up", "owner", "trollie_up", "desktop_heartbeat", "door")


# ---- the parts -----------------------------------------------------------------------------------------------------
def stop(t, other):
    a = boot("stop1", t, other, "stop-a", until=lambda log: "\nHX_SAFETY:" in log, cut=1)
    b = boot("stop2", t, other, "stop-b")
    f = a["facts"]
    return {**true(a, *UP, "own_app", "own_obs", "job_started", "no_stop_before", "ended", "help_ended", "own_kept", "core_new", "refused_while_stopped", "help_sign_gone"),
            "desktop_really_frozen": f.get("frozen") == [True] * 3, "in_seconds": in_seconds((f.get("timed") or {}).get("each")),
            "remote_help_was_on": f.get("help") == {"on": True, "no_new_port": True, "user": True, "visible": True},
            **{"after_" + k: v for k, v in true(b, *UP, "still_stopped", "refused_after_restart", "download_door_shut", "power_loss_noticed", "core_cannot_free_itself",
                                                "works_again", "download_door_open").items()}, **password_needed(b),
            "other_account_refused": refused(b, "other_account"), "owner_without_password_refused": refused(b, "owner_without_password"), "old_word_refused": refused(b, "old_word"),
            "owner_was_heard": '"ok": true' in str((b["facts"].get("owner_is_heard") or {}).get("says")).lower()}, [a, b]


def stop_time(t, other):
    """How long each step of STOP takes, while the spare copy is writing and after it."""
    a = boot("time1", t, other, "stop-time", seconds=5400)
    first, second = ((a["facts"].get(k) or {}) for k in ("while_copying", "after_copying"))
    return {**true(a, *UP, "job_started", "cleared", "copy_finished", "job_again"), "the_copy_was_writing": first.get("spare_copy_writes") is True, "the_copy_was_done": second.get("spare_copy_writes") is False,
            "in_seconds_while_copying": first.get("stopped") is False and in_seconds(first.get("each")), "in_seconds_after": second.get("stopped") is False and in_seconds(second.get("each"))}, [a]


def stop_answers(t, other):
    a = boot("answers1", t, other, "stop-answers", seconds=2400)
    return {**true(a, *UP), "judged_good": isinstance(got := a["facts"].get("judged"), list) and got[:1] == [0]}, [a]


def password_needed(row):
    """The window was there both times. Closed without a password STOP stayed, with it STOP went."""
    f = row["facts"]
    asked = lambda k: "Clear STOP" in str((f.get(k) or {}).get("window"))
    return {"stays_without_the_password": asked("no_password") and "no yes with your password" in str(f["no_password"].get("error")) and "then" not in f["no_password"] and f.get("stays_without_password") is True,
            "goes_with_the_password": asked("password") and "STOP cleared" in str(f["password"].get("then")) and f.get("cleared") is True}


def stop_broken(t, other):
    """STOP while its service cannot be reached, then the plug, then a normal start."""
    a = boot("half1", t, other, "stop-c", until=lambda log: "\nHX_SAFETY:" in log, cut=1)
    b = boot("half2", t, other, "stop-d")
    said = a["facts"].get("core_said")
    said = said if isinstance(said, list) and len(said) == 2 and isinstance(said[1], dict) else [0, {}]
    return {**true(a, *UP, "job_started", "service_gone", "no_stop_before", "job_still_there", "kept_by_the_core", "job_ended_all_the_same", "written_down", "refused_while_unfinished", "page_says_unfinished", "cannot_be_cleared_yet"),
            "core_says_it_is_not_complete": said[0] == 503 and said[1].get("error_code") == "incomplete_stop",
            **{"after_" + k: v for k, v in true(b, *UP, "made_whole", "refused_after_restart", "page_says_complete", "works_again").items()}, **password_needed(b)}, [a, b]


def stop_hangs(t, other):
    """STOP while its service hangs: from the keys, and one that the core only began."""
    a = boot("hang1", t, other, "stop-e", seconds=7200)
    return {**true(a, *UP, "job_started", "no_stop_before", "keys_end_the_job", "it_still_hung", "refused_while_it_hangs", "then_it_is_whole", "works_again",
                   "folder_takes_nothing", "core_works_before", "unwritten_one_ends_the_job", "and_what_the_core_does", "unwritten_one_is_kept_in_memory", "then_it_is_written_down", "works_a_third_time",
                   "unfinished_one_blocks_the_person", "job2_still_there", "unfinished_one_ends_the_job", "and_is_whole_at_the_end"), **password_needed(a)}, [a]


def backup_drive():
    """An empty 12 GB drive for backups."""
    raw, drive = WORK / "backup.raw", WORK / "backup.qcow2"
    for p in (raw, drive):
        p.unlink(missing_ok=True)
    with raw.open("wb") as f:
        f.truncate(12 << 30)
    subprocess.run(["/usr/sbin/mkfs.ext4", "-q", "-F", "-L", "PROOFBACKUP", str(raw)], check=True)
    B.qemu_tool("qemu-img", "convert", "-f", "raw", "-O", "qcow2", raw, drive); raw.unlink()
    return drive


def said(row, key="answer"):
    """What came back, from [answer, seconds]."""
    got = row.get(key) if isinstance(row, dict) else row
    return got[0] if isinstance(got, list) and got and isinstance(got[0], dict) else {}


def went_off(row):
    """The password was asked, and every sign of STOP went."""
    return isinstance(row, dict) and row.get("off") is True and "Clear STOP" in str(said(row).get("window"))


def came(row, most, *names):
    return isinstance(row, dict) and row.get("marks") == [True, True] and all(type(row.get(n)) in (int, float) and row[n] <= most for n in names)


def stop_load(t, other):
    """The STOP list, points 1 to 6 and 10. What ends must end quickly. What is written may take as long as a busy drive does."""
    drive = backup_drive()
    try:
        a = boot("load1", t, other, "stop-load", second=(drive, "usb", "TROLLBACKUP"), seconds=9000)
    finally:
        drive.unlink(missing_ok=True)
    f, log = a["facts"], WORK / "load1.log"
    each, words = (f.get("timed") or {}).get("each") or {}, re.findall(r"(?m)^HX_TROLL_STOP(\w*):", log.read_text("utf8", "replace") if log.exists() else "")
    quick, early = lambda k: type(each.get(k)) in (int, float) and 0 <= each[k] < 5, f.get("clear_at_once")
    return {**true(a, *UP, "backup_place", "load_runs", "job_started", "backup_was_running", "notice", "backup_ended", "job_two_lives", "pressed_during_the_clear", "new_press_is_whole", "locked", "unlocked"),
            "unlocked_before": f.get("lock_before") == "no", "ended_quickly": quick("kill_sent") and quick("process_gone"),
            "complete_when_busy": type(f.get("busy_complete")) is float and f["busy_complete"] < 60, "core_back_when_busy": type(f.get("busy_core")) is float,
            "too_early_is_a_no": early == "it was complete already" or said(early).get("ok") is False and "not finished yet" in str(said(early).get("why")),
            "cleared_by_the_window": went_off(f.get("clear_by_window")), "stays_off_for_four_minutes": f.get("came_back") == [], "never_put_back": bool(words) and "_KEPT" not in words and words.count("_CLEARED") == 5,
            "a_new_press_wins": f.get("new_press_stays") == [True, True], "then_it_clears": went_off(f.get("clear_five")),
            "quiet_in_time": came(f.get("quiet_press"), 30, "job_gone", "complete", "core_answers"),
            "locked_cannot_clear": bool(said(f.get("clear_while_locked"))) and "STOP cleared" not in str(f["clear_while_locked"]) and "unlocked screen" in str((f.get("door_while_locked") or {}).get("why"))
                and f.get("still_locked") == "yes" and f.get("locked_marks") == [True, True], "unlocked_it_can": went_off(f.get("clear_after_unlock")),
            "from_trollie_too": came(f.get("press_in_trollie"), 30, "job_gone", "complete", "core_answers") and went_off(f.get("clear_ten")),
            "the_writers_are_known": isinstance(w := f.get("writers"), list) and any(isinstance(r, list) and str(r[-1]).endswith("/STOP") for r in w)}, [a]


def signs_went(row):
    """A clear by the window: the password was asked, every sign went, and none came back while it was watched."""
    return isinstance(row, dict) and row.get("off") is True and row.get("still_off") is True and row.get("late") == [] and row.get("clearing_left") is False and "Clear STOP" in str(row.get("window"))


def stop_clear(t, other):
    """Clears on a slow, busy drive. The core is killed in the middle of one: STOP is on and whole again, and the next clear works."""
    drive = backup_drive()
    try:
        a = boot("clear1", t, other, "stop-clear", second=(drive, "usb", "TROLLBACKUP"), seconds=9000, slow=SLOW)
    finally:
        drive.unlink(missing_ok=True)
    f = a["facts"]
    killed = f.get("clear_core_killed") or {}
    return {**true(a, *UP, "backup_place", "load_runs"), "quiet_clear": signs_went(f.get("quiet_clear")), **{"busy_clear_" + n: signs_went(f.get("clear_" + n)) for n in "abcdefgh"},
            "killed_in_the_middle": isinstance(killed.get("then"), dict) and killed["then"].get("clearing") is True, "a_cut_clear_is_a_stop": killed.get("still_off") is False and f.get("after_the_kill") == [[True, True], True, False],
            "then_it_clears": signs_went(f.get("clear_after_the_kill"))}, [a]


def nothing_began(row):
    """No job with the product's conditions ran after STOP, no service began, the page said no, and what had none of them was ended."""
    row = row if isinstance(row, dict) else {}
    asks, lived, count = row.get("action") or [], row.get("lived"), row.get("tries")
    return row.get("pressed") is True and row.get("backup_runs") is True and row.get("whole") is True and row.get("job_gone") is True and type(count) is int and count > 20 and (row.get("ran") or {}).get("cond") == [] and \
        row.get("asked", 0) > count and row.get("journal", 0) > 0 and row.get("begun") == [] and row.get("wish_written") == [] and row.get("left") == [] and isinstance(lived, list) and all(b is not None and b < 2 for _, b, w in lived if "sleep" in w or "hx-ran" in w) and \
        len(asks) == 2 and all(isinstance(a, dict) and (a.get("ok") is False or "PermissionError" in str(a)) for _, a, _ in asks)


def safe_screen():
    """act(): the safe screen from the start menu."""
    done = []
    def act(log, press, mon):
        if not done and "HX_GRUB:" in log:
            done.append(1); press("down down ret", 0.3)
    return act


def stop_gap(t, other):
    """What still begins between the press and the end of STOP, on a slow, busy drive. The third time in the safe screen."""
    drive = backup_drive(); second = (drive, "usb", "TROLLBACKUP")
    try:
        a = boot("gap1", t, other, "stop-gap", second=second, seconds=9000, slow=SLOW)
        b = boot("gap2", t, other, "stop-gap-safe", second=second, seconds=5400, slow=SLOW, act=safe_screen())
    finally:
        drive.unlink(missing_ok=True)
    f, g = a["facts"], b["facts"]
    return {**true(a, *UP, "backup_place", "load_runs"), "by_the_keys": nothing_began(f.get("by_keys")), "clear_keys": signs_went(f.get("clear_keys")), "by_trollie": nothing_began(f.get("by_trollie")), "clear_trollie": signs_went(f.get("clear_trollie")),
            **{"safe_" + k: v for k, v in true(b, "core_up", "was_off", "load_runs").items()}, "in_the_safe_screen": nothing_began(g.get("in_safe"))}, [a, b]


def stop_core(t, other):
    """The STOP list, points 7, 8 and 9: a core that never comes back, one that was repaired, and STOP through a power cut and a restart."""
    a = boot("core1", t, other, "stop-core", seconds=9000, until=lambda log: "\nHX_SAFETY:" in log, cut=1)
    b, c = boot("core2", t, other, "stop-still"), boot("core3", t, other, "stop-still")
    out = {**true(a, *UP), "last_press": came(a["facts"].get("last_press"), 60, "complete")}
    for name in ("dies", "database", "full"):
        r = a["facts"].get(name)
        r = r if isinstance(r, dict) else {}
        door, back, alone = r.get("door") or {}, r.get("repaired") or {}, said(r.get("clear_alone"))
        out |= {name + "_complete_without_a_core": r.get("core_before") is True and came(r.get("press"), 120, "job_gone", "complete") and r.get("still_complete") is True,
                name + "_the_page_offers_it": door.get("stop_late") is True and door.get("stop_complete") is True and door.get("stop_back") is False,
                name + "_cleared_alone": alone.get("ok") is True and "Clear STOP" in str(alone.get("window")) and r.get("marks_a_minute_later") == [False, False] and r.get("job_works_without_a_core") is True,
                name + "_repaired_it_begins_stopped": r.get("core_back") is True and back.get("stopped") is True and back.get("left") is False,
                name + "_then_trollie_clears_it": went_off(r.get("clear")) and r.get("works_again") is True}
    for name, row in (("after_a_power_cut", b), ("after_a_restart", c)):
        out[name + "_still_on"] = row["facts"].get("whole") is True and row["facts"].get("marks") == [True, True] and row["facts"].get("nothing_begins") is True
    return out, [a, b, c]


def hive(t, other):
    """HIVE looks at two real failures, once, and changes nothing. STOP and a crash in the middle leave nothing half done."""
    a = boot("hive1", t, other, "hive", seconds=7200)
    f = a["facts"]
    g = lambda k: f.get(k) if isinstance(f.get(k), dict) else {}
    failed, one_note = f.get("failed") or [], lambda k: len(g(k).get("drafts") or []) == 1 and "HIVE-242" in str(g(k)["drafts"]) and g(k).get("processed") == 2 and g(k).get("pending") == 0
    under = g("under_stop").get("row") or [{}]
    others = g("others")
    return {**true(a, *UP, "caught_in_the_middle", "down", "caught_before_the_crash"),
            "own_private_folder": f.get("scratch") == {"mode": "0o700", "owner": True, "empty": True}, "off_at_first": g("at_first").get("enabled") is False, "can_be_switched_on": g("on").get("enabled") is True,
            "two_real_failures": len(failed) == 2 and all(r.get("state") == "failed" and r.get("model_calls") == 0 for r in failed), "both_are_waiting": g("waiting").get("pending") == 2 or g("waiting").get("processed") == 2,
            "one_suggestion": one_note("reviewed") and bool(g("reviewed").get("last_run")), "no_file_name_in_it": bool(g("reviewed").get("last_run")) and "broken.png" not in json.dumps(f["reviewed"]),
            "not_done_twice": bool(g("same_later")) and g("same_later").get("last_run") == g("reviewed").get("last_run") is not None, "no_new_program": f.get("new_programs") == [],
            "nothing_under_stop": f.get("under_stop") is not None and g("under_stop").get("scratch") == [] and type(under[0].get("last")) in (int, float) and under[0].get("requested") is True,
            "stop_was_cleared": "STOP cleared" in str(g("clear").get("then")),
            "one_result_after_stop": one_note("after_stop") and g("after_stop").get("last_run") != g("same_later").get("last_run"), "one_result_after_a_crash": one_note("after_crash") and g("after_crash").get("last_run") != g("after_stop").get("last_run"),
            "nothing_left_over": f.get("scratch_at_end") == [], "another_adult_is_off": others.get("adult", {}).get("enabled") is False and not others["adult"].get("drafts"),
            "a_child_sees_nothing": "error" in (others.get("child") or {}) and "403" in str(others.get("child_core")),
            "forgotten_and_off_after_a_restart": g("after_restart").get("enabled") is False and not g("after_restart").get("drafts") and not g("after_restart").get("last_run") and "message" in g("after_restart")}, [a]


def copy(t, other):
    """Copy to Troll OS beside files of the same names, twice at once, and with the plug pulled in the middle of a large one."""
    a = boot("copy1", t, other, "copy-a", until=lambda log: "\nHX_SAFETY:" in log, cut=1)
    b = boot("copy2", t, other, "copy-b")
    f, g = a["facts"], b["facts"]
    ran = lambda k, n: isinstance(f.get(k), list) and len(f[k]) == n and all(B.worked(r) for r in f[k])
    want = {"photo.jpg": [4, "mine"], "photo.jpg.part": [8, "mine too"], ".photo.jpg.part": [8, "mine too"], "notes.txt": "link to /home/trolltest/precious.txt",
            "photo (2).jpg": [3, "new"], "notes (2).txt": [3, "new"], "both.bin": [30_000_000, "B" * 40], "both (2).bin": [30_000_000, "B" * 40]}
    return {**true(a, *UP, "precious_kept", "large_copy_under_way"), "copies_ran": ran("copied", 2), "two_at_once_ran": ran("at_once", 2), "nothing_replaced": f.get("inbox") == want,
            **{"after_" + k: v for k, v in true(b, *UP, "precious_kept").items()}, "no_half_file_after_the_cut": g.get("inbox") == want}, [a, b]


def no_copy(t, other):
    a = boot("none1", t, other, "neither")
    b = boot("none2", t, other, "neither", until=lambda log: "HX_GRUB:" in log, cut=90)
    log = (WORK / "none2.log").read_text("utf8", "replace") if (WORK / "none2.log").exists() else ""
    return {**true(a, *UP), "both_were_marked": all((a["facts"].get("env") or {}).get(k) == "0" for k in ("A_OK", "B_OK")),
            "menu_waits": b["ended"] == "seen" and "default=stop" in b["grub"], "says_what_to_do": "cannot start" in log,
            "nothing_was_started": b["ended"] == "seen" and "HX_TROLL_" not in log and "Linux version" not in log}, [a, b]


def kill(t, other):
    a = boot("kill1", t, other, "kill", seconds=7200)
    f, good = a["facts"], lambda r: isinstance(r, dict) and all(r.get(k) is True for k in ("back", "others_untouched", "written_down"))
    return {**true(a, *UP, "core_killed", "desktop_draws"), **{n + "_came_back_alone": good(f.get(n)) for n in ("core", "trollie", "network", "desktop")},
            "cable_is_no_failure": (f.get("cable") or {}).get("left_alone") is True and bool(f["cable"].get("dev")),
            "recording_kept": (f.get("desktop_with_obs") or {}).get("left_alone") is True, "stops_after_three": f.get("limit") == {"gave_up": True, "offers_safe_screen": True}}, [a]


def graphics(t, other):
    a = boot("gfx1", t, other, "no-picture")
    b = boot("gfx2", t, other, "no-picture")
    c = boot("gfx3", t, other, "no-picture")
    d = boot("gfx4", t, other, "never-picture")
    e = boot("gfx5", t, other, until=lambda log: "HX_GRUB:" in log, cut=240)      # the safe screen says nothing on the serial line: look at it
    went = lambda r, change: r["ended"] == "off" and (r["graphics"] or {}).get("drew") is False and r["graphics"]["restarting"] is True and change in r["graphics"]["changed"]
    f = b["facts"]
    return {"dark_start_goes_to_basic": went(a, "HX_GFX_A=basic"), **true(b, "core_up", "owner", "trollie_up", "cmdline", "draws", "said", "shown"), "basic_start": (b["graphics"] or {}).get("drew") is True,
            "page_says_why": bool((f.get("page") or {}).get("why")) and f["page"]["basic"] is True, "card_can_be_tried_again": (f.get("try_again") or {}).get("ok") is True and "gfx_a=basic" not in c["grub"],
            "and_falls_back_again": went(c, "HX_GFX_A=basic"), "basic_dark_goes_to_safe": went(d, "HX_NEXT=safe"),
            "safe_screen_starts": bool(re.search(r"default=[23]\b", e["grub"])) and e["colours"] > 50}, [a, b, c, d, e]


def no_screen(t, other):
    """Nothing draws, whatever is tried: normal, basic, safe, and then the rescue screen, which waits. Every start but the last ends by itself."""
    runs = [boot(f"dark{n}", t, other, "never-picture") for n in (1, 2, 3)]
    d = boot("dark4", t, other, "never-picture", until=lambda log: "HX_TROLL_RESCUE:ready" in log, cut=240, seconds=1800)
    return {"each_went_on_by_itself": all(r["ended"] == "off" and (r["graphics"] or {}).get("drew") is False and r["graphics"]["restarting"] is True for r in runs),
            "one_step_down_each_time": [(re.findall(r"default=(\S+)", r["grub"]) or [""])[0] for r in (*runs, d)] == ["0", "0", "2", "rescue"],
            "rescue_waits": d["ended"] == "seen" and d["colours"] > 1}, [*runs, d]


def update_file(breaks):
    """A newer version, signed with throwaway keys: the same image with a higher number, and with no desktop when it must fail."""
    keys, out, disk = WORK / "throwaway-keys", WORK / "proof.raucb", WORK / "update.raw"
    for p in (out, disk, WORK / "update.qcow2"):
        p.unlink(missing_ok=True)
    shutil.rmtree(keys, ignore_errors=True)
    need(shutil.disk_usage(WORK).free > 3 * B.RAW.stat().st_blocks * 512 // 2, "too little room to make an update file")
    make_release.keys(keys, True)
    def change(root):
        had = subprocess.run(["debugfs", "-R", "cat /usr/lib/os-release", str(root)], capture_output=True, text=True, check=True).stdout
        new = re.sub(r"(?m)^IMAGE_VERSION=.*$", "IMAGE_VERSION=209901010000", had)
        need(new != had, "the image has no version"); (WORK / "os-release").write_text(new); (WORK / "os-release").chmod(0o644)
        for line in ("rm /usr/lib/os-release", f"write {WORK}/os-release /usr/lib/os-release", "set_inode_field /usr/lib/os-release uid 0", "set_inode_field /usr/lib/os-release gid 0",
                     *(["rm /usr/bin/gnome-shell"] if breaks else [])):
            subprocess.run(["debugfs", "-w", "-R", line, str(root)], check=True, capture_output=True)
        look = lambda what: subprocess.run(["debugfs", "-R", what, str(root)], capture_output=True, text=True).stdout
        need("209901010000" in look("cat /usr/lib/os-release") and ("Inode:" in look("stat /usr/bin/gnome-shell")) != breaks, "the test version was not made")
    make_release.bundle(B.RAW, keys, out, True, change)
    head = json.dumps({"size": out.stat().st_size, "cert": (keys / "root.cert.pem").read_text()}).encode()
    with disk.open("wb") as f, out.open("rb") as g:
        f.write(head.ljust(1 << 20, b"\0")); shutil.copyfileobj(g, f, 4 << 20); f.truncate((f.tell() + 4095) // 4096 * 4096)
    out.unlink(); shutil.rmtree(keys)
    B.qemu_tool("qemu-img", "convert", "-f", "raw", "-O", "qcow2", disk, WORK / "update.qcow2"); disk.unlink()
    return WORK / "update.qcow2", "nvme", "TROLLUPDATE"


def update(t, other, breaks=False):
    n, second = "back" if breaks else "up", update_file(breaks)
    try:
        a = boot(n + "1", t, other, "update-in", second=second, seconds=10800)
        runs = [a, *([boot(n + "2", t, other, "update-after")] if breaks else []), boot(n + "3", t, other, "update-after")]
    finally:
        second[0].unlink(missing_ok=True)
    f, z = a["facts"], runs[-1]
    g, no = z["facts"], lambda k, word: (f.get(k) or {}).get("ok") is False and word in str(f[k].get("why"))
    checks = {**true(a, *UP), "off_without_a_key": no("off", "switched off"), "damaged_file_refused": no("damaged", "not a genuine"), "genuine_file_taken": (f.get("genuine") or {}).get("ok") is True,
              "nothing_without_a_yes": f.get("without_a_yes") is True, "installed_beside": f.get("install") == 0 and (f.get("state") or {}).get("state") == "trying" and f["state"].get("slot") == "B", **{"after_" + k: v for k, v in true(z, *UP, "file_kept").items()}}
    if breaks:
        tried = runs[1]
        return {**checks, "new_version_was_tried": "default=1" in tried["grub"] and tried["ended"] == "off" and (tried["health"] or {}).get("pass") is False,
                "went_back_by_itself": g.get("slot") == "A" and bool(f.get("version_before")) and g.get("version") == f["version_before"] and g.get("state") == "undone",
                "says_so": "went back" in str((g.get("said") or {}).get("text"))}, runs
    return {**checks, "new_version_runs": g.get("slot") == "B" and g.get("version") == "209901010000" and g.get("state") == "done"}, runs


def rescue_person(jobs, menu=True):
    """Opens the rescue screen from the start menu (menu=False: it has to come by itself) and types. jobs: [what to type, line by line], one after another."""
    state = {"menu": not menu, "done": 0}
    def act(log, press, mon):
        if not state["menu"] and "HX_GRUB:" in log:
            state["menu"] = True
            press("down " * 8 + "ret", 0.15)                          # the rescue screen is the last line
        answered = len(re.findall(r"HX_TROLL_RESCUE:\{", log))
        if "HX_TROLL_RESCUE:ready" in log and state["done"] <= answered and state["done"] < len(jobs):
            time.sleep(6)
            if state["done"]:
                press("ret"); time.sleep(4)                           # back to the menu
            for line in jobs[state["done"]]:
                press(B.typed(line), 0.15); time.sleep(5)
            state["done"] += 1
    return act


def right_moves(moved, first, undo):
    """Exactly these renames in exactly this order, and after each one both storages are whole: every part of the old one and of the
    restored one is there once, where it belongs, with the accounts it had. first: how many of the way in came before an undo."""
    way = [(f"{a}/{p}", f"{b}/{p}") for p in PLACES for a, b in (("live", "aside"), ("staged", "live"))]
    back = [(f"{a}/{p}", f"{b}/{p}") for p in PLACES for a, b in (("live", "staged"), ("aside", "live"))]
    if [tuple(m[:2]) for m in moved] != (way[:first] + back if undo else way):
        return False
    at = {p: {"live": "old", "aside": None, "staged": "new"} for p in PLACES}
    names = {}                                                    # fingerprint -> (part, old or new), from the first rename on
    for a, b, whose in moved:
        (from_, p), to = a.split("/", 1), b.split("/", 1)[0]
        at[p][to], at[p][from_] = at[p][from_], None
        for p in PLACES:
            for place, who in at[p].items():
                seen = (whose.get(p) or {}).get(place)
                if (seen is None) != (who is None) or who and names.setdefault((p, who), seen) != seen:
                    return False
    return all(names[p, "old"] != names[p, "new"] for p in PLACES)


def cut_restore(name, pc, other, second, key, first_cut, undo):
    """Restore the backup once more and pull the plug after rename number first_cut. Then finish it (or undo it) in the rescue
    screen, with the plug pulled after every single rename of that too. In between each time a normal start, which has to be held."""
    a = boot(name + "0", pc, other, "cut-restore", second=second, seconds=7200, cut=0, until=lambda log: log.count("HX_TROLL_MOVED:") >= first_cut or "HX_TROLL_RESCUE:{" in log,
             act=rescue_person([["5", "1", key, "1", "REPLACE"]]))
    runs, held, by_itself, later = [a], [], [], []
    for n in range(1, MOVES + 2):
        h = boot(f"{name}{n}-start", pc, other, "backup-check", seconds=1200, cut=0)
        held.append(h["ended"] == "off" and h["first"][-1:] == ["restore_waiting"] and h["health"] is None and h["facts"] == FAIL)
        r = boot(f"{name}{n}-go-on", pc, other, "cut-restore", seconds=1800, cut=0, until=lambda log: "HX_TROLL_MOVED:" in log or "HX_TROLL_RESCUE:{" in log,
                 act=rescue_person([["5", "2" if undo else "1"]], menu=False))
        by_itself.append("default=rescue" in r["grub"])
        runs += [h, r]; later += r["moved"]
        if not r["moved"]:
            break
    left = MOVES if undo else MOVES - first_cut                            # one plug pulled for each rename, and then one last start
    return {"cut_after_every_rename": len(a["moved"]) == first_cut and len(later) == left,
            "every_part_was_where_it_belongs": right_moves(a["moved"] + later, first_cut, undo),
            "every_start_was_held": len(held) == left + 1 and all(held), "rescue_came_by_itself": bool(by_itself) and all(by_itself),
            "then_it_ended_well": [row.get("ok") for row in runs[-1]["rescue"]] == [True]}, runs


def own_identity(old, rows):
    """A restored PC is still itself: the backup leaves the old PC's machine id out, so two PCs never share one."""
    ids = [old.get("machine"), *(r["facts"].get("machine") for r in rows)]
    return len(ids) > 1 and all(isinstance(m, str) and len(m) == 32 for m in ids) and ids[0] != ids[1] and ids[1:] == ids[1:2] * len(rows)


def backup(t, other):
    drive = backup_drive()
    second, empty = (drive, "usb", "TROLLBACKUP"), B.installed(500 * 10**9, name="target2")
    try:
        a = boot("back-up1", t, other, "backup-make", second=second, seconds=7200, until=lambda log: "\nHX_SAFETY:" in log, cut=1)
        key = str(a["facts"].pop("key", ""))
        key2 = str(a["facts"].pop("key2", ""))
        need(len(key) > 20 and len(key2) > 20 and key != key2, "no two recovery keys, so there is nothing to restore")
        b = boot("back-up2", empty, other, until=lambda log: "\nHX_TROLL_FIRST:ready" in log, cut=30)       # the new PC: storage made, nobody has an account
        wrong = key[:-1] + ("2" if key[-1] != "2" else "3")
        c = boot("back-up3", empty, other, second=second, seconds=7200, until=lambda log: log.count("HX_TROLL_RESCUE:{") >= 5, cut=5,
                 act=rescue_person([["5", "1", wrong], ["5", "1", key, "1"], ["3", "1"], ["6", "1"], ["1"]]))
        d = boot("back-up4", empty, other, "backup-check", second=second)
        # With the second key, which nobody confirmed. It works as well.
        on, e = cut_restore("on", empty, other, second, key2, 1, undo=False)
        on_after = boot("on-after", empty, other, "backup-check", second=second)
        off, g_ = cut_restore("undo", empty, other, second, key, MOVES, undo=True)
        off_after = boot("undo-after", empty, other, "backup-check", second=second)
    finally:
        drive.unlink(missing_ok=True); (WORK / "target2.qcow2").unlink(missing_ok=True)
    f, g, said = a["facts"], d["facts"], [r.get("ok") for r in c["rescue"]]
    data = g.get("database") or {}
    no = lambda k, word: isinstance(f.get(k), list) and f[k][:1] == [1] and word in str(f[k])
    status = f.get("status") or {}
    def same(row, newer):
        x = row["facts"]
        same_ = lambda k: isinstance(f.get(k), str) and len(f[k]) == 64 and x.get(k) == f[k]
        return same_("hash") and same_("accounts") and x.get("newer") == newer and x.get("marked") is True and (x.get("database") or {}).get("check") == "ok" and (row["health"] or {}).get("pass") is True
    return {**true(a, *UP, "one_place", "who_made"), "same_accounts": same(d, []) and f.get("newer") == [], "backup_waits_for_the_paper_key": no("waits_for_the_paper", "First confirm"),
            "a_wrong_paper_key_does_not_count": (f.get("not_the_paper") or {}).get("ok") is False, "the_right_one_does": (f.get("paper") or {}).get("ok") is True,
            "backup_made": bool(status.get("last_stored")) and status.get("result") in ("ok", "partial"),
            **{k: (r := f.get(k) or {}).get("stored") is True and r.get("over") is True and r.get("wish_over") is True and any("/troll-ai.slice/" in g for g in r.get("groups") or []) for k in ("by_service", "by_page")},
            "status_is_honest": bool(status.get("last_stored")) and (status.get("result") == "ok") == bool(status.get("last_complete")) == (not status.get("skipped") and not status.get("databases_not_checked")),
            **{"finish_" + k: v for k, v in on.items()}, "finished_is_the_backup": same(on_after, []), **{"undo_" + k: v for k, v in off.items()}, "undone_is_as_before": same(off_after, EVERY_PART),
            "new_pc_was_empty": b["ended"] == "seen", "wrong_key_refused": said[:1] == [False], "right_key_restores": said[1:2] == [True], "files_copied_off": said[2:3] == [True],
            "report_written": said[3:4] == [True], "start_repaired": said[4:5] == [True] and (d["health"] or {}).get("pass") is True,
            "same_files_to_the_last_byte": isinstance(f.get("hash"), str) and len(f["hash"]) == 64 and g.get("hash") == f["hash"], "new_pc_keeps_its_own_identity": own_identity(f, [d, on_after, off_after]),
            **{"new_" + k: v for k, v in true(d, "core_up", "owner").items()}, "live_database_whole": data.get("check") == "ok" and data.get("whole") is True and data.get("rows", 0) > 0,
            "on_the_other_drive": g.get("off_drive") == {"copied_off": True, "report": 1}}, [a, b, c, d, *e, on_after, *g_, off_after]


def evidence(t, other):
    a = boot("crash1", t, other, "crash")
    b = boot("crash2", t, other, "crash-after")
    f = b["facts"]
    return {"crashed_and_restarted": a["ended"] == "off" and "broken" not in a["facts"], **true(b, *UP), "crash_known": "kernel-crash:kernel" in (f.get("events") or []),
            "not_called_a_power_cut": isinstance(f.get("events"), list) and "power-lost:power" not in f["events"], "names_of_functions_kept": "sysrq" in str(f.get("report")),
            "told_in_plain_english": any("crashed" in e for e in f.get("page") or [])}, [a, b]


def sleep(t, other):
    woken = [False]
    def act(log, press, mon):
        if "HX_SAFETY_SLEEP:" in log and not woken[0] and (query(mon, "query-status") or {}).get("status") == "suspended":
            time.sleep(20); query(mon, "system_wakeup"); woken[0] = True
    a = boot("sleep1", t, other, "sleep", act=act)
    return {**true(a, *UP, "job", "slept", "job_gone", "not_stopped", "same_start", "core_answers", "download_door_open", "new_work", "stop_works"), "was_really_asleep": woken[0]}, [a]


PARTS = {"stop": stop, "stop-time": stop_time, "stop-load": stop_load, "stop-clear": stop_clear, "stop-gap": stop_gap, "stop-core": stop_core, "hive": hive, "stop-answers": stop_answers, "stop-broken": stop_broken, "stop-hangs": stop_hangs, "copy": copy, "kill": kill, "graphics": graphics, "no-screen": no_screen, "no-copy": no_copy, "update-back": lambda t, o: update(t, o, True), "update": update, "backup": backup, "evidence": evidence, "sleep": sleep}


def main(names):
    need(all(n in PARTS for n in names), "unknown part. " + __doc__)
    for tool in ("rauc", "mksquashfs", "debugfs", "e2fsck", "openssl") if {"update", "update-back"} & set(names or PARTS) else ():
        need(shutil.which(tool) or tool == "rauc" and os.environ.get("HX_RAUC"), "missing tool: " + tool)
    need(B.RAW.is_file() and make_release.partition(B.RAW, 1)[0] == "TROLL_TEST_ONLY", "this needs the proof image: build.py build --proof")
    os.environ.setdefault("HX_BUILD_SLOT", ""); B.kvm_runner.WORK = WORK; B.kvm_runner.firmware_files()
    other = B.windows_drive(); before, bad = B.sha256_file(other), 0
    for name in names or PARTS:
        target = B.installed(500 * 10**9)
        try:
            checks, runs = PARTS[name](target, other)
        except Exception as exc:                                      # this part failed, the others still get their turn
            checks, runs = {"broke: " + repr(exc)[:300]: False}, []
        finally:
            target.unlink(missing_ok=True)
        checks["other_drive_unchanged"] = B.sha256_file(other) == before
        bad += B.report("safety-" + name, checks, runs)
    print("NOT_RUN", json.dumps(NOT_RUN, indent=1))
    return 1 if bad else 0


if __name__ == "__main__":
    os.environ["PATH"] += ":/usr/sbin:/sbin"
    sys.exit(main(sys.argv[1:]))
