#!/usr/bin/env python3
"""Read-only preflight for the machine that will run the public W25 custodian kit.

Source of every expected value: docs/genesis-1217/IAN-EVALUATION.md (sections 1-3).
Reads OS facts and, if you pass them, the public zip / extracted kit bytes (hashing only).
Writes nothing, uses no network, and runs exactly one child: `/usr/bin/python3 -IB -VV`.
It never executes anything from the kit and never touches cases, ratings or outputs.

Exit 0 = every check PASS. 1 = any FAIL. 2 = no FAIL but something NOT_CHECKED
(Landlock ABI is NOT_CHECKED unless you pass --probe-landlock-abi).
"""
import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ZIP_SHA = "cbd5e67a7b354c2d5bdc89915f0c8f787e08545a3cf264e0d0b3df579865a75d"
ZIP_ENTRIES, ZIP_BYTES, SUMS_LINES = 24, 115935, 23
KIT_ROOT = "/srv/hive-verify/"  # sealed runs require a copy under here
SCRATCH = "ledger/overseer/packets/W03-HOST/a1"  # custodian.md: host must write scratch here
LANDLOCK_ABI = 7
KERNEL_RE = re.compile(r"^6\.18(?:[.+-]|$)")
SYS_PYTHON = "/usr/bin/python3"
SUMS_RE = re.compile(r"^([0-9a-f]{64}) [ *](.+)$")


def row(name, expected, actual, ok, note=None):
    r = {"check": name, "expected": expected, "actual": actual,
         "status": "PASS" if ok else "FAIL"}
    if note:
        r["note"] = note
    return r


def unchecked(name, expected, why):
    return {"check": name, "expected": expected, "actual": None,
            "status": "NOT_CHECKED", "note": why}


def landlock_abi_probe():
    """Query-only: landlock_create_ruleset(NULL, 0, VERSION) creates no ruleset, restricts nothing."""
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    v = libc.syscall(444, None, ctypes.c_size_t(0), ctypes.c_uint32(1))  # 444 = landlock_create_ruleset
    return int(v) if v >= 0 else "error:errno=%d" % ctypes.get_errno()


def gather(probe_abi=False):
    f = {"system": platform.system(), "machine": platform.machine(), "kernel": platform.release(),
         "uid": os.getuid() if hasattr(os, "getuid") else None,
         "gid": os.getgid() if hasattr(os, "getgid") else None,
         "python": None, "lsm": None, "abi": None}
    try:
        p = subprocess.run([SYS_PYTHON, "-IB", "-VV"], capture_output=True, text=True, timeout=10, check=False)
        f["python"] = " ".join((p.stdout or p.stderr).split()[:2]) or None
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        f["lsm"] = Path("/sys/kernel/security/lsm").read_text().strip().split(",")
    except OSError:
        pass
    if probe_abi and f["system"] == "Linux":
        try:
            f["abi"] = landlock_abi_probe()
        except (OSError, AttributeError, ValueError):
            f["abi"] = "error:probe_failed"
    return f


