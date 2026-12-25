"""Host-safe tests for the bootable Debian desktop and its evidence. No device or network access."""
from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path
import sys
import types
import zipfile

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import common as c
import disk_builder as disk
import image_audit
import kvm_runner as vm
import payload_packager
import trixie_pins as pins


def test_separate_signed_indexes():
    main, sof = b"main index", b"audio firmware index"
    main_row = f" {c.sha256_bytes(main)} {len(main)} {pins.INDEX}\n"
    firmware_row = f" {c.sha256_bytes(sof)} {len(sof)} {pins.FIRMWARE_INDEX}\n"
    body = "signed\nSHA256:\n" + main_row + firmware_row
    for index, expected in ((pins.INDEX, main), (pins.FIRMWARE_INDEX, sof)):
        assert pins.signed_index(body, index, expected)["sha256"] == c.sha256_bytes(expected)
        with pytest.raises(ValueError):
            pins.signed_index(body, index, expected[:-1] + b"!")
    for bad in (body.replace(firmware_row, ""), body + firmware_row,
                body.replace(f" {len(sof)} ", " 1 "), body.replace(pins.FIRMWARE_INDEX, pins.INDEX)):
        with pytest.raises(ValueError):
            pins.signed_index(bad, pins.FIRMWARE_INDEX, sof)


def test_only_reviewed_firmware_can_enter_the_closure():
    lock = json.loads(c.LOCK.read_bytes())
    pins.check_lock(lock)
    assert lock["inrelease_sha256"] == pins.RELEASE_PIN
    assert set(lock["components"]) == {"main", "non-free-firmware"}
    rows = [r for r in lock["packages"] if r["component"] != "main"]
    assert [r["name"] for r in rows] == ["firmware-sof-signed"]
    assert rows[0]["filename"].startswith("pool/non-free-firmware/")
    for field, value in (("component", "main"), ("name", "other"),
                         ("filename", "pool/main/m/misc/unrelated.deb")):
        doc = copy.deepcopy(lock)
        next(r for r in doc["packages"] if r["name"] == rows[0]["name"])[field] = value
        doc.pop("lock_sha256")
        doc["lock_sha256"] = c.sha256_bytes(c.canonical(doc))
        with pytest.raises(ValueError):
            pins.check_lock(doc)
    for wrong in (b"", b"notice drift"):
        with pytest.raises(ValueError):
            image_audit.firmware_notice(rows[0]["name"], wrong)


def test_ghostscript_never_enters_via_printing():
    lock = json.loads(c.LOCK.read_bytes())
    for package in ("cups", "cups-filters", "ghostscript", "libgs10", "poppler-data"):
        trial = copy.deepcopy(lock)
        trial["packages"][0]["name"] = package
        trial["packages"].sort(key=lambda r: r["name"])
        trial.pop("lock_sha256")
        trial["lock_sha256"] = c.sha256_bytes(c.canonical(trial))
        with pytest.raises(ValueError, match="D13"):
            pins.check_lock(trial)


def test_desktop_prerequisites_and_driver_separation():
    packages = {p["name"] for p in json.loads(c.LOCK.read_bytes())["packages"]}
    assert {"flatpak", "podman", "runc", "uidmap", "nftables", "bluez", "pipewire-pulse", "firmware-sof-signed",
            "libspa-0.2-bluetooth", "network-manager", "cups-daemon", "cups-client",
            "cups-ipp-utils", "cups-core-drivers", "cups-server-common", "upower", "udisks2", "slirp4netns",
            "passt", "xwayland", "xdg-desktop-portal-wlr", "xdg-desktop-portal-gtk", "shim-signed",
            "grub-efi-amd64-signed"} <= packages
    assert not any(p == "dkms" or p.startswith(("nvidia-", "spotify", "widevine")) for p in packages)
    gpu = json.loads((HERE / "gpu-builder.lock.json").read_bytes())
    digest = gpu.pop("lock_sha256")
    assert digest == c.sha256_bytes(c.canonical(gpu))
    assert gpu["kernel"] == c.KERNEL and gpu["version"] == "620.70.10"
    assert gpu["source"]["filename"] == "nvidia-kernel-open-dkms_620.70.10-1_amd64.deb"
    assert gpu["source"]["sha256"] == "03eb780b920db6b731b87346a76f761c777fa379479145b35861e544f965083f"
    assert "02182E60104FCDC26EAE1B8597A5D4CB8793F200" in json.dumps(gpu["signers"])
    assert "6.12.121+deb13-amd64" in json.dumps(gpu["tools"])


