"""Focus 6 three-boot proof: SeaBIOS -> GRUB -> Debian 13 straight from the raw disk (no -kernel, no -initrd,
-nic none). Writes RUNTIME/focus6-kvm-evidence.json (run in WSL as hexgenie, after disk_builder.py build).

  python3 kvm_runner.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
import trixie_pins
from common import DEBS, EVIDENCE, REPORTS, WORK, canonical, need, sha256_bytes, sha256_file
from disk_builder import ART, RAW, QENV, QROOT, c_free_gb, guard, marker, qemu_base, run_qemu

BOOT_TIMEOUT = 3600  # boot 1 now also runs the H1a and Home Room kiosk gates (proof only)
H1A_ROWS = ("roundtrip", "subframe", "wrong_document", "stale_capability", "token_refresh", "forbidden", "effects",
            "restart_resync", "disconnect_offline", "p95", "renderer_wedge", "stop_latch", "escape_home")
# The 13 H1a rows, eight Home Room rows and the native Genie keyboard journey.
H1A_GATES = ("room_document", "room_render", "room_csp", "room_fallback") + H1A_ROWS + (
    "room_recovery", "room_home", "room_load_fallback", "room_crash_fallback", "native_intent")


OVMF_DEB = "ovmf_2025.02-8+deb13u1_all.deb"
OVMF_PIN = "78e0d54df11fc77406cb7a0bc9a39e5bca6d1cbe06556b91d9a73491c52decdf"


def firmware_files():
    """Verify the Debian test firmware and copy just the two pflash files. Never use host NVRAM."""
    import io
    import tarfile

    common.check_build_slot()
    entry = trixie_pins.parse_index(trixie_pins.verify_release()[-1])["ovmf"]
    archive = DEBS / OVMF_DEB
    need(not archive.is_symlink() and archive.is_file() and archive.resolve() == archive
         and trixie_pins.deb_name({"filename": entry["Filename"]}) == OVMF_DEB
         and entry["SHA256"] == OVMF_PIN == sha256_file(archive), "OVMF pin mismatch")
    raw = subprocess.run(["/usr/bin/dpkg-deb", "--fsys-tarfile", str(archive)], capture_output=True, check=True).stdout
    hashes = {}
    with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
        for f in ("OVMF_CODE_4M.fd", "OVMF_VARS_4M.fd"):
            m = tar.getmember("./usr/share/OVMF/" + f)
            need(m.isfile() and 0 < m.size <= 4 << 20, "unexpected OVMF file")
            target = WORK / f
            need(not target.is_symlink(), "unexpected firmware target")
            common.write_output(target, tar.extractfile(m).read())
            hashes[f] = sha256_file(target)
    return {"deb_sha256": OVMF_PIN, "files_before_boot": hashes, "secure_boot": "NOT_RUN"}


def valid_recovery(b1):
    x = b1.get("dbos_recovery", {})
    flags = {"same_workflow", "three_inputs", "one_per_item", "no_duplicate_exports",
             "preserved_commits", "output_content"}
    return (x.get("pass") is True and x.get("checks") == dict.fromkeys(flags, True)
            and all(v is True for v in x["checks"].values())
            and all(type(x.get(k)) is int and x[k] > 1 for k in ("before", "after"))
            and x["before"] != x["after"] and type(x.get("completed_before_crash")) is int
            and x["completed_before_crash"] in (1, 2) and x.get("completed_after_restart") == 3)


def valid_hosting(boot):
    """Do not accept a lone pass flag, a missing sandbox or a socket-creation failure."""
    host = boot["hosting"]
    kinds = ("flat", "pod", "browse")
    if (host["pass"] is not True or host["reachable_before"] is not True or host["reachable_after"] is not True
            or host["x11_control"] is not True or host["same_uid_denied"] is not True or host["errors"] != [] or set(host["apps"]) != set(kinds)):
        return False
    for kind in kinds:
        app = host["apps"][kind]
        if (app["pass"] is not True or app["label"] not in (
                f"hexgenie-host-{kind}//&hexgenie-launch-{kind} (enforce)",
                f"hexgenie-launch-{kind}//&hexgenie-host-{kind} (enforce)")
                or app["same_display_socket"] is not True or app["zero_caps"] is not True or app["interfaces"] != ["lo"]
                or app["private"] is not True or app["no_new_privileges"] is not True or app["display"] is not False
                or app["flatpak"] is not (kind == "flat") or app["podman"] is not (kind == "pod")):
            return False
        for name, allowed in (("display_alias", (1, 2, 13)), ("uds", (1, 2, 13)), ("x11", (1, 2, 13)), ("policy", (1, 2, 13)), ("unix", (0,)),
                              ("ipv4", (1, 13, 97)), ("ipv6", (1, 13, 97))):
            if type(app[name]) is not int or app[name] not in allowed:
                return False
    if len(host["switch"]) != 3:
        return False
    for step, enabled in zip(host["switch"], (True, False, True)):
        counts = step["counters"]
        expected = {"no-grant-hx" + k: int(not enabled) for k in kinds}
        if enabled:
            expected.update({"offline-hx" + k: 1 for k in kinds})
        if (step["enabled"] is not enabled or set(counts) != set(expected)
                or any(type(counts[k]) is not int or counts[k] < v for k, v in expected.items())):
            return False
    return True


def _hex(value, n=64):
    return isinstance(value, str) and len(value) == n and all(c in "0123456789abcdef" for c in value)


def valid_provenance(p, firmware) -> bool:
    """A report is only as good as its label: source commit, dirty-tree state with the hash of the changes and of
    the carried patch, payload and image hashes, firmware and a variant string. Missing anything fails."""
    try:
        if not (isinstance(p, dict) and _hex(p.get("source_commit"), 40) and isinstance(p.get("tree_dirty"), bool)
                and _hex(p.get("payload_tar_sha256")) and _hex(p.get("image_raw_sha256"))
                and p.get("firmware") in ("bios", "uefi") and p.get("firmware") == firmware
                and isinstance(p.get("variant"), str) and p["variant"].strip()):
            return False
        if p["tree_dirty"]:
            return _hex(p.get("tree_diff_sha256")) and _hex(p.get("carried_patch_sha256"))
        return p.get("tree_diff_sha256") is None
    except (KeyError, TypeError, AttributeError):
        return False


def create_trial(path: Path) -> dict:
    """One private overlay spans all three boots. The pristine RAW backing opens read-only."""
    common.check_build_slot()
    need(path.parent.parent == WORK, "trial must use a private slot directory")
    common.checked_output(path)
    img = QROOT / "usr/bin/qemu-img"
    need(not RAW.is_symlink() and not path.is_symlink() and not path.exists(), "unexpected boot disk path")
    subprocess.run([img, "create", "-q", "-f", "qcow2", "-F", "raw", "-b", RAW, path],
                   check=True, env=QENV, timeout=60)
    metadata = json.loads(subprocess.check_output(
        [img, "info", "--output=json", path], env=QENV, timeout=60))
    need(metadata["format"] == "qcow2" and metadata["backing-filename-format"] == "raw"
         and metadata["full-backing-filename"] == str(RAW)
         and metadata["virtual-size"] == RAW.stat().st_size, "unexpected trial backing")
    return {k: metadata[k] for k in ("format", "full-backing-filename", "backing-filename-format", "virtual-size")}


def boot_argv(n: int, serial: Path, uefi=False, trial: Path | None = None) -> list[str]:
    argv = qemu_base(serial, 4096) + ["-boot", "strict=on",
                                      "-drive", f"file={trial or WORK / 'proof.qcow2'},format=qcow2,if=none,id=os,cache=writeback",
                                      "-device", "virtio-blk-pci,drive=os,bootindex=0"]
    if uefi:
        argv += ["-drive", f"if=pflash,format=raw,unit=0,readonly=on,file={WORK}/OVMF_CODE_4M.fd",
                 "-drive", f"if=pflash,format=raw,unit=1,file={WORK}/OVMF_VARS_4M.fd"]
    if n == 1:  # signed test bundles, read-only
        argv += ["-drive", f"file={ART},format=raw,if=none,id=art,readonly=on", "-device", "virtio-blk-pci,drive=art"]
    need("-kernel" not in argv and "-initrd" not in argv and "none" == argv[argv.index("-nic") + 1], "boot argv")
    return argv


def grub_lines(console: str):
    return [l[l.index("HX_GRUB:"):].strip() for l in console.splitlines() if "HX_GRUB:" in l]


def judge(b1, b2, b3, firmware=None, provenance=None) -> dict:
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
    for gate in H1A_GATES:  # one required verdict key per H1a gate; NOT_RUN, FAIL or a missing row all fail
        v["h1a_" + gate] = ok(lambda: b1["h1a"]["rows"][gate]["status"] == "PASS" and b1["h1a"]["rows"][gate]["gate"] == gate)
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
    if firmware is not None:
        v["firmware"] = ok(lambda: firmware in ("bios", "uefi") and
                            all(m["os"]["firmware"] == firmware for m in (b1, b2, b3)))
        v["desktop_slots"] = ok(lambda: all(m["os"]["root_slots_mib"] == [6144, 6144]
                                          and m["os"]["esp_mib"] == 256 for m in (b1, b2, b3)))
        v["hosting"] = ok(lambda: valid_hosting(b1))
        v["dbos"] = ok(lambda: b1["journeys"]["health"]["dbos"] is True
                       and b3["journeys"]["health"]["dbos"] is True and valid_recovery(b1))
        v["provenance"] = valid_provenance(provenance, firmware)  # a report without its label never passes
    v["pass"] = all(v.values())
    return v


def _check_trial_inputs(target, prefix, firmware):
    """Do not touch a console, firmware copy, trial or report until this slot and lock match."""
    common.check_build_slot()
    need((WORK, REPORTS) == common.build_paths(os.environ.get("HX_BUILD_SLOT", "")),
         "boot outputs must use the selected HX_BUILD_SLOT")
    need(RAW.parent == ART.parent == WORK and target == REPORTS / f"{prefix}-kvm-evidence.json",
         "boot inputs and evidence must use the selected slot")
    result = WORK / "build-result.json"
    for path in (RAW, ART, result):
        need(not path.is_symlink() and path.is_file() and path.resolve() == path, "invalid build input")
    build = json.loads(result.read_text("utf-8"))
    need(build.get("pass") is True and build.get("raw") == str(RAW), "disk build did not pass for this slot")
    selected = trixie_pins.image_lock()
    trixie_pins.check_lock(selected)
    need(build.get("lock_sha256") == selected["lock_sha256"], "disk build package lock differs from selection")
    common.checked_output(target)
    for n in (1, 2, 3):
        common.checked_output(WORK / f"{firmware}-boot{n}-console.log")
        common.checked_output(REPORTS / f"{prefix}-boot{n}-console.log")
    if firmware == "uefi":
        for name in ("OVMF_CODE_4M.fd", "OVMF_VARS_4M.fd"):
            common.checked_output(WORK / name)
    return build


def main():
    if sys.argv[1:] not in ([], ["--uefi"]):
        raise SystemExit("kvm_runner.py [--uefi]")
    uefi = "--uefi" in sys.argv
    firmware = "uefi" if uefi else "bios"
    prefix = "focus19-uefi" if uefi else "focus6"
    target = REPORTS / "focus19-uefi-kvm-evidence.json" if uefi else EVIDENCE
    common.check_build_slot()
    guard()
    build = _check_trial_inputs(target, prefix, firmware)
    raw_before = sha256_file(RAW)
    need(raw_before == build["raw_sha256"], "boot disk differs from completed builder output")
    firmware_inputs = firmware_files() if uefi else {}
    with tempfile.TemporaryDirectory(dir=WORK, prefix=firmware + "-") as temp:
        trial = Path(temp) / "trial.qcow2"
        backing = create_trial(trial)
        boots, markers = run_boots(trial, prefix, uefi, firmware)
    raw_after = sha256_file(RAW)
    need(raw_after == raw_before, "a trial changed the as-built disk")
    return report(target, firmware, firmware_inputs, backing, build, raw_before, raw_after, boots, markers)


def run_boots(trial, prefix, uefi, firmware):
    common.check_build_slot()
    boots, markers = [], {}
    for n in (1, 2, 3):
        # The emulator opens only a fresh, private scratch file. Publish the
        # exact bytes atomically after it exits, without following output links.
        serial = trial.parent / f"{firmware}-boot{n}-console.log"
        common.checked_output(serial)
        need(not serial.exists(), "unexpected private boot console")
        argv = boot_argv(n, serial, uefi, trial)
        rc, err, wall, console = run_qemu(argv, serial, BOOT_TIMEOUT)
        data = common.checked_output(serial).read_bytes()
        common.write_output(WORK / serial.name, data)
        common.write_output(REPORTS / f"{prefix}-boot{n}-console.log", data)
        markers[n] = marker(console, f"HX_FOCUS6_BOOT{n}:")
        boots.append({"boot": n, "qemu_rc": rc, "qemu_stderr": err, "wall_s": wall, "argv": argv,
                      "console_sha256": sha256_bytes(data), "console_bytes": len(data),
                      "grub": grub_lines(console), "health": marker(console, "HX_HEALTH:"),
                      "kernel_panic": "Kernel panic" in console, "marker_found": markers[n] is not None})
        if markers[n] is None:
            break
    return boots, markers


def provenance_block(build, firmware, raw_before):
    pay = build.get("payload") or {}
    prov = dict(pay.get("provenance") or {})
    prov.update({"firmware": firmware, "image_raw_sha256": raw_before, "payload_tar_sha256": pay.get("tar_sha256"),
                 "payload_manifest_sha256": pay.get("manifest_sha256"), "room_html_sha256": pay.get("room_html_sha256"),
                 "build_mode": build.get("build_mode"),
                 "state_mib": build.get("state_mib", 2048),
                 "include_test_overlay": build.get("include_test_overlay"),
                 "source_commits": pay.get("source_commits")})
    return prov


def h1a_warnings(b1):
    rows = ((b1 or {}).get("h1a") or {}).get("rows") or {}
    return [{"gate": g, "status": r.get("status"), "detail": r.get("detail")} for g, r in rows.items()
            if isinstance(r, dict) and r.get("status") == "WARN"]


def report(target, firmware, firmware_inputs, backing, build, raw_before, raw_after, boots, markers):
    provenance = provenance_block(build, firmware, raw_before)
    verdict = judge(markers.get(1), markers.get(2), markers.get(3), firmware, provenance)
    evidence = {"schema": "hexgenie.focus6.kvm-evidence.v1", "checked": datetime.now(timezone.utc).isoformat(),
                "firmware": firmware, "firmware_inputs": firmware_inputs, "backing": backing,
                "raw": str(RAW), "raw_sha256_before_boot1": raw_before, "raw_sha256_after_trial": raw_after,
                "build": {k: build[k] for k in
                ("guest", "payload", "lock_sha256", "vendor_lock_sha256", "console_sha256", "wall_s")},
                "provenance": provenance, "warnings": h1a_warnings(markers.get(1)),
                "boots": boots, "markers": {f"boot{n}": m for n, m in markers.items()}, "verdict": verdict,
                "c_free_gb": round(c_free_gb(), 1)}
    evidence["evidence_body_sha256"] = sha256_bytes(canonical(evidence))
    common.write_output(target, (json.dumps(evidence, indent=1, sort_keys=True) + "\n").encode("utf-8"))
    print(json.dumps({"verdict": verdict, "warnings": evidence["warnings"], "provenance": provenance,
                      "evidence": str(target), "sha256": sha256_file(target),
                      "boots": [{k: b[k] for k in ("boot", "qemu_rc", "wall_s", "marker_found", "grub")} for b in boots]}))
    return 0 if verdict["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