def evaluate(f):
    """Pure function of the gathered facts (tests feed it fake facts)."""
    rows = [
        row("os", "Linux", f["system"], f["system"] == "Linux"),
        row("machine", "x86_64", f["machine"], f["machine"] == "x86_64"),
        row("uid", 1000, f["uid"], f["uid"] == 1000),
        row("gid", 1000, f["gid"], f["gid"] == 1000),
        row("system_python", "Python 3.12.3", f["python"], f["python"] == "Python 3.12.3",
            "from `%s -IB -VV`" % SYS_PYTHON),
        row("kernel", "6.18.x", f["kernel"], bool(KERNEL_RE.match(f["kernel"] or ""))),
    ]
    if f["lsm"] is None:
        rows.append(unchecked("landlock_in_lsm_list", "landlock listed", "/sys/kernel/security/lsm unreadable"))
    else:
        rows.append(row("landlock_in_lsm_list", "landlock listed", "listed" if "landlock" in f["lsm"] else "absent",
                        "landlock" in f["lsm"], "enabled-in-kernel only; says nothing about the ABI number"))
    a = f["abi"]
    why = "kit has no verified Landlock command; this helper's probe is not kit-verified"
    if a is None:
        rows.append(unchecked("landlock_abi", LANDLOCK_ABI, "not probed (pass --probe-landlock-abi). " + why))
    elif isinstance(a, str):
        rows.append(row("landlock_abi", LANDLOCK_ABI, a, False, why))
    elif a == LANDLOCK_ABI:
        rows.append(row("landlock_abi", LANDLOCK_ABI, a, True, why))
    elif a < LANDLOCK_ABI:
        rows.append(row("landlock_abi", LANDLOCK_ABI, a, False, why))
    else:
        rows.append(unchecked("landlock_abi", LANDLOCK_ABI,
                              "ABI %d is newer than 7; kit text does not say exact or minimum. Ask the owner." % a))
    return rows


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_zip(path):
    """Public kit zip: size, SHA-256, entry count. Reads bytes only; extracts nothing."""
    rows = [row("zip_bytes", ZIP_BYTES, os.path.getsize(path), os.path.getsize(path) == ZIP_BYTES)]
    d = sha256_file(path)
    rows.append(row("zip_sha256", ZIP_SHA, d, d == ZIP_SHA))
    try:
        with zipfile.ZipFile(path) as z:
            n = len(z.infolist())
        rows.append(row("zip_entries", ZIP_ENTRIES, n, n == ZIP_ENTRIES))
    except zipfile.BadZipFile:
        rows.append(row("zip_entries", ZIP_ENTRIES, "not a zip", False))
    return rows


def check_kit(kit):
    """Extracted kit: location, SHA256SUMS (hash-only, names reported on failure), scratch writability."""
    root = Path(os.path.realpath(kit))
    rows = [row("kit_location", KIT_ROOT + "<dir>", str(root),
                str(root).startswith(KIT_ROOT) and root.is_dir(), "realpath; symlinks resolved")]
    sums = root / "SHA256SUMS"
    if not sums.is_file():
        return rows + [row("sha256sums", "present", "missing", False)]
    lines = [ln for ln in sums.read_text(encoding="utf-8").splitlines() if ln.strip()]
    rows.append(row("sha256sums_lines", SUMS_LINES, len(lines), len(lines) == SUMS_LINES))
    bad = []
    for k, ln in enumerate(lines, 1):
        m = SUMS_RE.match(ln)
        if not m:
            bad.append("<malformed line %d>" % k)
            continue
        want, name = m.groups()
        target = Path(os.path.realpath(root / name))
        if name.startswith("/") or ".." in Path(name).parts or root not in target.parents or not target.is_file():
            bad.append(name)
        elif sha256_file(target) != want:
            bad.append(name)
    rows.append(row("sha256sums_match", "all OK", "%d/%d OK" % (len(lines) - len(bad), len(lines)), not bad,
                    ("failed: " + ", ".join(bad) + ". Stop; report file names only.") if bad else None))
    sd = root / SCRATCH
    rows.append(row("scratch_writable", SCRATCH, "writable" if os.access(sd, os.W_OK) else "not writable/missing",
                    os.access(sd, os.W_OK), "os.access query only; nothing is created"))
    return rows


def verdict(rows):
    if any(r["status"] == "FAIL" for r in rows):
        return 1
    return 2 if any(r["status"] == "NOT_CHECKED" for r in rows) else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--zip", help="path to W25-custodian-s14.zip (hash + count only)")
    ap.add_argument("--kit", help="extracted kit root, e.g. /srv/hive-verify/s14-kit (hash + access check only)")
    ap.add_argument("--probe-landlock-abi", action="store_true", help="query-only Landlock ABI version syscall")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rows = evaluate(gather(a.probe_landlock_abi))
    if a.zip:
        rows += check_zip(a.zip)
    if a.kit:
        rows += check_kit(a.kit)
    code = verdict(rows)
    if a.json:
        print(json.dumps({"verdict": ["PASS", "FAIL", "INCOMPLETE"][code], "checks": rows}, sort_keys=True))
    else:
        for r in rows:
            print("%-11s %-20s expected=%s actual=%s%s" % (r["status"], r["check"], r["expected"], r["actual"],
                                                          "  (%s)" % r["note"] if r.get("note") else ""))
        print("VERDICT:", ["PASS", "FAIL", "INCOMPLETE (NOT_CHECKED items remain)"][code])
    return code


if __name__ == "__main__":
    sys.exit(main())