def test_vendor_payload_omits_test_extensions_and_retains_notices(tmp_path):
    name = "wheel.whl"
    items = ("greenlet/tests/_test_extension.so", "sqlalchemy/testing/suite/test_load.py",
             "croniter/tests/base.py", "sqlalchemy/__init__.py", "sqlalchemy.dist-info/licenses/LICENSE")
    with zipfile.ZipFile(tmp_path / name, "w") as z:
        for item in items:
            z.writestr(item, item.encode())
    lock = {"wheels": [{"filename": name, "sha256": c.sha256_file(tmp_path / name)}]}
    assert sorted(x.decode() for _, x in payload_packager.wheel_members(lock, tmp_path)) == sorted(items[-2:])


def test_bios_and_uefi_use_independent_writable_trials_of_the_same_raw(tmp_path):
    assert disk.ROOT_MIB == 6144 and disk.ESP_MIB == 256
    assert disk.DISK_MIB > 2 * disk.ROOT_MIB + disk.ESP_MIB + disk.STATE_MIB + 256
    for mode in (True, False):
        overlay = tmp_path / f"{mode}.qcow2"
        for i in (1, 2, 3):
            args = vm.boot_argv(i, tmp_path / "serial", mode, overlay)
            assert args[args.index("-nic") + 1] == "none"
            assert "-kernel" not in args and "-initrd" not in args
            assert sum("if=pflash" in a for a in args) == (2 if mode else 0)
            assert any(f"file={overlay},format=qcow2," in a for a in args)
            assert any("id=art,readonly=on" in a for a in args) == (i == 1)
            assert str(vm.RAW) not in " ".join(args)
            if mode:
                assert any("readonly=on" in a and "OVMF_CODE_" in a for a in args)


def _probe():
    kinds = ("pod", "flat", "browse")
    host = {"pass": True, "errors": [], "apps": {}, "switch": [],
            "reachable_before": True, "reachable_after": True, "same_uid_denied": True, "x11_control": True}
    for k in kinds:
        host["apps"][k] = {"label": f"hexgenie-host-{k}//&hexgenie-launch-{k} (enforce)",
                            "pass": True, "private": True, "no_new_privileges": True, "display": False,
                            "flatpak": k == "flat", "podman": k == "pod", "uds": 2, "x11": 2, "policy": 13,
                            "same_display_socket": True, "display_alias": 2,
                            "zero_caps": True, "interfaces": ["lo"], "unix": 0, "ipv4": 97, "ipv6": 97}
    for enabled in (True, False, True):
        counts = {"no-grant-hx" + k: int(not enabled) for k in kinds}
        if enabled:
            counts.update({"offline-hx" + k: 1 for k in kinds})
        host["switch"].append({"enabled": enabled, "counters": counts})
    return {"hosting": host}


@pytest.mark.parametrize("field,bad", [("label", "unconfined"), ("label", "hexgenie-host-pod (enforce)"),
                                      ("uds", 0), ("uds", True), ("x11", 0), ("display_alias", 0),
                                      ("same_display_socket", False), ("policy", 0), ("unix", 13), ("display", True),
                                      ("zero_caps", False), ("interfaces", ["lo", "eth0"]),
                                      ("ipv4", 0), ("ipv6", 0), ("no_new_privileges", False), ("podman", False)])
