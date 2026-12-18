"""Focus 6 three-boot proof: SeaBIOS -> GRUB -> Debian 13 straight from the raw disk (no -kernel, no -initrd,
-nic none). Writes RUNTIME/focus6-kvm-evidence.json (run in WSL as hexgenie, after disk_builder.py build).

  python3 kvm_runner.py
"""
from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVIDENCE, RUNTIME, WORK, canonical, need, sha256_bytes, sha256_file
from disk_builder import ART, RAW, c_free_gb, guard, marker, qemu_base, run_qemu

BOOT_TIMEOUT = 1500


def boot_argv(n: int, serial: Path) -> list[str]:
    argv = qemu_base(serial, 4096) + ["-boot", "strict=on",
                                      "-drive", f"file={RAW},format=raw,if=none,id=os,cache=writeback",
                                      "-device", "virtio-blk-pci,drive=os,bootindex=0"]
    if n == 1:  # signed test bundles, read-only
        argv += ["-drive", f"file={ART},format=raw,if=none,id=art,readonly=on", "-device", "virtio-blk-pci,drive=art"]
    need("-kernel" not in argv and "-initrd" not in argv and "none" == argv[argv.index("-nic") + 1], "boot argv")
    return argv


def grub_lines(console: str):
    return [l[l.index("HX_GRUB:"):].strip() for l in console.splitlines() if "HX_GRUB:" in l]


def judge(b1, b2, b3) -> dict:
    """Pure verdict over the three markers (unit-tested)."""
    v = {}

    def ok(f):  # a missing key in a failure marker is a FAIL, never a crash
        try:
            return bool(f())
        except (KeyError, TypeError, AttributeError):
            return False
    v["boot1_pass"] = ok(lambda: b1 and b1.get("pass") and b1.get("slot") == "A")
    v["boot1_trixie"] = ok(lambda: b1 and b1["os"]["codename"] == "trixie")
    v["boot1_root_ro_state_rw"] = ok(lambda: b1 and b1["os"]["root_mount"] == "ro" and b1["os"]["state_mount"] == "rw")
    v["boot1_apparmor_enforce"] = ok(lambda: b1 and b1["apparmor"]["coordinator_label"] == "hexgenie-coordinator (enforce)")
    v["boot1_zero_tcp"] = ok(lambda: b1 and b1["apparmor"]["tcp_listen_host_ns"] == 0
                               and b1["apparmor"]["tcp_listen_coordinator_ns"] == 0)
    v["boot1_journeys"] = ok(lambda: b1 and b1["journeys"].get("pass"))
    v["boot1_sway_stop"] = ok(lambda: b1 and b1["sway"]["bound_mod4_escape"] and b1["sway"]["bound_xf86stop"]
                                and b1["sway"]["stop_file"] and b1["sway"]["stop_latched"])
    v["boot1_kiosk"] = ok(lambda: b1 and b1["kiosk"].get("pass"))
    v["boot1_rauc_refuses_wrong_key"] = ok(lambda: b1 and b1["install_wrong_key"]["rc"] != 0)
    v["boot1_rauc_installs_faulty_b"] = ok(lambda: b1 and b1["install_faulty_b"]["rc"] == 0)
    ga = (b1 or {}).get("grubenv_after", {})
    v["boot1_grubenv_primary_b"] = ga.get("ORDER") == "B A" and ga.get("B_OK") == "1" and ga.get("B_TRY") == "0"
    v["boot2_slot_b_refused"] = ok(lambda: b2 and b2.get("slot") == "B" and b2.get("pass"))
    g2 = (b2 or {}).get("grubenv", {})
    v["boot2_b_try_set"] = g2.get("B_TRY") == "1"
    v["boot3_fallback_a"] = ok(lambda: b3 and b3.get("slot") == "A")
    v["boot3_canary_intact"] = ok(lambda: b3 and b3.get("canary_intact"))
    v["boot3_coordinator_uds"] = ok(lambda: b3 and b3["journeys"].get("pass"))
    v["boot3_pass"] = ok(lambda: b3 and b3.get("pass"))
    v["pass"] = all(v.values())
    return v


def main():
    guard()
    need(RAW.exists() and ART.exists(), "run disk_builder.py build first")
    build = json.loads((WORK / "build-result.json").read_text("utf-8"))
    need(build.get("pass"), "disk build did not pass")
    pristine = WORK / "hexgenie-debian13.pristine.raw"  # every run starts from the as-built disk
    if pristine.exists() and pristine.stat().st_mtime > (WORK / "build-result.json").stat().st_mtime:
        shutil.copyfile(pristine, RAW)
    else:
        shutil.copyfile(RAW, pristine)
    raw_before = sha256_file(RAW)
    boots, markers = [], {}
    for n in (1, 2, 3):
        serial = WORK / f"boot{n}-console.log"
        argv = boot_argv(n, serial)
        rc, err, wall, console = run_qemu(argv, serial, BOOT_TIMEOUT)
        shutil.copyfile(serial, RUNTIME / f"focus6-boot{n}-console.log")
        markers[n] = marker(console, f"HX_FOCUS6_BOOT{n}:")
        boots.append({"boot": n, "qemu_rc": rc, "qemu_stderr": err, "wall_s": wall, "argv": argv,
                      "console_sha256": sha256_file(serial), "console_bytes": serial.stat().st_size,
                      "grub": grub_lines(console), "health": marker(console, "HX_HEALTH:"),
                      "kernel_panic": "Kernel panic" in console, "marker_found": markers[n] is not None})
        if markers[n] is None:
            break
    verdict = judge(markers.get(1), markers.get(2), markers.get(3))
    evidence = {"schema": "hexgenie.focus6.kvm-evidence.v1", "checked": datetime.now(timezone.utc).isoformat(),
                "raw": str(RAW), "raw_sha256_before_boot1": raw_before, "build": {k: build[k] for k in
                ("guest", "payload", "lock_sha256", "vendor_lock_sha256", "console_sha256", "wall_s")},
                "boots": boots, "markers": {f"boot{n}": m for n, m in markers.items()}, "verdict": verdict,
                "c_free_gb": round(c_free_gb(), 1)}
    evidence["evidence_body_sha256"] = sha256_bytes(canonical(evidence))
    EVIDENCE.write_text(json.dumps(evidence, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": verdict, "evidence": str(EVIDENCE), "sha256": sha256_file(EVIDENCE),
                      "boots": [{k: b[k] for k in ("boot", "qemu_rc", "wall_s", "marker_found", "grub")} for b in boots]}))
    return 0 if verdict["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
