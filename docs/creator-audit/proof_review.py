"""Recompute the shipped BIOS and UEFI verdicts from each slot's saved serial consoles."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

IMAGE = Path(__file__).resolve().parents[2] / "os-image/debian13_desktop"
sys.path.insert(0, str(IMAGE))
import kvm_runner as kvm
import trixie_pins


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check(folder, commit, capture=None, build_only=False, firmware="both"):
    need(re.fullmatch("[0-9a-f]{40}", commit), "A full source commit is required.")
    file = folder / "focus6-build-result.json"
    raw = file.read_bytes()
    build = json.loads(raw)
    original = build["raw_sha256"]
    need(build["pass"] is True and build["guest"]["pass"] is True and build["qemu_rc"] == 0, "builder")
    need(re.fullmatch("[0-9a-f]{64}", original), "RAW SHA-256")
    need(build["build_mode"] == "proof" and build["include_test_overlay"] is True, "proof image only")
    payload = build["payload"]
    prov = payload["provenance"]
    need(prov["source_commit"] == commit == payload["source_commits"]["unified-v3"], "wrong commit")
    need(prov["tree_dirty"] is False, "source tree was dirty")
    need(build["lock_sha256"] in (trixie_pins.LOCAL_LOCK_SHA,
        json.loads((IMAGE/"trixie-desktop.lock.json").read_text())["lock_sha256"]), "unexpected lock")
    report = dict(source=commit, build_file_sha256=sha(raw), build_variant=prov["variant"],
        inputs=payload["source_commits"], package_lock=build["lock_sha256"],
        mode=build["build_mode"], disk_sha256=original, disk_mib=build["raw_apparent_mib"],
        payload_sha256=payload["tar_sha256"], home_room_sha256=payload["room_html_sha256"],
        guest={k: build["guest"][k] for k in ("dpkg_ii","dpkg_not_ii","root_size_kib","root_used_kib")},
        state_mib=build["state_mib"], firmware={})
    if capture:
        need((capture/"build-result.json").read_bytes()==raw,"Build report copies differ")
        console=(capture/"build-console.log").read_bytes()
        need(sha(console)==build["console_sha256"] and
             kvm.marker(console.decode(errors="replace"),"HX_BUILD:")==build["guest"], "Builder console")
        sbom=json.loads((capture/"sbom.json").read_bytes())
        body=sbom.pop("sbom_sha256")
        need(sha(kvm.canonical(sbom))==body,"SBOM digest")
        packages=sbom["debian"]
        rows={p["name"]:p["version"] for p in packages["packages"]}
        need(len(rows)==packages["count"] and packages["lock_sha256"]==build["lock_sha256"],"Package manifest")
        audit=json.loads((capture/"audit.log").read_bytes())
        need(audit["sbom_sha256"]==body,"Audit and SBOM mismatch")
        report["installer"]={"console_sha256":sha(console),"steps":build["steps"],"dpkg":build["guest"]["dpkg_ii"],
            "private_key_hits":build["guest"]["private_key_hits"],"manifest_debs":len(rows),
            "sbom_sha256":body,"sbom_files":sbom["payload"]["files"],"proof_files":payload["files"],
            "proof_fixtures":payload["sources"]["test-overlay"],"audit_pass":audit["pass"],
            "audit_hit_count":len(audit["agpl_hits"]),"release_hold":sbom.get("release_hold"),
            "packages":{n:rows[n] for n in sorted(rows) if n in {"ffmpeg","flatpak","podman","sway","rauc",
                "wireplumber","pipewire","pipewire-pulse","xwayland","network-manager","bluez","cups-daemon"}
                or n.startswith(("firmware-","xdg-desktop-portal","nvidia-","v4l2loopback"))}}
    if build_only:
        return report
    need(firmware in ("bios", "uefi", "both"), "unknown firmware")
    for mode, prefix in [("bios", "focus6"), ("uefi", "focus19-uefi")]:
        if firmware not in (mode, "both"):
            continue
        raw = (folder/f"{prefix}-kvm-evidence.json").read_bytes()
        evidence = json.loads(raw)
        digest = evidence.pop("evidence_body_sha256")
        need(sha(kvm.canonical(evidence)) == digest, f"{mode} body digest")
        need(evidence["raw_sha256_before_boot1"] == original == evidence["raw_sha256_after_trial"],
             f"{mode} backing hash")
        need(evidence["raw"] == build["raw"] == evidence["backing"]["full-backing-filename"]
             and evidence["backing"]["format"] == "qcow2", f"{mode} backing")
        need(evidence["build"]["lock_sha256"] == build["lock_sha256"]
             and evidence["build"]["payload"] == payload, f"{mode} payload")
        need(evidence["provenance"] == kvm.provenance_block(build, mode, original), f"{mode} provenance")
        need(evidence["firmware"] == mode and 1 <= len(evidence["boots"]) <= 3, f"{mode} boot count")
        marks, boots, deviations = [None]*3, [], []
        for n, boot in enumerate(evidence["boots"], start=1):
            log = (folder/f"{prefix}-boot{n}-console.log").read_bytes()
            need(sha(log) == boot["console_sha256"] and len(log) == boot["console_bytes"], f"{mode} console {n}")
            content = log.decode(errors="replace")
            row = kvm.marker(content, f"HX_FOCUS6_BOOT{n}:")
            health = kvm.marker(content, "HX_HEALTH:")
            need(row == evidence["markers"][f"boot{n}"] and boot["marker_found"] is (row is not None),
                 f"{mode} boot {n} marker")
            need(health == boot["health"] and boot["grub"] == kvm.grub_lines(content)
                 and ("Kernel panic" in content) is boot["kernel_panic"], f"{mode} boot {n} records")
            args = boot["argv"]
            need(boot["boot"] == n and args[args.index("-nic")+1] == "none" and "-kernel" not in args
                 and "-initrd" not in args, f"{mode} boot {n} must be from the networkless disk")
            if not (row and row.get("slot") == "ABA"[n-1] and health and health.get("pass") is (n != 2)
                    and boot["qemu_rc"] == 0 and not boot["kernel_panic"]):
                deviations.append(n)
            marks[n-1] = row
            boots.append(dict(slot=(row or {}).get("slot"), health=(health or {}).get("pass"), seconds=boot["wall_s"],
                              grub=boot["grub"], sha256=sha(log), rc=boot["qemu_rc"], marker=row is not None))
        result = kvm.judge(*marks, mode, evidence["provenance"])
        need(result == evidence["verdict"], f"{mode} judgment differs from original")
        good = result["pass"] is True and not deviations and len(boots) == 3
        report["firmware"][mode] = dict(utc=evidence["checked"], file_sha256=sha(raw), boots=boots,
            checks_excluding_pass=len(result)-1, kiosk_gates=len(kvm.H1A_GATES), accepted=good,
            unexpected_boot_indices=deviations, failed_checks=[n for n,v in result.items() if v is not True and n!="pass"],
            wrong_key_rc=(marks[0] or {}).get("install_wrong_key",{}).get("rc"),
            bad_slot_install_rc=(marks[0] or {}).get("install_faulty_b",{}).get("rc"),
            canary_intact=(marks[2] or {}).get("canary_intact"), warnings=evidence["warnings"], verdict=result)
    report["selected_firmware_accepted"] = all(r["accepted"] for r in report["firmware"].values())
    report["both_firmware_accepted"] = report["selected_firmware_accepted"] and len(report["firmware"])==2
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("commit")
    parser.add_argument("--capture",type=Path,help="Builder's saved console, report, audit and SBOM directory")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--build-only",action="store_true",help="Explicitly omit all firmware claims")
    scope.add_argument("--firmware",choices=["bios","uefi","both"],default="both",
                       help="Require results only from the selected firmware (default both)")
    arg = parser.parse_args()
    doc=check(arg.folder,arg.commit,arg.capture,arg.build_only,arg.firmware)
    print(json.dumps(doc,indent=2))
    # Genuine failure evidence is useful. Preserve the observations and return failure.
    if not arg.build_only and not doc["selected_firmware_accepted"]:
        raise SystemExit(1)