def test_broken_isolation_never_passes_with_true_flags(field, bad):
    proof = _probe()
    assert vm.valid_hosting(proof)
    proof["hosting"]["apps"]["pod"][field] = bad
    assert not vm.valid_hosting(proof)


def test_policy_changes_require_actual_packets_and_live_controls():
    for i, name in enumerate(("offline-hxpod", "no-grant-hxflat", "offline-hxbrowse")):
        host = _probe()
        host["hosting"]["switch"][i]["counters"][name] = 0
        assert not vm.valid_hosting(host)
    for key in ("reachable_before", "reachable_after", "x11_control", "same_uid_denied"):
        host = _probe()
        host["hosting"][key] = False
        assert not vm.valid_hosting(host)


def test_dbos_requires_distinct_processes_and_verified_partial_progress():
    checks = ("same_workflow", "three_inputs", "one_per_item", "no_duplicate_exports", "preserved_commits", "output_content")
    rec = {"pass": True, "before": 102, "after": 202,
           "completed_before_crash": 1, "completed_after_restart": 3, "checks": dict.fromkeys(checks, True)}
    assert vm.valid_recovery({"dbos_recovery": rec})
    for key, value in (("after", 102), ("before", 1), ("completed_before_crash", 0),
                       ("completed_before_crash", 3), ("completed_after_restart", 4)):
        assert not vm.valid_recovery({"dbos_recovery": {**rec, key: value}})
    for key in checks:
        assert not vm.valid_recovery({"dbos_recovery": {**rec, "checks": {**rec["checks"], key: False}}})


