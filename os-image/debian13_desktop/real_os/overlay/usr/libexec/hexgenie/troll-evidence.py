#!/usr/bin/python3 -IB
"""What went wrong before the last restart, kept as short facts (troll_safe.note) and told in plain English.

  start   once per start: did the PC go down properly, did the kernel leave a crash report, which system services failed
  stop    the PC is being switched off or restarted properly

No log text is kept: a line in a log can hold a file name or a sentence. From a kernel crash report only the names of kernel
functions stay, at most five reports of 64 KB. The full system log is a separate thing with its own limit (journald.conf.d)."""
import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_safe as safe

RUNNING = safe.STATE / "running"
CRASHES = safe.STATE / "crashes"
PSTORE = Path("/var/lib/systemd/pstore")
KEEP, MAX = 5, 64 << 10
FUNCTION = re.compile(r"\] +(?:\? )?((?:RIP: 0010:)?[A-Za-z_][A-Za-z0-9_.]{0,80}\+0x[0-9a-f]+/0x[0-9a-f]+(?: \[[a-z0-9_]{1,40}\])?)")
UNIT_FAILED, OUT_OF_MEMORY = "d9b373ed55a64feb8242e02dbe79a49c", "fe6faa94e7774663a0da52717891d8ef"

NAMES = {"core": "the AI part", "trollie": "Trollie", "desktop": "the desktop", "network": "the network part"}
# kind -> (what happened, what it means or what to do). {about} and the row's own numbers may be used.
WORDS = {
    "restarted": ("{name} stopped answering", "I restarted only that part. If it happens often, tell your helper."),
    "gave-up": ("{name} kept stopping", "I restarted it three times and then left it. Restart the PC. If that does not help, use the safe screen."),
    "left-alone-obs": ("The desktop did not answer while OBS was open", "I left it alone so your recording or stream was not cut."),
    "graphics-dark": ("A start showed no picture", "The basic screen is used until you try the graphics card again, under Graphics."),
    "graphics-driver": ("The NVIDIA driver did not start", "The basic screen is used until you try the graphics card again, under Graphics."),
    "graphics-unsigned": ("Secure Boot did not let the NVIDIA driver in", "It needs your own signature once. Open Terminal and type  sudo troll-sign ."),
    "backup-failed": ("A backup did not finish", "The older backups are still good. The Backups part says why."),
    "update-done": ("A new version was installed", "It works."),
    "update-undone": ("A new version did not start properly", "The PC went back to the version before. Your files are as they were."),
    "update-interrupted": ("An update was interrupted", "Nothing changed. You can try again."),
    "update-failed": ("An update was not installed", "Nothing changed. The Updates part says why."),
    "power-lost": ("The PC went off without shutting down", "The power went, it was switched off at the button, or it froze. Your files were checked at the next start."),
    "kernel-crash": ("The heart of the system crashed and the PC restarted itself", "One time can be bad luck. More often points to a driver or to faulty memory. A report for your helper is kept."),
    "graphics-card-error": ("The graphics card reported an error (number {code})", "Close games and other heavy apps. If it comes back, check the card's power cable and tell your helper the number."),
    "out-of-memory": ("The PC ran out of memory", "One program was ended to save the rest. Close some apps, or use a smaller AI model."),
    "drive-error": ("A drive could not be read or written properly ({count} times)", "Make a backup now. A drive that does this may be failing."),
    "service-failed": ("A part of the system stopped: {about}", "Most of these repair themselves. If something does not work, tell your helper this name."),
    "slept-while-working": ("The PC went to sleep while Trollie was working", "I stopped that work, so nothing goes on without you. Clear STOP to continue."),
}


def tell_plain(row):
    what, meaning = WORDS.get(row.get("kind"), ("Something happened that I have no words for ({kind})", ""))
    values = {**{k: v for k, v in row.items() if isinstance(v, (str, int))}, "name": NAMES.get(row.get("about"), str(row.get("about")))}
    values = {"code": "?", "count": "?", **values}
    text = what.format_map(values)
    return {"at": int(row["at"]), "what": text[:1].upper() + text[1:], "meaning": meaning}


def crash_report(text):
    """(facts, the names of kernel functions). Nothing else from the report is kept."""
    facts = {"panic": int("Kernel panic" in text)}
    xid = re.findall(r"NVRM: Xid \([^)]{0,60}\): (\d{1,4})", text)
    if xid:
        facts["xid"] = int(xid[-1])
    return facts, "\n".join(m[1] for m in map(FUNCTION.search, text.splitlines()) if m)[:MAX]


def take_crashes(store=PSTORE, to=CRASHES, home=None):
    """systemd-pstore moved the reports here from the PC's own small memory. Returns how many crashes there were."""
    parts = sorted(p for p in store.rglob("*") if p.is_file() and not p.is_symlink()) if store.is_dir() else []
    if not parts:
        return 0
    text = "\n".join(p.read_bytes()[-(4 << 20):].decode("utf-8", "replace") for p in parts)
    facts, names = crash_report(text)
    safe.note("kernel-crash", "kernel", home, **facts)
    to.mkdir(mode=0o700, parents=True, exist_ok=True)
    safe.troll_owner.write(to / time.strftime("%Y%m%d-%H%M%S.txt"), names + "\n")
    for old in sorted(to.glob("*.txt"))[:-KEEP]:
        old.unlink()
    for p in parts:
        p.unlink()
    return 1


def journal(*match, boot="-1"):
    code, text = safe.run("journalctl", "-b", boot, "-o", "json", "-n", "5000", "--no-pager", "--output-fields=UNIT,MESSAGE,MESSAGE_ID", *match, timeout=60)
    out = []
    for line in text.splitlines() if not code else ():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out


def last_time(units, kernel):
    """Facts from the log of the start before this one: [(kind, about, numbers)]."""
    out = []
    names = Counter(r.get("UNIT") for r in units if r.get("MESSAGE_ID") == UNIT_FAILED)
    for name, count in names.most_common(5):
        if isinstance(name, str) and re.fullmatch(r"[a-z][A-Za-z0-9@_-]{1,50}\.(service|mount|socket)", name) and "@" not in name:
            out.append(("service-failed", name, {"count": count}))
    if any(r.get("MESSAGE_ID") == OUT_OF_MEMORY for r in units) or any("Out of memory: Killed process" in str(r.get("MESSAGE")) for r in kernel):
        out.append(("out-of-memory", "memory", {}))
    text = [str(r.get("MESSAGE")) for r in kernel]
    xid = [m[1] for m in (re.search(r"NVRM: Xid \([^)]{0,60}\): (\d{1,4})", t) for t in text) if m]
    if xid:
        out.append(("graphics-card-error", "graphics", {"code": int(xid[-1]), "count": len(xid)}))
    bad = sum(bool(re.search(r"(critical medium error|I/O error), dev (sd|nvme)|EXT4-fs error", t)) for t in text)
    if bad:
        out.append(("drive-error", "drive", {"count": bad}))
    return out


def start():
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    before = safe.load(RUNNING).get("boot")
    if before == boot:                       # only this service was restarted
        return
    crashed = take_crashes()
    if before and not crashed:
        safe.note("power-lost", "power")
    if before or safe.load(safe.STATE / "seen.json"):
        for kind, about, facts in last_time(journal(f"MESSAGE_ID={UNIT_FAILED}", f"MESSAGE_ID={OUT_OF_MEMORY}"), journal("-k")):
            safe.note(kind, about, **facts)
    safe.save(safe.STATE / "seen.json", {"boot": boot})
    safe.save(RUNNING, {"boot": boot})
    safe.tell("HX_TROLL_EVIDENCE:" + json.dumps({"clean_before": not before, "crash": crashed, "last": safe.notes()[-3:]}))


def stop():
    if safe.run("systemctl", "is-system-running", timeout=10)[1] == "stopping":
        RUNNING.unlink(missing_ok=True)
        fd = os.open(RUNNING.parent, os.O_RDONLY)
        os.fsync(fd); os.close(fd)


if __name__ == "__main__":
    {"start": start, "stop": stop}[sys.argv[1]]()