def test_immutable_launcher_only_accepts_sealed_inputs(monkeypatch):
    if sys.platform == "win32":
        monkeypatch.setitem(sys.modules, "pwd", types.ModuleType("pwd"))
    path = c.OVERLAY / "usr/libexec/hexgenie/host-launch.py"
    spec = importlib.util.spec_from_file_location("hostlaunch", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for kind, value in (("flat", "--socket=x11"), ("flat", "org.example.App --share=network"), ("flat", "../evil"),
                        ("browse", "/bin/sh"), ("pod", "docker.io/example/pkg"), ("other", "offline-rootfs-v1")):
        with pytest.raises(SystemExit):
            mod.command(kind, value)
    flat = mod.command("flat", "org.example.Viewer")
    assert {"--system", "--sandbox", "--unshare=network", "--nosocket=x11", "--nosocket=fallback-x11"} <= set(flat)
    pod = mod.command("pod", "offline-rootfs-v1")
    assert {"--runtime=/usr/bin/runc", "--rootfs", "--read-only", "--network=none", "--cap-drop=ALL", "--security-opt=no-new-privileges"} <= set(pod)
    assert "--unshare-all" in mod.command("browse", "offline-rootfs-v1")
    assert not list(c.OVERLAY.rglob("*.permit"))
    assert not (c.OVERLAY / "usr/libexec/hexgenie/test").exists()


def test_policy_install_has_a_cold_start_budget_and_short_request_bound(monkeypatch):
    """Exercise the actual startup and per-request calls without applying host rules."""
    if sys.platform == "win32":
        monkeypatch.setitem(sys.modules, "pwd", types.ModuleType("pwd"))
    spec = importlib.util.spec_from_file_location("hostpolicy", c.OVERLAY / "usr/libexec/hexgenie/host-policy.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    calls = []
    accounts = dict(zip(("hxflat", "hxpod", "hxbrowse", "hexgenie"), (301, 302, 303, 304)))
    mod.pwd = types.SimpleNamespace(getpwnam=lambda u: types.SimpleNamespace(pw_uid=accounts[u]))
    mod.subprocess = types.SimpleNamespace(run=lambda argv, **kw: calls.append((argv, kw)))
    # End before socket creation, without modifying process-wide socket settings.
    def socket_boundary(*args):
        raise RuntimeError("reached listener")
    mod.socket = types.SimpleNamespace(socket=socket_boundary, AF_UNIX=1, SOCK_STREAM=1, SOL_SOCKET=1,
                                       SO_PEERCRED=17, MSG_WAITALL=256)
    with pytest.raises(RuntimeError, match="reached listener"):
        mod.main()
    sent = []
    for cmd in (b"0", b"1", b"bad"):
        mod.handle(types.SimpleNamespace(settimeout=lambda n: None, recv=lambda *args: cmd, sendall=sent.append,
                                         getsockopt=lambda *args: mod.struct.pack("3i", 200, 304, 601)))
    assert sent == [b"OK0", b"OK1"]
    assert [kw["timeout"] for _, kw in calls] == [30, 2, 2]
    for (argv, kw), offline in zip(calls, (True, False, True)):
        assert argv == ["/usr/sbin/nft", "-f", "-"] and kw["check"] is True
        assert kw["input"].count("offline-hx") == 3 * int(offline)
        assert kw["input"].count("no-grant-hx") == 3


def test_comp08_esp_before_state_configurable_size_and_noexec_preserved(tmp_path: Path):
    builder = (HERE / "guest" / "builder.sh").read_text(encoding="utf-8")
    # p6 HEXGENIE_ESP must appear before p5 HEXGENIE_STATE in the sgdisk invocation.
    esp_idx = builder.index("-n6:0:+256M -t6:ef00 -c6:HEXGENIE_ESP")
    state_idx = builder.index("-n5:0:+${STATE_MIB}M -t5:8300 -c5:HEXGENIE_STATE")
    assert esp_idx < state_idx

    # State partition stays mounted nodev,nosuid,noexec (A7).
    fstab = (c.OVERLAY / "etc" / "fstab").read_text(encoding="utf-8")
    state_line = next(ln for ln in fstab.splitlines() if "HEXGENIE_STATE" in ln)
    for flag in ("nodev", "nosuid", "noexec"):
        assert flag in state_line

    # Configurable state_mib calculations and bounds.
    assert disk.validate_state_mib(2048) == 2048
    assert disk.compute_disk_mib(8192) == disk.DISK_MIB + (8192 - 2048)
    for bad in (1024, 100000, True, "4096"):
        with pytest.raises(ValueError):
            disk.validate_state_mib(bad)

    # Virtual disk grow validator: accepts virtual file with p6 ESP physically before p5 STATE last.
    vimg = tmp_path / "disk.raw"
    vimg.write_bytes(b"")
    good_pt = [
        {"number": 6, "label": "HEXGENIE_ESP", "start": 25000000, "end": 25524287},
        {"number": 5, "label": "HEXGENIE_STATE", "start": 25524288, "end": 29718527},
    ]
    res = disk.validate_virtual_state_grow_target(vimg, good_pt, allowed_root=tmp_path)
    assert res["ok"] is True and res["partition"] == 5 and res["label"] == "HEXGENIE_STATE"

    # Physical/block device paths refused (A2).
    for dev in ("/dev/nvme0n1", r"\\.\PhysicalDrive0"):
        with pytest.raises(PermissionError, match="A2"):
            disk.validate_virtual_state_grow_target(dev, good_pt)

    # Old layout (ESP after STATE) refused.
    bad_order = [
        {"number": 5, "label": "HEXGENIE_STATE", "start": 25000000, "end": 29194239},
        {"number": 6, "label": "HEXGENIE_ESP", "start": 29194240, "end": 29718527},
    ]
    with pytest.raises(ValueError, match="after HEXGENIE_ESP"):
        disk.validate_virtual_state_grow_target(vimg, bad_order, allowed_root=tmp_path)

    # Wrong label refused.
    wrong_label = [
        {"number": 6, "label": "HEXGENIE_ESP", "start": 25000000, "end": 25524287},
        {"number": 5, "label": "OTHER_DATA", "start": 25524288, "end": 29718527},
    ]
    with pytest.raises(ValueError, match="HEXGENIE_STATE"):
        disk.validate_virtual_state_grow_target(vimg, wrong_label, allowed_root=tmp_path)
