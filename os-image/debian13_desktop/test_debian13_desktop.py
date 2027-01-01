"""Offline unit tests for Focus 6 (Debian 13 desktop image). Stdlib + pytest; Windows and WSL.

Live KVM results are checked only if the evidence file exists (test_evidence_*); nothing here boots a VM.
"""
from __future__ import annotations

import configparser
import copy
import json
import re
import sys
from pathlib import Path

try:
    import pytest
except ImportError:  # WSL python3 without pytest: tiny stdlib stand-in, run as a script
    import contextlib
    import types

    def _raises(exc):
        @contextlib.contextmanager
        def cm():
            try:
                yield
            except exc:
                return
            raise AssertionError(f"{exc.__name__} not raised")
        return cm()

    def _parametrize(name, values):
        def deco(f):
            f._params = (name, values)
            return f
        return deco

    def _skipif(cond, reason=""):
        def deco(f):
            f._skip = reason if cond else None
            return f
        return deco
    pytest = types.SimpleNamespace(raises=_raises, mark=types.SimpleNamespace(parametrize=_parametrize, skipif=_skipif))

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import image_audit  # noqa: E402
import kvm_runner  # noqa: E402
import payload_packager  # noqa: E402
import trixie_pins  # noqa: E402
import vendor_wheels  # noqa: E402
import common  # noqa: E402
from common import EVIDENCE, canonical, sha256_bytes  # noqa: E402

OV = HERE / "rootfs_overlay"


def _room_stand_in():
    """entries() needs the Home Room build (git-ignored, pinned). On a checkout without it, use a tiny pinned
    stand-in so these offline tests stay hermetic; test_real_room_build_matches_its_pin covers the real one."""
    try:
        payload_packager.room_html()
        return
    except ValueError:
        pass
    import tempfile
    d = Path(tempfile.mkdtemp(prefix="hx-room-standin-"))
    common.ROOM_HTML, common.ROOM_PIN = _room_fixture(d, b"<!doctype html><title>Home Room stand-in</title>")


def _room_fixture(d, blob, source=b"export const room = 1\n"):
    """A pinned room build in `d`, laid out like the genesis directory: sources beside spatial/<pin>."""
    (d / "spatial").mkdir(parents=True, exist_ok=True)
    (d / "main.mjs").write_bytes(source)
    (d / "room.html").write_bytes(blob)
    (d / "spatial/pin.json").write_text(json.dumps({"file": "room.html", "bytes": len(blob), "sha256": sha256_bytes(blob),
                                                    "inputs": {"main.mjs": sha256_bytes(source)}}), "utf-8")
    return d / "room.html", d / "spatial/pin.json"


_room_stand_in()
LOCK = json.loads((HERE / "trixie-desktop.lock.json").read_text("utf-8"))
VLOCK = json.loads((HERE / "vendor-wheels.lock.json").read_text("utf-8"))


def unit(name):
    cp = configparser.ConfigParser(strict=False, interpolation=None)
    cp.optionxform = str
    cp.read_string((OV / "etc/systemd/system" / name).read_text("utf-8"))
    return cp


# ---- lock integrity -------------------------------------------------------------------------------------

def test_lock_self_hash_and_shape():
    trixie_pins.check_lock(LOCK)
    assert LOCK["suite"] == "trixie" and LOCK["release"]["Codename"] == "trixie"
    assert len(LOCK["gpg_signers"]) >= 2
    assert LOCK["count"] == len(LOCK["packages"]) > 400
    assert all(p["arch"] in ("amd64", "all") for p in LOCK["packages"])


def test_lock_tamper_detected():
    bad = copy.deepcopy(LOCK)
    bad["packages"][0]["sha256"] = "0" * 64
    with pytest.raises(ValueError):
        trixie_pins.check_lock(bad)


def test_lock_covers_every_requested_root_and_dedups_base():
    names = {p["name"] for p in LOCK["packages"]}
    base = trixie_pins.base_versions()
    for group, roots in trixie_pins.ROOTS.items():
        for r in roots:
            assert r in names or r in base, (group, r)
    assert "initramfs-tools" in LOCK["already_in_base"]
    assert all(p["base_upgrade"] == (p["name"] in base) for p in LOCK["packages"])


def test_resolver_picks_first_alternative_and_respects_base():
    rows = {"pa": {"Package": "pa", "Version": "1", "Depends": "pb | pc, base1 (>= 2)"},
            "pb": {"Package": "pb", "Version": "1"}, "pc": {"Package": "pc", "Version": "1"},
            "base1": {"Package": "base1", "Version": "3"}}
    sel, up = trixie_pins.resolve(rows, {"base1": "2"}, ["pa"])
    assert sel == ["pa", "pb"] and up == []
    sel, up = trixie_pins.resolve(rows, {"base1": "1"}, ["pa"])  # base too old -> re-pinned
    assert sel == ["base1", "pa", "pb"] and up == ["base1"]


def test_resolver_fails_closed_on_missing_dependency():
    rows = {"pa": {"Package": "pa", "Version": "1", "Depends": "ghost"}}
    with pytest.raises(ValueError):
        trixie_pins.resolve(rows, {}, ["pa"])


def test_redirect_guard_refuses_off_host():
    h = trixie_pins.SameHost()
    with pytest.raises(ValueError):
        h.redirect_request(None, None, 302, "", {}, "https://evil.example/debian/pool/x.deb")
    with pytest.raises(ValueError):
        h.redirect_request(None, None, 302, "", {}, "http://deb.debian.org/debian/pool/x.deb")


def test_vendor_wheels_pinned_by_repo_locks():
    vendor_wheels.check(VLOCK)
    assert {w["name"] for w in VLOCK["wheels"]} >= {"duckdb", "librosa", "cedarpy", "manifold3d", "mcp", "sqlite-vec"}
    assert all(vendor_wheels.compatible(w["filename"]) for w in VLOCK["wheels"])
    assert not vendor_wheels.compatible("x-1.0-cp314-cp314-manylinux_2_28_x86_64.whl")
    assert not vendor_wheels.compatible("x-1.0-cp313-cp313-win_amd64.whl")


# ---- payload, audit, secrets ----------------------------------------------------------------------------

def test_payload_is_deterministic(tmp_path):
    rows = {"usr/libexec/hexgenie/x.sh": (b"#!/bin/sh\n", "overlay"), "usr/lib/hexgenie/a.py": (b"pass\n", "scaffold")}
    a = payload_packager.write_tar(rows, tmp_path / "a.tar")
    b = payload_packager.write_tar(rows, tmp_path / "b.tar")
    assert a["tar_sha256"] == b["tar_sha256"] and a["files"] == 2
    assert payload_packager.mode_for("usr/libexec/hexgenie/x.sh") == 0o755


def test_agpl_gate_positive_and_negative():
    agpl, secrets, _ = image_audit.audit_files({"usr/lib/hexgenie/ok.py": b"# MIT licensed helper\n"})
    assert agpl == [] and secrets == []
    for blob in (b"License: AGPL-3.0-or-later", b"GNU AFFERO GENERAL PUBLIC LICENSE", b"from mellow import x"):
        agpl, _, _ = image_audit.audit_files({"usr/lib/hexgenie/bad.py": blob})
        assert agpl, blob


def test_secret_scanner():
    fake_key = b"-----BEGIN " + b"EC PRIVATE KEY-----\nMHcC\n"
    fake_tok = b"token = 'ghp_" + b"A" * 36 + b"'"
    _, secrets, _ = image_audit.audit_files({"a.pem": fake_key, "b.py": fake_tok, "c.py": b"x = 1\n"})
    assert sorted(s["kind"] for s in secrets) == ["github_token", "private_key"]


def test_overlay_has_no_agpl_or_secret():
    files = {p.relative_to(OV).as_posix(): p.read_bytes() for p in OV.rglob("*") if p.is_file()}
    agpl, secrets, _ = image_audit.audit_files(files)
    assert agpl == [] and secrets == []


def test_no_shipped_code_names_a_windows_user():
    named = re.compile(rb"[A-Za-z]:[\\/]+Users[\\/]+(?!Public|<|\{|\$|%|\.\.\.)[A-Za-z]")
    assert [p for p, (b, _s) in payload_packager.entries(vlock=None).items()
            if p.endswith((".py", ".json", ".yaml", ".toml", ".sh", ".ps1")) and named.search(b)] == []


def test_genesis_html_has_no_coordinator_meta():
    rows = payload_packager.entries(vlock=None)
    assert image_audit.html_meta({p: b for p, (b, _s) in rows.items()}) == 0


# ---- systemd / AppArmor / Sway / UDS contracts ----------------------------------------------------------

def test_coordinator_unit_contract():
    s = unit("hexgenie-coordinator.service")["Service"]
    assert s["User"] == s["Group"] == "hexgenie"
    assert s["RestrictAddressFamilies"] == "AF_UNIX" and s["PrivateNetwork"] == "true"
    assert s["NoNewPrivileges"] == "true" and s["ProtectSystem"] == "strict"
    assert s["ReadWritePaths"] == "/var/lib/hexgenie /run/hexgenie"
    assert s["AppArmorProfile"] == "hexgenie-coordinator"
    cmd = s["ExecStart"]
    assert cmd.startswith("/usr/bin/python3 -IB -m scaffold.coordinator.server --uds /run/hexgenie/coordinator.sock")
    for flag in ("--state-dir /var/lib/hexgenie/coordinator", "--ready-file /run/hexgenie/coordinator.json",
                 "--html /usr/lib/hexgenie/interface/genesis/HexGenieOS.html"):
        assert flag in cmd
    assert "--port" not in cmd and "--host" not in cmd and "--no-dbos" not in cmd


def test_sway_unit_and_launcher():
    s = unit("hexgenie-sway.service")["Service"]
    env = (OV / "etc/systemd/system/hexgenie-sway.service").read_text("utf-8")
    assert s["User"] == "hexgenie" and s["AppArmorProfile"] == "hexgenie-sway"
    launch = (OV / "usr/libexec/hexgenie/sway-launch.sh").read_text("utf-8")
    assert "WLR_BACKENDS=headless" in launch and "WLR_RENDERER=pixman" in launch
    assert "exec /usr/bin/sway -c /etc/hexgenie/sway/config" in launch
    for e in ("XDG_RUNTIME_DIR=/run/hexgenie/xdg", "SWAYSOCK=/run/hexgenie/sway-ipc.sock", "WLR_RENDERER=pixman",
              "WLR_LIBINPUT_NO_DEVICES=1"):
        assert f"Environment={e}" in env


def test_sway_config_binds_hardware_stop():
    cfg = (OV / "etc/hexgenie/sway/config").read_text("utf-8")
    for key in ("$mod+Escape", "XF86Stop"):
        assert re.search(rf"(?m)^bindsym --locked --inhibited {re.escape(key)} exec /usr/libexec/hexgenie/hardware-stop.sh$", cfg)
    assert "set $mod Mod4" in cfg and "exec /usr/bin/pipewire" in cfg and "hexgenie-kiosk.py" in cfg


def test_hardware_stop_is_uds_only():
    sh = (OV / "usr/libexec/hexgenie/hardware-stop.sh").read_text("utf-8")
    assert "AF_UNIX" in sh and "/run/hexgenie/coordinator.sock" in sh and "/run/hexgenie/coordinator.json" in sh
    assert "/var/lib/hexgenie/STOP" in sh.replace('"$STATE/STOP"', "/var/lib/hexgenie/STOP")
    assert "AF_INET" not in sh and "127.0.0.1" not in sh and "curl" not in sh


@pytest.mark.parametrize("name", ["hexgenie-coordinator", "hexgenie-sway"])
def test_apparmor_profiles_deny_inet(name):
    text = (OV / "etc/apparmor.d" / name).read_text("utf-8")
    assert re.search(rf"(?m)^profile {name} (flags=\(attach_disconnected\) )?\{{", text)
    assert "deny network inet," in text and "deny network inet6," in text
    assert "complain" not in text and "network inet," not in text.replace("deny network inet,", "")
    for forbidden in ("/tmp/** rw", "/var/tmp/** rw", "/dev/shm/** rw", "owner /proc/*/** rw", "owner @{PROC}/@{pid}/** rw"):
        assert forbidden not in text, (name, forbidden)


def test_sway_hardening_and_bwrap_subprofile():
    s = unit("hexgenie-sway.service")["Service"]
    for key, want in (
        ("PrivateNetwork", "true"),
        ("ProtectSystem", "strict"),
        ("ProtectHome", "true"),
        ("PrivateTmp", "true"),
        ("CapabilityBoundingSet", ""),
        ("ReadWritePaths", "/var/lib/hexgenie /run/hexgenie"),
    ):
        assert s[key] == want, (key, s.get(key))
    text = (OV / "etc/apparmor.d/hexgenie-sway").read_text("utf-8")
    main_body, sep, sub_body = text.partition("profile bwrap flags=(attach_disconnected) {")
    assert sep, "expected isolated bwrap subprofile"
    for priv in ("userns,", "capability sys_admin,", "capability setuid,", "capability setgid,", "mount,", "pivot_root,"):
        assert priv not in main_body, f"main sway profile must not grant {priv}"
        assert priv in sub_body, f"bwrap subprofile missing {priv}"
    assert "/usr/bin/bwrap Cx -> bwrap," in main_body
    assert "deny network inet," in sub_body and "deny network inet6," in sub_body


def test_apparmor_load_unit():
    s = unit("hexgenie-apparmor-load.service")
    assert "apparmor_parser --replace" in s["Service"]["ExecStart"]
    for p in ("hexgenie-coordinator", "hexgenie-sway"):
        assert f"/etc/apparmor.d/{p}" in s["Service"]["ExecStart"]


def test_tmpfiles_and_sysusers():
    tmp = (OV / "etc/tmpfiles.d/hexgenie.conf").read_text("utf-8")
    for d in ("/run/hexgenie ", "/var/lib/hexgenie ", "/var/lib/hexgenie/coordinator ", "/run/hexgenie/xdg "):
        assert re.search(rf"(?m)^d {re.escape(d)}\s*0\d{{3}} hexgenie hexgenie", tmp), d
    su = (OV / "etc/sysusers.d/hexgenie.conf").read_text("utf-8")
    assert re.search(r'(?m)^u hexgenie .* /var/lib/hexgenie /usr/sbin/nologin$', su)


def test_healthcheck_contract():
    src = (OV / "usr/libexec/hexgenie/healthcheck.py").read_text("utf-8")
    for needle in ('"rauc", "status", "mark-good"', "/etc/hexgenie/inject-healthcheck-fail", "/proc/net/tcp",
                   "hexgenie-coordinator", "/dev/ttyS0", '"systemctl", "--no-block", "reboot"', "HX_HEALTH:"):
        assert needle in src, needle
    assert src.index('"mark_good"] = "refused"') > src.index("if ok:")  # never marks good on the fail path


def test_kiosk_no_agpl_and_self_check():
    src = (OV / "usr/libexec/hexgenie/hexgenie-kiosk.py").read_text("utf-8")
    assert 'gi.require_version("WebKit2", "4.1")' in src and "--self-check" in src
    assert "file://" in src and "decision.ignore()" in src


# ---- RAUC + GRUB A/B state machine -----------------------------------------------------------------------

def test_rauc_system_conf():
    cp = configparser.ConfigParser()
    cp.read_string((OV / "etc/rauc/system.conf").read_text("utf-8"))
    assert cp["system"]["bootloader"] == "grub" and cp["system"]["grubenv"] == "/boot/grub/grubenv"
    assert cp["system"]["compatible"] == "hexgenie-debian13-x86_64"
    assert cp["keyring"]["path"] == "/etc/rauc/keyring.pem"
    assert cp["slot.rootfs.0"]["device"] == "/dev/disk/by-partlabel/HEXGENIE_ROOT_A" and cp["slot.rootfs.0"]["bootname"] == "A"
    assert cp["slot.rootfs.1"]["device"] == "/dev/disk/by-partlabel/HEXGENIE_ROOT_B" and cp["slot.rootfs.1"]["bootname"] == "B"


def grub_select(env: dict) -> tuple[str, dict]:
    """Python model of rootfs_overlay/boot/grub/grub.cfg (kept in step by test_grub_cfg_matches_model)."""
    env = dict(env)
    chosen = None
    for slot in env["ORDER"].split():
        if chosen is None and env[f"{slot}_OK"] == "1" and env[f"{slot}_TRY"] == "0":
            chosen = slot
            env[f"{slot}_TRY"] = "1"
    if chosen is None:
        env["A_TRY"] = env["B_TRY"] = "0"
        chosen = "A"
    return chosen, env


def rauc_mark_good(env, slot):
    return dict(env, **{f"{slot}_OK": "1", f"{slot}_TRY": "0"})


def rauc_install_primary(env, slot):
    other = "A" if slot == "B" else "B"
    return dict(env, ORDER=f"{slot} {other}", **{f"{slot}_OK": "1", f"{slot}_TRY": "0"})


def test_grub_cfg_matches_model():
    cfg = (OV / "boot/grub/grub.cfg").read_text("utf-8")
    assert "load_env ORDER A_OK B_OK A_TRY B_TRY" in cfg and "save_env ORDER A_OK B_OK A_TRY B_TRY" in cfg
    assert 'if [ "$A_OK" = "1" -a "$A_TRY" = "0" ]; then' in cfg and "set A_TRY=1" in cfg
    assert "set timeout=1" in cfg and "terminal_output serial console" in cfg
    for s, part in (("A", "gpt3"), ("B", "gpt4")):
        assert f"linux ({'hd0,' + part})/boot/vmlinuz-6.12.121+deb13-amd64 root=PARTLABEL=HEXGENIE_ROOT_{s} rauc.slot={s}" in cfg
    assert "ro rootwait console=ttyS0,115200n8 apparmor=1 security=apparmor" in cfg


def test_ab_state_machine_install_fault_and_fallback():
    env = {"ORDER": "A B", "A_OK": "1", "B_OK": "0", "A_TRY": "0", "B_TRY": "0"}
    slot, env = grub_select(env)                       # boot 1
    assert slot == "A" and env["A_TRY"] == "1"
    env = rauc_mark_good(env, "A")                     # healthcheck pass
    env = rauc_install_primary(env, "B")               # signed faulty bundle
    assert env["ORDER"] == "B A" and env["B_OK"] == "1" and env["B_TRY"] == "0"
    slot, env = grub_select(env)                       # boot 2: tries B, never marked good
    assert slot == "B" and env["B_TRY"] == "1"
    slot, env = grub_select(env)                       # boot 3: B skipped, automatic fallback
    assert slot == "A" and env["B_TRY"] == "1"
    env = rauc_mark_good(env, "A")
    slot, _ = grub_select(env)
    assert slot == "A"


def test_ab_state_machine_no_good_slot_resets():
    slot, env = grub_select({"ORDER": "A B", "A_OK": "0", "B_OK": "0", "A_TRY": "1", "B_TRY": "1"})
    assert slot == "A" and env["A_TRY"] == env["B_TRY"] == "0"


# ---- evidence verification -------------------------------------------------------------------------------

def _good_markers():
    sway = {"bound_mod4_escape": True, "bound_xf86stop": True, "stop_file": True, "stop_latched": True}
    os_ = {"codename": "trixie", "root_mount": "ro", "state_mount": "rw"}
    aa = {"coordinator_label": "hexgenie-coordinator (enforce)", "tcp_listen_host_ns": 0, "tcp_listen_coordinator_ns": 0}
    h1a = {"rows": {g: {"gate": g, "status": "PASS", "detail": None, "measured": {}} for g in kvm_runner.H1A_GATES},
           "summary": {"pass": len(kvm_runner.H1A_GATES), "fail": 0, "not_run": 0, "ok": True, "exit": 0}}
    b1 = {"pass": True, "slot": "A", "os": os_, "apparmor": aa, "journeys": {"pass": True}, "sway": sway, "h1a": h1a,
          "kiosk": {"pass": True}, "install_wrong_key": {"rc": 1}, "install_faulty_b": {"rc": 0},
          "grubenv_after": {"ORDER": "B A", "B_OK": "1", "B_TRY": "0"}}
    b2 = {"pass": True, "slot": "B", "grubenv": {"B_TRY": "1"}}
    b3 = {"pass": True, "slot": "A", "canary_intact": True, "journeys": {"pass": True}}
    return b1, b2, b3


def test_judge_positive():
    assert kvm_runner.judge(*_good_markers())["pass"] is True


@pytest.mark.parametrize("mutate", [
    lambda b1, b2, b3: b1["install_wrong_key"].update(rc=0),
    lambda b1, b2, b3: b1["apparmor"].update(tcp_listen_host_ns=1),
    lambda b1, b2, b3: b2.update(slot="A"),
    lambda b1, b2, b3: b3.update(canary_intact=False),
    lambda b1, b2, b3: b3.update(slot="B"),
])
def test_judge_negative(mutate):
    b1, b2, b3 = _good_markers()
    mutate(b1, b2, b3)
    assert kvm_runner.judge(b1, b2, b3)["pass"] is False


@pytest.mark.parametrize("gate", kvm_runner.H1A_GATES)
@pytest.mark.parametrize("how", ["FAIL", "NOT_RUN", "missing_row", "wrong_gate_name", "no_h1a_block"])
def test_judge_requires_every_h1a_gate_to_pass(gate, how):
    b1, b2, b3 = _good_markers()
    rows = b1["h1a"]["rows"]
    if how in ("FAIL", "NOT_RUN"):
        rows[gate]["status"] = how
    elif how == "missing_row":
        del rows[gate]
    elif how == "wrong_gate_name":
        rows[gate]["gate"] = "someone_else"
    else:
        del b1["h1a"]
    v = kvm_runner.judge(b1, b2, b3)
    assert v["h1a_" + gate] is False and v["pass"] is False
    others = [v["h1a_" + g] for g in kvm_runner.H1A_GATES if g != gate]
    assert (not any(others)) if how == "no_h1a_block" else all(others)   # only the broken gate's key flips


def test_judge_h1a_gate_keys_match_guest_script_and_focus19_keys_stay_required():
    import importlib.util
    spec = importlib.util.spec_from_file_location("h1a_gates_for_judge", HERE / "guest/h1a_kiosk_gates.py")
    gates = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gates)
    assert tuple(gates.GATES) == tuple(kvm_runner.H1A_GATES) and len(set(gates.GATES)) == 22
    assert gates.GATES[-1] == "native_intent"
    assert tuple(gates.H1A_ROWS) == tuple(kvm_runner.H1A_ROWS) and len(kvm_runner.H1A_ROWS) == 13
    v = kvm_runner.judge(*_good_markers())
    assert v["pass"] is True and {"h1a_" + g for g in gates.GATES} <= set(v)
    for legacy in ("boot1_kiosk", "boot1_sway_stop", "boot1_journeys", "boot3_pass"):  # Focus 19 checks still required
        assert legacy in v
        b1, b2, b3 = _good_markers()
        b1["kiosk"] = {"pass": False}
        b1["sway"]["stop_latched"] = False
        assert kvm_runner.judge(b1, b2, b3)[legacy] is (legacy not in ("boot1_kiosk", "boot1_sway_stop"))


def test_judge_missing_boot_fails():
    b1, b2, _ = _good_markers()
    assert kvm_runner.judge(b1, b2, None)["pass"] is False


def test_boot_argv_has_no_kernel_and_no_network():
    argv = kvm_runner.boot_argv(2, Path("/tmp/x.log"))
    assert "-kernel" not in argv and "-initrd" not in argv and argv[argv.index("-nic") + 1] == "none"
    assert "bootindex=0" in " ".join(argv)


@pytest.mark.skipif(not EVIDENCE.exists(), reason="live KVM evidence not produced on this host yet")
def test_evidence_file_verifies():
    ev = json.loads(EVIDENCE.read_text("utf-8"))
    body = {k: v for k, v in ev.items() if k != "evidence_body_sha256"}
    assert sha256_bytes(canonical(body)) == ev["evidence_body_sha256"]
    m = ev["markers"]
    now = kvm_runner.judge(m.get("boot1"), m.get("boot2"), m.get("boot3"), ev["firmware"], ev.get("provenance"))
    missing = [k for k in now if k not in ev["verdict"]]
    if not missing:
        assert now == ev["verdict"]
    else:  # evidence written before some gates (H1a, provenance, the Home Room rows) existed: the keys it has still
        #     verify, and it can never pass now
        assert all(now[k] == v for k, v in ev["verdict"].items() if k in now and k != "pass")
        assert now["pass"] is False


def test_audit_policy_mentions_mpl_and_mellow():
    from common import SCAFFOLD
    pinned_path = "usr/lib/hexgenie/scaffold/adapters_factory/media_3d.py"
    pinned_bytes = (SCAFFOLD / "adapters_factory/media_3d.py").read_bytes()
    pol = []
    assert image_audit.scan_agpl(pinned_path, pinned_bytes, pol) == []
    assert len(pol) >= 1
    # Unpinned file or 1-byte tampered copy MUST fail closed even with "never-bundled"
    assert image_audit.scan_agpl("sneaky.py", b"# AGPL-3.0 never-bundled", [])
    assert image_audit.scan_agpl(pinned_path, pinned_bytes + b"\n# AGPL-3.0 never-bundled\n", [])
    assert image_audit.scan_agpl("b.py", b"# never bundled: mellow", []), "mellow is never exempt"
    assert image_audit.scan_agpl("c.js", b"// SPDX-License-Identifier: AGPL-3.0-or-later", [])
    # Exact verbatim MPL-2.0 s1.12 definition is stripped; trailing AGPL without blank line still fails!
    mpl = (b'1.12. "Secondary License"\n    means either the GNU General Public License, Version 2.0, the GNU\n'
           b'    Lesser General Public License, Version 2.1, the GNU Affero General Public License, '
           b'Version 3.0, or any later versions of those licenses.')
    assert image_audit.scan_agpl("deb", image_audit.MPL_SECONDARY.sub(b"", mpl)) == []
    assert image_audit.scan_agpl("deb", mpl)
    sneaky_cp = mpl + b"\nLicense: AGPL-3.0-only"
    assert image_audit.scan_agpl("deb", image_audit.MPL_SECONDARY.sub(b"", sneaky_cp))


def test_payload_drops_tests_and_genesis_sources():
    assert payload_packager.is_test("workspace/test_forge_desk.py")
    assert payload_packager.is_test("interface/x/board.test.mjs")
    assert not payload_packager.is_test("workspace/forge_desk.py")
    rows = payload_packager.entries()
    scaffold = [p for p in rows if p.startswith("usr/lib/hexgenie/scaffold/")]
    assert not [p for p in scaffold if "/interface/genesis/" in p or "/launcher/" in p or "/desktop-companion/" in p or "/mobile-companion/" in p]
    assert "usr/lib/hexgenie/scaffold/interface/poses.mts" in rows
    assert "usr/lib/hexgenie/interface/genesis/HexGenieOS.html" in rows


# ---- Wave 1 hardening: chunked scan, --no-copyright, case-insensitive meta, product-default payload ---------

def test_large_file_chunk_scan_finds_marker_past_and_across_4mib():
    cut = image_audit.CHUNK
    past = b"\0" * (cut + 100) + b"License: AGPL-3.0-only"
    across = b"\0" * (cut - 4) + b"GNU AFFERO" + b"\0" * 64
    secret = b"\0" * (cut + 10) + b"-----BEGIN " + b"EC PRIVATE KEY-----"
    stats = {}
    agpl, secrets, _ = image_audit.audit_files({"big1.bin": past, "big2.bin": across, "big3.bin": secret}, None, stats)
    assert {h["path"] for h in agpl} == {"big1.bin", "big2.bin"}
    assert [x["kind"] for x in secrets] == ["private_key"]
    assert stats["large_files_scanned"] == 3
    assert image_audit.audit_files({"clean.bin": b"\0" * (cut + 1)}, None, {})[0] == []


def test_no_copyright_can_never_pass(monkeypatch=None):
    fake_lock = {"packages": [], "lock_sha256": "x", "wheels": [], "components": LOCK["components"]}
    saved = (image_audit.audit_debs, image_audit.vendor_wheels.check, image_audit.payload_packager.entries,
             image_audit.owner_exceptions, image_audit.json.loads)
    saved_room = image_audit.room_matches_pin
    try:
        image_audit.room_matches_pin = lambda files: True  # the stand-in payload has no real room; pinned below
        image_audit.audit_debs = lambda lock, with_copyright=True: ([], [])
        image_audit.vendor_wheels.check = lambda v: None
        image_audit.payload_packager.entries = lambda: {p: (b"<html>", "genesis") for p in image_audit.PAGES}
        image_audit.owner_exceptions = lambda files: {}
        image_audit.json.loads = lambda text: fake_lock
        full, sbom = image_audit.run(None, with_copyright=True)
        assert sbom["debian"]["components"] == LOCK["components"]
        skipped, _ = image_audit.run(None, with_copyright=False)
    finally:
        (image_audit.audit_debs, image_audit.vendor_wheels.check, image_audit.payload_packager.entries,
         image_audit.owner_exceptions, image_audit.json.loads) = saved
        image_audit.room_matches_pin = saved_room
    assert full["pass"] is True and full["copyright_scanned"] is True
    assert skipped["pass"] is False and skipped["copyright_scanned"] is False


def test_html_meta_is_case_insensitive():
    key, room = image_audit.PAGES
    for tag in (b"<meta name=\"hg-coordinator\" content=x>", b"<META NAME='HG-COORDINATOR'>",
                b"<  Meta\tcontent=1 name=hg-coordinator >"):
        assert image_audit.html_meta({key: b"<html>" + tag, room: b"<html>"}) == 1, tag
        assert image_audit.html_meta({key: b"<html>", room: b"<html>" + tag}) == 1, tag  # the kiosk page counts too
    assert image_audit.html_meta({key: b"<html><meta name=\"viewport\">", room: b"<html>"}) == 0
    try:  # a payload without the Home Room fails closed
        image_audit.html_meta({key: b"<html>"})
        raise AssertionError("missing room page accepted")
    except ValueError:
        pass


def test_payload_entries_default_is_product_build():
    rows = payload_packager.entries(vlock=None)
    assert not [p for p in rows if p.startswith("usr/libexec/hexgenie/test/")]
    assert "usr/libexec/hexgenie/test/focus6_journeys.py" not in rows
    proof = payload_packager.entries(vlock=None, test=True)
    assert "usr/libexec/hexgenie/test/focus6_journeys.py" in proof and "usr/libexec/hexgenie/test/focus6_proof.py" in proof
    # H1a gate script: proof-only. It is in the proof file list and absent from the product payload and from every overlay.
    gate = "usr/libexec/hexgenie/test/h1a_kiosk_gates.py"
    assert gate in proof and proof[gate][1] == "test-overlay"
    assert proof[gate][0] == (HERE / "guest/h1a_kiosk_gates.py").read_bytes()
    assert gate not in rows and not [p for p in rows if "h1a_kiosk_gates" in p]
    assert set(payload_packager.PROOF_GUEST_FILES) == {"focus6_journeys.py", "focus6_proof.py", "h1a_kiosk_gates.py"}
    assert set(proof) - set(rows) == {p for p, (_b, src) in proof.items() if src == "test-overlay"}
    assert not [p for p, (_b, src) in rows.items() if src == "test-overlay"]


def test_proof_flow_runs_h1a_gates_on_the_live_kiosk_before_the_self_check():
    src = (HERE / "guest/focus6_proof.py").read_text("utf-8")
    assert "h1a_kiosk_gates.py" in src and '"all"' in src
    assert src.index('res["h1a"] = h1a()') < src.index('res["kiosk"] = kiosk()')  # self-check rebinds the gate socket
    runner = (HERE / "kvm_runner.py").read_text("utf-8")
    assert '"h1a_" + gate' in runner and "--self-check" not in runner


def test_journeys_cover_focus78_routes():
    src = (HERE / "guest/focus6_journeys.py").read_text("utf-8")
    for route in ("/api/profiles", "/api/covers", "/api/planning/meals", "/api/planning/daily", "/api/planning/project",
                  "/api/apps", "/api/agui/snapshot", "/api/v4/ledger/verify", "/api/v4/revocations/check"):
        assert route in src, route


def test_healthcheck_prefers_dbus_mark_with_cli_fallback():
    src = (OV / "usr/libexec/hexgenie/healthcheck.py").read_text("utf-8")
    assert '("good", "booted")' in src and src.index("mark_good_dbus()") < src.index('"rauc", "status", "mark-good"')
    cfg = (OV / "boot/grub/grub.cfg").read_text("utf-8")
    assert "set A_TRY=1" in cfg  # TRY-before-boot fallback is untouched


def test_builder_gates_proof_unit_for_product_builds():
    src = (HERE / "guest/builder.sh").read_text("utf-8")
    assert "if [ -f /t/etc/systemd/system/hexgenie-focus6-proof.service ]; then" in src
    assert "hexgenie-healthcheck.service hexgenie-focus6-proof.service" not in src


# ---- Focus 9/10 guest journey routes ----------------------------------------------------------------------
def _journeys():
    import importlib.util
    spec = importlib.util.spec_from_file_location("focus6_journeys_under_test", HERE / "guest/focus6_journeys.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_F20_SEATS = {
    "ok": True, "measurement_source": "saved_trial", "watermark_mib": 2048,
    "seats": {
        "daily_coexistence": {"model": "Nanbeige4.3-3B-Q4_K_M", "status": "MEASURED",
                              "license_gate_status": "cleared",
                              "measurements": {"short_probe": {"status": "MEASURED", "completion_tokens": 16,
                                                                "ttft_ms": 203.3, "tok_per_s": 49.09, "elapsed_ms": 325.9},
                                               **{k: {"status": "NOT_RUN"} for k in ("32k", "128k", "512k")}}},
        "long_context_video": {"license_gate_status": "blocked_pending_artifact_review",
                               "drafter_license_cleared": False, "status": "NOT_RUN",
                               "measurements": {"short_probe": {"status": "NOT_RUN"}}},
        **{k: {"status": "NOT_RUN"} for k in
           ("evicted_on_demand", "heavy_reasoning", "local_embeddings", "overnight_dreaming")},
    },
}


def test_saved_model_trial_checks_use_the_same_response_and_reject_false_success():
    checks = {"saved_workstation_trial", "context_counts", "artifact_review", "private_paths_absent"}
    path = "/api/v4/models/seats"
    j = _journeys()
    c = _FakeClient()
    good = j.j_f9_f10_routes(c)
    assert good["semantics"] == dict.fromkeys(checks, True) and not good["semantic_failed"]
    assert c.calls.count(("GET", path)) == 1
    for name, change in (
        ("saved_workstation_trial", lambda d: d.update(measurement_source="guest")),
        ("saved_workstation_trial", lambda d: d["seats"]["daily_coexistence"]["measurements"]["short_probe"].update(
            tok_per_s=4909)),
        ("context_counts", lambda d: d["seats"]["daily_coexistence"]["measurements"].update(
            {"32k": {"status": "MEASURED", "tok_per_s": 49.09}})),
        ("artifact_review", lambda d: d["seats"]["long_context_video"].update(drafter_license_cleared=True)),
        ("private_paths_absent", lambda d: d.update(baseline=[{"workload": "D:/private"}])),
    ):
        bad = copy.deepcopy(_F20_SEATS)
        change(bad)
        rc, result = _run_main_full({path: (200, bad)})
        assert rc == 1 and result["failed"] == ["f9_f10_routes"]
        record = result["f9_f10_routes"]
        assert not record["failed_routes"] and record["semantic_failed"] == [name]
        assert "D:/private" not in json.dumps(record)


_F9_F10_GOOD = {
    "/api/v4/safe-mode": {"ok": True, "active": False},
    "/api/v4/models/seats": _F20_SEATS,
    "/api/v4/retention": {"ok": True, "items": []},
    "/api/v4/router/shadow": {"ok": True, "shadow_log": [], "user_overrides": {}},
    "/api/v4/provenance/stale": {"ok": True, "stale": []},
    "/api/v4/projection": {"ok": True, "projection": {}, "validation": {}},
    "/api/v4/onboarding": {"ok": True, "acts": [], "total_acts": 0},
    "/api/v4/needs-you/digest": {"ok": True, "items": [], "end_marker": "End."},
    "/api/v4/sensors": {"ok": True, "sensors": {}, "audit": {}},
}

_F11_GOOD = {
    "/api/v4/coverage/smoke": {"ok": True, "capabilities": [], "summary": {}},
    "/api/v4/schedule/gate": {"ok": True, "work_orders": [], "dependency_order_ok": True},
    "/api/v4/recipes/graph": {"ok": True, "recipes": [], "stale_count": 0},
    "/api/v4/reforge/proposals": {"ok": True, "proposals": [], "forbidden_zones": []},
    "/api/v4/slots/world": {"ok": True, "pack": "plain", "menus": {}, "world_map": {}},
    "/api/v4/mesh/status": {"ok": True, "devices": [], "workers": [], "leases": []},
    "/api/v4/ops/install-status": {"ok": True, "portable_verifier_ready": True},
}

_F12_GOOD = {
    "/api/v4/coverage/w12": {"ok": True, "capabilities": [], "system_areas": [], "summary": {}},
    "/api/v4/publish/preview": {"ok": True, "projection": {}, "validation": {}, "export_rules_ok": True},
    "/api/v4/foundry/adapters": {"ok": True, "adapters": [], "hardware_live_trained": False},
    "/api/v4/compounding/status": {"ok": True, "trials": [], "summary": {}},
    "/api/v4/sidetasks/status": {"ok": True, "side_tasks": [], "milestones": [], "mail_offline_default": True},
}

_F13_GOOD = {
    "/api/f13/files/status": {"ok": True, "workspace_root": "/tmp", "restic": {"installed": False}, "smart": {"status": "unavailable"}},
    "/api/f13/office/status": {"ok": True, "zero_agpl": True, "backends": {}, "translation": {"available": False}},
    "/api/f13/comms/status": {"ok": True, "accounts_enabled": False, "mail_offline_default": True, "fts_on_disk": False},
    "/api/f13/utils/status": {"ok": True, "clipboard_enabled": False, "clipboard_ram_only": True, "macros": {"status": "PARKED"}},
}

_F15_GOOD = {
    "/api/f15/photo/status": {"ok": True, "tool": "f15_photo_v2", "allowed_models": ["birefnet", "isnet", "u2net"], "auto_download": False},
    "/api/f15/video/status": {"ok": True, "tool": "f15_video_nle", "ffmpeg_available": True, "broadcast_status": "BLOCKED: needs grant"},
    "/api/f15/mediagen/status": {"ok": True, "tool": "f15_mediagen", "comfyui": {"reachable": False}, "wan2gp": {"host_only": True}},
}

_F16_GOOD = {
    "/api/f16/game/status": {"ok": True, "tool": "f16_game", "genres": ["platformer", "topdown", "puzzle", "arcade"], "exporters": ["html", "godot", "unity"], "playtest_ready": True},
    "/api/f16/3d/status": {"ok": True, "tool": "f16_3d", "trimesh_available": True, "manifold3d_available": True, "four_d_anyone": {"weights_license_cleared": False}},
}


_F17_FAST_SAM = {"available": False, "code_license": "MIT", "pinned_commit": "d72aa36", "weights_license_cleared": False,
                 "status": "NOT_RUN", "block_reasons": [
                     "SAM 3D Body weights licence not cleared",
                     "checkpoints are pickle files loaded with weights_only=False; only safetensors are admissible",
                     "Ultralytics detector excluded by image licensing policy",
                     "checkpoints auto-download on first run; offline-first forbids it"]}
_F17_TOGGLE, _F17_KILL = "/api/v4/sensors/toggle", "/api/v4/sensors/kill"
_F17_DETECT, _F17_REPS = "/api/f17/motion/gestures/detect", "/api/f17/motion/reps/count"
_F17_CLOSED = {"detail": "motion analysis is closed: turn the camera on to start again"}
# Valid bodies (shapes from focus17-contract.json) for the 3 statuses and the 200 work rows; after a kill the
# fake answers detect/reps with the contract's 409.
_F17_GOOD = {
    "/api/f17/motion/status": {
        "ok": True, "tool": "f17_motion", "gestures": ["confirm", "cancel", "pause", "next", "why"], "gesture_tier_max": 1,
        "face_inference": False, "camera": {"backend": None, "live_capture": "NOT_RUN", "ram_only": True, "frames_on_disk": 0,
                                            "kill_switch": "B15", "analysis_open": False},
        "rep_modes": ["curl", "pushup", "squat"], "fast_sam_3d_body": _F17_FAST_SAM, "paid_usd": 0.0, "handsfree_level": "H3",
        "data_class_max": "P0", "gesture_approval": "NOT_RUN"},
    "/api/f17/avatar/status": {
        "ok": True, "tool": "f17_avatar", "engine": {"name": "hexgenie-glyph", "kind": "canvas2d_procedural", "license": "first-party",
                                                     "face_tracking_included": False, "bundled_character": "glyph", "webgl_required": False},
        "lipsync_ready": True, "vowels": ["a", "i", "u", "e", "o", "n"], "face_inference": False, "max_lipsync_chars": 2000,
        "paid_usd": 0.0, "handsfree_level": "H3", "data_class_max": "P0"},
    "/api/f17/teach/status": {
        "ok": True, "tool": "f17_teach", "courses": [{"id": "lines-and-slopes", "title": "Lines and slopes", "lesson_count": 1},
                                                     {"id": "python-first-steps", "title": "Python first steps", "lesson_count": 1}],
        "code_sandbox": {"available": False, "reason": "student code execution is not built in Focus 17 (no verified OS isolation boundary)",
                         "network": False, "execution": "NOT_RUN"},
        "srs_ready": True, "anki_export_formats": ["tsv"], "plotter": "canvas", "x51_calm": True, "paid_usd": 0.0, "handsfree_level": "H3",
        "data_class_max": "P0"},
    _F17_TOGGLE: {"ok": True, "sensors": {"camera": {"enabled": True}}},
    _F17_DETECT: {"ok": True, "gestures": [], "frames_seen": 3, "model_calls": 0, "retained_frames": 0},
    _F17_REPS: {"ok": True, "mode": "squat", "count": 0, "events": [], "frames_seen": 2, "message": "Hold the starting position briefly.",
                "model_calls": 0, "retained_frames": 0},
    "/api/f17/avatar/lipsync": {"ok": True, "frames": [{"t0": 0.0, "t1": 0.0714, "vowel": "n"}, {"t0": 0.0714, "t1": 0.2857, "vowel": "e"},
                                                       {"t0": 0.2857, "t1": 0.3571, "vowel": "o"}],
                                "duration_s": 0.3571, "vowels": ["a", "i", "u", "e", "o", "n"], "model_calls": 0, "face_inference": False},
    "/api/f17/teach/plot": {"ok": True, "expr": "x ** 2", "x_min": -2, "x_max": 2, "n": 5,
                            "points": [[-2.0, 4.0], [-1.0, 1.0], [0.0, 0.0], [1.0, 1.0], [2.0, 4.0]], "y_min": 0.0, "y_max": 4.0, "finite_count": 5},
    _F17_KILL: {"ok": True, "killed": True, "sensors": {"camera": {"enabled": False}}},
}


class _FakeClient:
    """Stands in for journeys.Client: overrides maps path -> (status, data) or an Exception to raise.

    f17 maps an F17 path to a function that edits a copy of its good 200 body; after_kill maps detect/reps to the
    (status, data) to return once the kill row has run (default: the contract's 409)."""

    def __init__(self, overrides=None, f17=None, after_kill=None):
        self.overrides, self.calls = overrides or {}, []
        self.f17, self.after_kill, self.killed = f17 or {}, after_kill or {}, False

    def call(self, method, path, body=None, accept="application/json"):
        self.calls.append((method, path))
        o = self.overrides.get(path)
        if isinstance(o, Exception):
            raise o
        if o is not None:
            return o
        if path.startswith("/api/f18/professions"):
            return _f18_response(method, path, body)
        if path in _F17_GOOD:
            if path == _F17_KILL:
                self.killed = True
            elif path == _F17_TOGGLE:
                self.killed = False
            elif self.killed and path in (_F17_DETECT, _F17_REPS):
                return self.after_kill.get(path, (409, copy.deepcopy(_F17_CLOSED)))
            data = copy.deepcopy(_F17_GOOD[path])
            if path in self.f17:
                self.f17[path](data)
            return 200, data
        if path in _F9_F10_GOOD:
            return 200, copy.deepcopy(_F9_F10_GOOD[path])
        if path in _F11_GOOD:
            return 200, copy.deepcopy(_F11_GOOD[path])
        if path in _F12_GOOD:
            return 200, copy.deepcopy(_F12_GOOD[path])
        if path in _F13_GOOD:
            return 200, copy.deepcopy(_F13_GOOD[path])
        if path in _F15_GOOD:
            return 200, copy.deepcopy(_F15_GOOD[path])
        if path in _F16_GOOD:
            return 200, copy.deepcopy(_F16_GOOD[path])
        return 200, {"ok": True}


def test_f78_routes_unchanged():
    j = _journeys()
    assert [(r[0], r[1], r[2]) for r in j.F78_ROUTES] == [
        ("profiles", "GET", "/api/profiles"), ("covers", "GET", "/api/covers"),
        ("planning_meals", "POST", "/api/planning/meals"), ("planning_daily", "POST", "/api/planning/daily"),
        ("planning_project", "POST", "/api/planning/project"), ("apps", "GET", "/api/apps"),
        ("agui_snapshot", "GET", "/api/agui/snapshot"), ("v4_ledger_verify", "GET", "/api/v4/ledger/verify"),
        ("v4_revocations_check", "GET", "/api/v4/revocations/check")]


def test_f9_f10_routes_shape():
    j = _journeys()
    assert len(j.F9_F10_ROUTES) == 9
    assert {r[3] for r in j.F9_F10_ROUTES} == {None} and {r[1] for r in j.F9_F10_ROUTES} == {"GET"}
    assert {r[2]: (r[0], r[4], r[5]) for r in j.F9_F10_ROUTES} == {
        "/api/v4/safe-mode": ("v4_safe_mode", ("ok", "active"), {"active": bool}),
        "/api/v4/models/seats": ("v4_models_seats", ("ok", "seats"), {"seats": dict}),
        "/api/v4/retention": ("v4_retention", ("ok", "items"), {"items": list}),
        "/api/v4/router/shadow": ("v4_router_shadow", ("ok", "shadow_log", "user_overrides"),
                                  {"shadow_log": list, "user_overrides": dict}),
        "/api/v4/provenance/stale": ("v4_provenance_stale", ("ok", "stale"), {"stale": list}),
        "/api/v4/projection": ("v4_projection", ("ok", "projection", "validation"),
                               {"projection": dict, "validation": dict}),
        "/api/v4/onboarding": ("v4_onboarding", ("ok", "acts", "total_acts"), {"acts": list}),
        "/api/v4/needs-you/digest": ("v4_needs_you_digest", ("ok", "items", "end_marker"), {"items": list}),
        "/api/v4/sensors": ("v4_sensors", ("ok", "sensors", "audit"), {"sensors": dict, "audit": dict})}
    assert not {r[2] for r in j.F9_F10_ROUTES} & {r[2] for r in j.F78_ROUTES}


def test_f9_f10_journey_passes_when_all_routes_good():
    j = _journeys()
    out = j.j_f9_f10_routes(_FakeClient())
    assert out["failed_routes"] == [] and out["route_count"] == 9 and len(out["routes"]) == 9
    assert all(row["pass"] and row["status"] == 200 for row in out["routes"].values())


@pytest.mark.parametrize("bad", ["status500", "missing_key", "bad_type", "ok_false", "raises", "non_json"])
def test_f9_f10_journey_records_failure_and_continues(bad):
    j = _journeys()
    path = "/api/v4/router/shadow"  # mid-list route: later routes must still run
    override = {"status500": (500, {"ok": False, "error": "boom"}),
                "missing_key": (200, {"ok": True, "shadow_log": []}),
                "bad_type": (200, {"ok": True, "shadow_log": {}, "user_overrides": {}}),
                "ok_false": (200, {"ok": False, "shadow_log": [], "user_overrides": {}}),
                "raises": OSError("uds gone"),
                "non_json": (200, b"<html>")}[bad]
    c = _FakeClient({path: override})
    out = j.j_f9_f10_routes(c)
    assert out["failed_routes"] == ["v4_router_shadow"] and out["route_count"] == 9
    assert out["routes"]["v4_router_shadow"]["pass"] is False
    assert [p for _, p in c.calls] == [r[2] for r in j.F9_F10_ROUTES]  # every route was still attempted
    assert out["routes"]["v4_sensors"]["pass"] is True


def _run_main_full(overrides, fake=None):
    import contextlib
    import io
    j = _journeys()
    ok = lambda *a, **k: {"ok": True}  # noqa: E731
    for name in ("j_health", "j_ui", "j_harmonia", "j_docs", "j_photo_forge", "j_voice", "j_f78_routes", "j_canary_write"):
        setattr(j, name, ok)
    j.Client = lambda *a, **k: fake if fake is not None else _FakeClient(overrides)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = j.main(["full", "--tcp", "127.0.0.1:1", "--token", "t"])
    return rc, json.loads(buf.getvalue())


def test_main_full_runs_f9_f10_routes_before_canary():
    rc, out = _run_main_full({})
    assert rc == 0 and out["pass"] is True and out["failed"] == []
    assert out["f9_f10_routes"]["route_count"] == 9
    src = (HERE / "guest/focus6_journeys.py").read_text("utf-8")
    assert src.index('("f78_routes"') < src.index('("f9_f10_routes"') < src.index('("canary", lambda: j_canary_write')


def test_main_full_fails_when_f9_f10_route_fails():
    rc, out = _run_main_full({"/api/v4/sensors": (500, {"ok": False})})
    assert rc == 1 and out["pass"] is False and out["failed"] == ["f9_f10_routes"]
    assert out["f9_f10_routes"]["failed_routes"] == ["v4_sensors"]
    assert "canary" in out  # later journeys still ran


# ---- Focus 11 guest journey routes ------------------------------------------------------------------------

def test_f11_routes_shape_and_prior_routes_intact():
    j = _journeys()
    assert len(j.F78_ROUTES) == 9
    assert len(j.F9_F10_ROUTES) == 9
    assert len(j.F11_ROUTES) == 7
    assert {r[3] for r in j.F11_ROUTES} == {None} and {r[1] for r in j.F11_ROUTES} == {"GET"}
    assert {r[2]: (r[0], r[4], r[5]) for r in j.F11_ROUTES} == {
        "/api/v4/coverage/smoke": ("v4_coverage_smoke", ("ok", "capabilities", "summary"),
                                   {"capabilities": list, "summary": dict}),
        "/api/v4/schedule/gate": ("v4_schedule_gate", ("ok", "work_orders", "dependency_order_ok"),
                                  {"work_orders": list, "dependency_order_ok": bool}),
        "/api/v4/recipes/graph": ("v4_recipes_graph", ("ok", "recipes", "stale_count"),
                                  {"recipes": list, "stale_count": int}),
        "/api/v4/reforge/proposals": ("v4_reforge_proposals", ("ok", "proposals", "forbidden_zones"),
                                      {"proposals": list, "forbidden_zones": list}),
        "/api/v4/slots/world": ("v4_slots_world", ("ok", "pack", "menus", "world_map"),
                                {"menus": dict, "world_map": dict}),
        "/api/v4/mesh/status": ("v4_mesh_status", ("ok", "devices", "workers", "leases"),
                                {"devices": list, "workers": list, "leases": list}),
        "/api/v4/ops/install-status": ("v4_ops_install_status", ("ok", "portable_verifier_ready"),
                                       {"portable_verifier_ready": bool}),
    }
    f11_paths = {r[2] for r in j.F11_ROUTES}
    assert not f11_paths & {r[2] for r in j.F78_ROUTES}
    assert not f11_paths & {r[2] for r in j.F9_F10_ROUTES}


def test_f11_journey_passes_when_all_routes_good():
    j = _journeys()
    out = j.j_f11_routes(_FakeClient())
    assert out["failed_routes"] == [] and out["route_count"] == 7 and len(out["routes"]) == 7
    assert all(row["pass"] and row["status"] == 200 for row in out["routes"].values())


@pytest.mark.parametrize("bad", ["status500", "missing_key", "bad_type", "ok_false", "raises", "non_json"])
def test_f11_journey_records_failure_and_continues(bad):
    j = _journeys()
    path = "/api/v4/reforge/proposals"  # mid-list route: later routes must still run
    override = {"status500": (500, {"ok": False, "error": "boom"}),
                "missing_key": (200, {"ok": True, "proposals": []}),
                "bad_type": (200, {"ok": True, "proposals": {}, "forbidden_zones": []}),
                "ok_false": (200, {"ok": False, "proposals": [], "forbidden_zones": []}),
                "raises": OSError("uds gone"),
                "non_json": (200, b"<html>")}[bad]
    c = _FakeClient({path: override})
    out = j.j_f11_routes(c)
    assert out["failed_routes"] == ["v4_reforge_proposals"] and out["route_count"] == 7
    assert out["routes"]["v4_reforge_proposals"]["pass"] is False
    assert [p for _, p in c.calls] == [r[2] for r in j.F11_ROUTES]  # every route was still attempted
    assert out["routes"]["v4_ops_install_status"]["pass"] is True


def test_main_full_runs_f11_routes_before_canary():
    rc, out = _run_main_full({})
    assert rc == 0 and out["pass"] is True and out["failed"] == []
    assert out["f11_routes"]["route_count"] == 7
    src = (HERE / "guest/focus6_journeys.py").read_text("utf-8")
    assert (src.index('("f78_routes"') < src.index('("f9_f10_routes"')
            < src.index('("f11_routes"') < src.index('("canary", lambda: j_canary_write'))


def test_main_full_fails_when_f11_route_fails():
    rc, out = _run_main_full({"/api/v4/ops/install-status": (500, {"ok": False})})
    assert rc == 1 and out["pass"] is False and out["failed"] == ["f11_routes"]
    assert out["f11_routes"]["failed_routes"] == ["v4_ops_install_status"]
    assert "canary" in out  # later journeys still ran


# ---- Focus 12 guest journey routes & Focus 11/12 packaging expectations -----------------------------------

def test_f12_routes_shape_and_prior_routes_intact():
    j = _journeys()
    assert len(j.F78_ROUTES) == 9
    assert len(j.F9_F10_ROUTES) == 9
    assert len(j.F11_ROUTES) == 7
    assert len(j.F12_ROUTES) == 5
    assert {r[3] for r in j.F12_ROUTES} == {None} and {r[1] for r in j.F12_ROUTES} == {"GET"}
    assert {r[2]: (r[0], r[4], r[5]) for r in j.F12_ROUTES} == {
        "/api/v4/coverage/w12": ("v4_coverage_w12", ("ok", "capabilities", "system_areas", "summary"),
                                 {"capabilities": list, "system_areas": list, "summary": dict}),
        "/api/v4/publish/preview": ("v4_publish_preview", ("ok", "projection", "validation", "export_rules_ok"),
                                    {"projection": dict, "validation": dict, "export_rules_ok": bool}),
        "/api/v4/foundry/adapters": ("v4_foundry_adapters", ("ok", "adapters", "hardware_live_trained"),
                                     {"adapters": list, "hardware_live_trained": bool}),
        "/api/v4/compounding/status": ("v4_compounding_status", ("ok", "trials", "summary"),
                                       {"trials": list, "summary": dict}),
        "/api/v4/sidetasks/status": ("v4_sidetasks_status", ("ok", "side_tasks", "milestones", "mail_offline_default"),
                                     {"side_tasks": list, "milestones": list, "mail_offline_default": bool}),
    }
    f12_paths = {r[2] for r in j.F12_ROUTES}
    assert not f12_paths & {r[2] for r in j.F78_ROUTES}
    assert not f12_paths & {r[2] for r in j.F9_F10_ROUTES}
    assert not f12_paths & {r[2] for r in j.F11_ROUTES}


def test_f12_journey_passes_when_all_routes_good():
    j = _journeys()
    out = j.j_f12_routes(_FakeClient())
    assert out["failed_routes"] == [] and out["route_count"] == 5 and len(out["routes"]) == 5
    assert all(row["pass"] and row["status"] == 200 for row in out["routes"].values())


@pytest.mark.parametrize("bad", ["status500", "missing_key", "bad_type", "ok_false", "raises", "non_json"])
def test_f12_journey_records_failure_and_continues(bad):
    j = _journeys()
    path = "/api/v4/foundry/adapters"  # mid-list route: later routes must still run
    override = {"status500": (500, {"ok": False, "error": "boom"}),
                "missing_key": (200, {"ok": True, "adapters": []}),
                "bad_type": (200, {"ok": True, "adapters": {}, "hardware_live_trained": False}),
                "ok_false": (200, {"ok": False, "adapters": [], "hardware_live_trained": False}),
                "raises": OSError("uds gone"),
                "non_json": (200, b"<html>")}[bad]
    c = _FakeClient({path: override})
    out = j.j_f12_routes(c)
    assert out["failed_routes"] == ["v4_foundry_adapters"] and out["route_count"] == 5
    assert out["routes"]["v4_foundry_adapters"]["pass"] is False
    assert [p for _, p in c.calls] == [r[2] for r in j.F12_ROUTES]  # every route was still attempted
    assert out["routes"]["v4_sidetasks_status"]["pass"] is True


def test_main_full_runs_f12_routes_after_f11_and_before_canary():
    rc, out = _run_main_full({})
    assert rc == 0 and out["pass"] is True and out["failed"] == []
    assert out["f11_routes"]["route_count"] == 7
    assert out["f12_routes"]["route_count"] == 5
    src = (HERE / "guest/focus6_journeys.py").read_text("utf-8")
    assert (src.index('("f78_routes"') < src.index('("f9_f10_routes"')
            < src.index('("f11_routes"') < src.index('("f12_routes"')
            < src.index('("canary", lambda: j_canary_write'))


def test_main_full_fails_when_f12_route_fails():
    rc, out = _run_main_full({"/api/v4/sidetasks/status": (500, {"ok": False})})
    assert rc == 1 and out["pass"] is False and out["failed"] == ["f12_routes"]
    assert out["f12_routes"]["failed_routes"] == ["v4_sidetasks_status"]
    assert "canary" in out  # later journeys still ran


def test_f13_routes_shape_and_order():
    j = _journeys()
    assert len(j.F13_ROUTES) == 4
    assert {r[3] for r in j.F13_ROUTES} == {None} and {r[1] for r in j.F13_ROUTES} == {"GET"}
    out = j.j_f13_routes(_FakeClient())
    assert out["route_count"] == 4 and out["failed_routes"] == []
    rc, full = _run_main_full({})
    assert rc == 0 and full["pass"] is True and full["f13_routes"]["route_count"] == 4
    src = (HERE / "guest/focus6_journeys.py").read_text("utf-8")
    assert src.index('("f12_routes"') < src.index('("f13_routes"') < src.index('("canary", lambda: j_canary_write')
    rc2, fail_out = _run_main_full({"/api/f13/comms/status": (500, {"ok": False})})
    assert rc2 == 1 and fail_out["pass"] is False and fail_out["failed"] == ["f13_routes"]
    assert fail_out["f13_routes"]["failed_routes"] == ["f13_comms_status"]
    from common import SCAFFOLD
    rows = payload_packager.entries(vlock=None)
    for mod in (
        "adapters_factory/f13_files_ext.py",
        "adapters_factory/f13_utils_ext.py",
        "docs_pipeline/office_studio.py",
        "stage6/comms_vault.py",
        "coordinator/routes_f13_files.py",
        "coordinator/routes_f13_office.py",
        "coordinator/routes_f13_comms.py",
        "coordinator/routes_f13_utils.py",
    ):
        assert (SCAFFOLD / mod).is_file(), f"Focus 13 runtime module missing in working tree: {mod}"
        assert not payload_packager.is_test(mod), f"Focus 13 runtime module misclassified as test: {mod}"
    for dropped in (
        "adapters_factory/test_f13_files.py",
        "adapters_factory/test_f13_utils.py",
        "docs_pipeline/test_office_studio.py",
        "stage6/test_comms_vault.py",
        "coordinator/test_focus13_coordinator.py",
        "interface/genesis/focus13-ui.test.mjs",
        "interface/genesis/focus13.browser.test.mjs",
    ):
        assert (SCAFFOLD / dropped).is_file(), f"Focus 13 test file missing in working tree: {dropped}"
        assert payload_packager.is_test(dropped), dropped
        assert "usr/lib/hexgenie/scaffold/" + dropped not in rows
    assert "usr/lib/hexgenie/scaffold/interface/genesis/focus13-panels.mjs" not in rows


def test_payload_focus11_and_focus12_packaging_expectations():
    from common import SCAFFOLD
    rows = payload_packager.entries(vlock=None)
    # Focus 11 runtime modules are committed under scaffold/ and ship in the Debian 13 payload without tests
    f11_runtime = (
        "usr/lib/hexgenie/scaffold/v4_governance/capability_smoke.py",
        "usr/lib/hexgenie/scaffold/v4_governance/schedule_gate.py",
        "usr/lib/hexgenie/scaffold/learning/recipe_graph.py",
        "usr/lib/hexgenie/scaffold/v4_governance/reforge_gate.py",
        "usr/lib/hexgenie/scaffold/stage6/pack_and_slots.py",
        "usr/lib/hexgenie/scaffold/v4_runtime/device_mesh.py",
        "usr/lib/hexgenie/scaffold/v4_governance/windows_ops.py",
    )
    for mod in f11_runtime:
        assert mod in rows, f"Focus 11 runtime module missing from payload: {mod}"
    # Focus 11/12 test files and raw Genesis ES sources are never shipped inside usr/lib/hexgenie/scaffold/
    f11_dropped = (
        "v4_governance/test_capability_smoke.py",
        "v4_governance/test_reforge_gate.py",
        "v4_runtime/test_device_mesh_and_winops.py",
    )
    f12_dropped = (
        "v4_governance/test_capability_smoke_w12.py",
        "v4_governance/test_projection_publisher.py",
        "gateway/test_adapter_foundry.py",
        "learning/test_compounding_harness.py",
        "stage6/test_side_tasks_and_drafts.py",
        "coordinator/test_focus12_coordinator.py",
        "interface/genesis/focus12-ui.test.mjs",
        "interface/genesis/focus12.browser.test.mjs",
    )
    for dropped in f11_dropped + f12_dropped:
        assert (SCAFFOLD / dropped).is_file(), f"expected test file missing in working tree: {dropped}"
        assert payload_packager.is_test(dropped), dropped
        assert "usr/lib/hexgenie/scaffold/" + dropped not in rows
    # Focus 12 runtime module paths are real files and non-test so git_tree packages them once committed, while raw genesis panels stay dropped
    for f12_runtime in (
        "v4_governance/capability_smoke_w12.py",
        "v4_governance/projection_publisher.py",
        "gateway/adapter_foundry.py",
        "learning/compounding_harness.py",
        "stage6/side_tasks_and_drafts.py",
    ):
        assert (SCAFFOLD / f12_runtime).is_file(), f"Focus 12 runtime module missing in working tree: {f12_runtime}"
        assert not payload_packager.is_test(f12_runtime), f12_runtime
    assert "usr/lib/hexgenie/scaffold/interface/genesis/focus12-panels.mjs" not in rows
    assert "usr/lib/hexgenie/interface/genesis/HexGenieOS.html" in rows


def test_f15_routes_shape_and_order():
    j = _journeys()
    assert len(j.F15_ROUTES) == 3
    assert {r[3] for r in j.F15_ROUTES} == {None} and {r[1] for r in j.F15_ROUTES} == {"GET"}
    out = j.j_f15_routes(_FakeClient())
    assert out["route_count"] == 3 and out["failed_routes"] == []
    rc, full = _run_main_full({})
    assert rc == 0 and full["pass"] is True and full["f15_routes"]["route_count"] == 3
    src = (HERE / "guest/focus6_journeys.py").read_text("utf-8")
    assert src.index('("f13_routes"') < src.index('("f15_routes"') < src.index('("canary", lambda: j_canary_write')
    rc2, fail_out = _run_main_full({"/api/f15/mediagen/status": (500, {"ok": False})})
    assert rc2 == 1 and fail_out["pass"] is False and fail_out["failed"] == ["f15_routes"]
    assert fail_out["f15_routes"]["failed_routes"] == ["f15_mediagen_status"]
    from common import SCAFFOLD
    rows = payload_packager.entries(vlock=None)
    for mod in (
        "adapters_factory/f15_photo_v2.py",
        "adapters_factory/f15_video_nle.py",
        "adapters_factory/f15_mediagen.py",
        "coordinator/routes_f15_photo.py",
        "coordinator/routes_f15_video.py",
        "coordinator/routes_f15_mediagen.py",
    ):
        assert (SCAFFOLD / mod).is_file(), f"Focus 15 runtime module missing: {mod}"
        assert not payload_packager.is_test(mod), f"Focus 15 runtime module misclassified as test: {mod}"
    for dropped in (
        "adapters_factory/test_f15_photo_v2.py",
        "adapters_factory/test_f15_video_nle.py",
        "adapters_factory/test_f15_mediagen.py",
        "coordinator/test_focus15_coordinator.py",
        "interface/genesis/focus15-ui.test.mjs",
        "interface/genesis/focus15.browser.test.mjs",
    ):
        assert (SCAFFOLD / dropped).is_file(), f"Focus 15 test file missing: {dropped}"
        assert payload_packager.is_test(dropped), dropped
        assert "usr/lib/hexgenie/scaffold/" + dropped not in rows
    assert "usr/lib/hexgenie/scaffold/interface/genesis/focus15-panels.mjs" not in rows


def test_f16_routes_shape_and_order():
    j = _journeys()
    assert len(j.F16_ROUTES) == 2
    assert {r[3] for r in j.F16_ROUTES} == {None} and {r[1] for r in j.F16_ROUTES} == {"GET"}
    out = j.j_f16_routes(_FakeClient())
    assert out["route_count"] == 2 and out["failed_routes"] == []
    rc, full = _run_main_full({})
    assert rc == 0 and full["pass"] is True and full["f16_routes"]["route_count"] == 2
    src = (HERE / "guest/focus6_journeys.py").read_text("utf-8")
    assert src.index('("f15_routes"') < src.index('("f16_routes"') < src.index('("canary", lambda: j_canary_write')
    rc2, fail_out = _run_main_full({"/api/f16/3d/status": (500, {"ok": False})})
    assert rc2 == 1 and fail_out["pass"] is False and fail_out["failed"] == ["f16_routes"]
    assert fail_out["f16_routes"]["failed_routes"] == ["f16_3d_status"]
    from common import SCAFFOLD
    rows = payload_packager.entries(vlock=None)
    for mod in (
        "game_forge/__init__.py",
        "game_forge/project_schema.py",
        "game_forge/html_exporter.py",
        "game_forge/engine_exporters.py",
        "game_forge/opengame_adapter.py",
        "game_forge/playtest_harness.py",
        "adapters_factory/f16_3d_pipeline.py",
        "coordinator/routes_f16_game.py",
        "coordinator/routes_f16_3d.py",
    ):
        assert (SCAFFOLD / mod).is_file(), f"Focus 16 runtime module missing: {mod}"
        assert not payload_packager.is_test(mod), f"Focus 16 runtime module misclassified as test: {mod}"
    for dropped in (
        "game_forge/test_game_forge.py",
        "game_forge/test_playtest_harness.py",
        "adapters_factory/test_f16_3d_pipeline.py",
        "coordinator/test_focus16_coordinator.py",
        "interface/genesis/focus16-ui.test.mjs",
        "interface/genesis/focus16.browser.test.mjs",
    ):
        assert (SCAFFOLD / dropped).is_file(), f"Focus 16 test file missing: {dropped}"
        assert payload_packager.is_test(dropped), dropped
        assert "usr/lib/hexgenie/scaffold/" + dropped not in rows
    assert "usr/lib/hexgenie/scaffold/interface/genesis/focus16-panels.mjs" not in rows


# ---- Focus 17 guest journey routes (FOCUS17-PLAN.md section 5; Wave 2 section 2.8) ------------------------------

_F17_WANT = ["harmonia_channels/motion_session.py", "harmonia_channels/avatar_puppet.py", "learning/teach_studio.py",
             "sandbox/runner.py", "coordinator/f17_http.py", "coordinator/routes_f17_motion.py",
             "coordinator/routes_f17_avatar.py", "coordinator/routes_f17_teach.py"]  # = wave0 w4a_check.WANT
_F17_TESTS = ["harmonia_channels/test_f17_motion.py", "harmonia_channels/test_f17_avatar.py", "learning/test_f17_teach.py",
              "sandbox/test_f17_sandbox.py", "coordinator/test_focus17_coordinator.py",
              "interface/genesis/focus17-ui.test.mjs", "interface/genesis/focus17.browser.test.mjs",
              "interface/genesis/glyph-avatar.test.mjs"]
_F17_NO_ROWS = ["interface/genesis/focus17-panels.mjs", "interface/genesis/glyph-avatar.mjs",
                "interface/genesis/fixtures/focus17-contract.json"]
_F17_SEMANTICS = ["gesture_tier_max_int_1", "gesture_approval_not_run", "motion_face_inference_false", "camera_ram_only",
                  "fast_sam_blocked", "motion_paid_0", "avatar_engine_glyph", "avatar_face_inference_false", "avatar_paid_0",
                  "code_sandbox_not_run", "teach_paid_0"]
_F17_WORK = ["f17_camera_on", "f17_detect_empty", "f17_reps_still", "f17_lipsync_hello", "f17_plot_parabola", "f17_camera_kill",
             "f17_detect_after_kill", "f17_reps_after_kill"]


def _f17_counts(out):
    return (sum(r["pass"] for r in out["routes"].values()), sum(r["pass"] for r in out["semantics"].values()),
            sum(r["pass"] for r in out["work"].values()))


def test_f17_routes_shape_and_order():
    j = _journeys()
    assert len(j.F17_ROUTES) == 3
    assert {r[3] for r in j.F17_ROUTES} == {None} and {r[1] for r in j.F17_ROUTES} == {"GET"}
    assert [name for _r, name, _f in j.F17_SEMANTICS] == _F17_SEMANTICS
    assert [row[0] for row in j.F17_WORK] == _F17_WORK
    out = j.j_f17_routes(_FakeClient())
    assert out["route_count"] == 3 and out["failed_routes"] == [] and out["semantic_failed"] == [] and out["work_failed"] == []
    assert _f17_counts(out) == (3, 11, 8)
    rc, full = _run_main_full({})
    assert rc == 0 and full["pass"] is True and full["f17_routes"]["route_count"] == 3
    src = (HERE / "guest/focus6_journeys.py").read_text("utf-8")
    assert src.index('("f16_routes"') < src.index('("f17_routes"') < src.index('("canary", lambda: j_canary_write')
    from common import SCAFFOLD
    rows = payload_packager.entries(vlock=None)
    for mod in _F17_WANT:
        assert (SCAFFOLD / mod).is_file(), f"Focus 17 runtime module missing: {mod}"
        assert not payload_packager.is_test(mod), f"Focus 17 runtime module misclassified as test: {mod}"
    for dropped in _F17_TESTS:
        assert (SCAFFOLD / dropped).is_file(), f"Focus 17 test file missing: {dropped}"
        assert payload_packager.is_test(dropped), dropped
        assert "usr/lib/hexgenie/scaffold/" + dropped not in rows
    for src_only in _F17_NO_ROWS:
        assert (SCAFFOLD / src_only).is_file(), src_only
        assert not any(r.endswith(src_only) for r in rows), f"client source shipped as its own row: {src_only}"


def test_main_fails_on_any_f17_list():
    cases = [
        ("failed_routes", "f17_avatar_status", _FakeClient({"/api/f17/avatar/status": (500, {"ok": False})})),
        ("semantic_failed", "teach_paid_0", _FakeClient(f17={"/api/f17/teach/status": lambda d: d.update(paid_usd=1)})),
        ("work_failed", "f17_plot_parabola", _FakeClient(f17={"/api/f17/teach/plot": lambda d: d.update(finite_count=4)})),
    ]
    for key, name, fake in cases:
        rc, out = _run_main_full({}, fake=fake)
        assert rc == 1 and out["pass"] is False and out["failed"] == ["f17_routes"], key
        f = out["f17_routes"]
        assert f[key] == [name], key
        assert f["work_failed"] == [] or key == "work_failed", key
        if key == "failed_routes":  # a failed status also fails the semantics read from it, and nothing else
            assert f["semantic_failed"] == ["avatar_engine_glyph", "avatar_face_inference_false", "avatar_paid_0"]
        else:
            assert f["failed_routes"] == [] and f["semantic_failed" if key == "work_failed" else "work_failed"] == [], key
        assert "canary" in out


def _f17_set(*path_and_value):
    *keys, value = path_and_value

    def edit(d):
        for k in keys[:-1]:
            d = d[k]
        d[keys[-1]] = value
    return edit


# (named row, path, edit of the good body): each must fail exactly its row (r3 I21).
_F17_STRICT = [
    ("f17_detect_empty", _F17_DETECT, lambda d: d.update(model_calls=False, retained_frames=False)),
    ("f17_reps_still", _F17_REPS, _f17_set("ok", False)),
    ("f17_reps_still", _F17_REPS, _f17_set("mode", "pushup")),
    ("f17_reps_still", _F17_REPS, _f17_set("count", False)),
    ("f17_lipsync_hello", "/api/f17/avatar/lipsync", _f17_set("face_inference", 0)),
    ("f17_plot_parabola", "/api/f17/teach/plot", lambda d: d["points"].__setitem__(2, [False, False])),
    ("camera_ram_only", "/api/f17/motion/status", _f17_set("camera", "backend", "webcam")),
    ("camera_ram_only", "/api/f17/motion/status", _f17_set("camera", "kill_switch", "none")),
    ("fast_sam_blocked", "/api/f17/motion/status", _f17_set("fast_sam_3d_body", "block_reasons", ["w", "x", "y", "z"])),
    ("code_sandbox_not_run", "/api/f17/teach/status", _f17_set("code_sandbox", "reason", "a different reason")),
    ("motion_paid_0", "/api/f17/motion/status", _f17_set("paid_usd", False)),
]


def test_f17_strict_types_and_values_through_main():
    rc, good = _run_main_full({})
    assert rc == 0 and _f17_counts(good["f17_routes"]) == (3, 11, 8)
    for name, path, edit in _F17_STRICT:
        rc, out = _run_main_full({}, fake=_FakeClient(f17={path: edit}))
        f = out["f17_routes"]
        assert rc == 1 and out["failed"] == ["f17_routes"], name
        assert f["failed_routes"] == [] and f["semantic_failed"] + f["work_failed"] == [name], (name, f)


def test_f17_wrong_values_fail_through_main():
    ms, ts = "/api/f17/motion/status", "/api/f17/teach/status"
    wrong = [
        {"f17": {ms: _f17_set("gesture_tier_max", 2)}},
        {"f17": {ms: _f17_set("gesture_tier_max", True)}},
        {"f17": {ms: _f17_set("gesture_approval", "PASS")}},
        {"f17": {ms: _f17_set("face_inference", True)}},
        {"f17": {ms: _f17_set("camera", "frames_on_disk", False)}},
        {"f17": {ms: _f17_set("fast_sam_3d_body", "block_reasons", [""])}},
        {"f17": {ts: _f17_set("code_sandbox", "available", True)}},
        {"f17": {ts: _f17_set("code_sandbox", "extra", 1)}},
        {"f17": {ms: _f17_set("paid_usd", 0.5)}},
        {"f17": {_F17_DETECT: _f17_set("retained_frames", 1)}},
        {"after_kill": {_F17_DETECT: (200, copy.deepcopy(_F17_GOOD[_F17_DETECT]))}},
        {"f17": {"/api/f17/avatar/lipsync": lambda d: d["frames"][1].update(vowel="a")}},
    ]
    assert len(wrong) == 12
    for i, kw in enumerate(wrong, 1):
        rc, out = _run_main_full({}, fake=_FakeClient(**kw))
        assert rc == 1 and out["pass"] is False and out["failed"] == ["f17_routes"], i


def test_proof_journeys_parses_large_stdout_over_4000_bytes():
    import importlib.util
    import types
    had_pwd = "pwd" in sys.modules
    orig_pwd = sys.modules.get("pwd")
    if not had_pwd:
        sys.modules["pwd"] = types.ModuleType("pwd")
    try:
        spec = importlib.util.spec_from_file_location("focus6_proof_test", HERE / "guest/focus6_proof.py")
        proof = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(proof)
    finally:
        if not had_pwd:
            sys.modules.pop("pwd", None)
        elif orig_pwd is not None:
            sys.modules["pwd"] = orig_pwd
    payload = json.dumps({"pass": True, "failed": [], "padding": "x" * 6000, "canary": {"state_canary_sha256": "abc"}})
    assert len(payload) > 4000
    orig_run = proof.subprocess.run
    proof.subprocess.run = lambda *a, **k: types.SimpleNamespace(returncode=0, stdout=payload + "\n", stderr="")
    try:
        parsed = proof.journeys("full")
    finally:
        proof.subprocess.run = orig_run
    assert parsed["pass"] is True and parsed["failed"] == []
    assert parsed["canary"]["state_canary_sha256"] == "abc"


if __name__ == "__main__":  # stdlib runner (used where pytest is absent)
    import inspect
    import tempfile
    import traceback
    passed = failed = skipped = 0
    for fname, fn in list(globals().items()):
        if not fname.startswith("test_") or not callable(fn):
            continue
        if getattr(fn, "_skip", None):
            skipped += 1
            continue
        name, values = getattr(fn, "_params", (None, [None]))
        for v in values:
            try:
                kw = {name: v} if name else {}
                if "tmp_path" in inspect.signature(fn).parameters:
                    with tempfile.TemporaryDirectory() as d:
                        fn(tmp_path=Path(d), **kw)
                else:
                    fn(**kw)
                passed += 1
            except Exception:
                failed += 1
                print("FAIL", fname, v)
                traceback.print_exc()
    print(f"{passed} passed, {failed} failed, {skipped} skipped")
    sys.exit(1 if failed else 0)


# Independent minimal guest replies. The live route path is also exercised in the real Debian guest.
_F18_SAMPLES = {
    "brand": {"foreground": "#ffffff"}, "video": {"duration_ms": 6000}, "audio": {"gain_db": 4.0},
    "game": {"playtest": {"reachable": True, "collision_invariants_ok": True, "softlock_detected": False}},
    "tutor": {"verified": True}, "research": {"offset": 29}, "executive": {"finish": "10:05"},
    "bookkeeping": {"expected_cents": 11265}, "data": {"flagged_rows": [6]}, "marketing": {"published": False},
    "project": {"days": 6}, "software": {"executed": False}, "it": {"backup_verified": True},
    "cad": {"volume_mm3": 7200.0}, "legal": {"change_days": 15}, "health": {"topic": "symptoms"},
}


def _f18_response(method, path, body):
    if method == "GET" and path == "/api/f18/professions":
        return 200, dict(ok=True, pack="professions", modes=["do", "show", "teach"],
                         studios=[dict(id=key, fields=[]) for key in _F18_SAMPLES])
    assert method == "POST" and path == "/api/f18/professions/run"
    key, mode = body["studio"], body["mode"]
    if mode == "do":
        return 400, {"detail": "out_of_lane"}
    private = key in ("research", "executive", "bookkeeping", "data", "it", "legal", "health")
    artifact = copy.deepcopy(_F18_SAMPLES[key])
    if mode == "show":
        artifact = dict(quote="gold", offset=6, length=4, sha256=sha256_bytes("caf\u00e9 gold".encode()))
    return 200, dict(ok=True, studio=key, mode=mode, privacy="P0" if private else "P1", local_only=True,
                     tier=1, paid_usd=0, checks=["ok"], steps=["a", "b"], effects=[], artifact=artifact,
                     lesson=None if mode == "show" else {"question": "q", "answer": "a"})


def test_professions_guest_proof_rejects_false_success():
    j = _journeys()
    good = j.j_f18_routes(_FakeClient())
    assert len(good["routes"]) == 2 and len(good["semantics"]) == 2 and len(good["work"]) == 19
    assert not (good["failed_routes"] or good["semantic_failed"] or good["work_failed"])

    class Tampered(_FakeClient):
        def call(self, method, path, body=None, accept="application/json"):
            status, result = super().call(method, path, body, accept)
            if path == j.F18_RUN:
                if body["mode"] == "show":
                    result["artifact"]["offset"] = 5
                if body["mode"] == "teach":
                    result["effects"] = ["sent"]
                if body["mode"] == "do":
                    return 200, {"ok": True}
            return status, result

    rc, out = _run_main_full({}, fake=Tampered())
    assert rc == 1 and out["failed"] == ["f18_routes"]
    assert out["f18_routes"]["semantic_failed"] == ["citation"]
    assert len(out["f18_routes"]["work_failed"]) == 19
    assert "canary" in out


def test_payload_carries_no_home_room_art():
    """Focus 21 W1A: the optional Home Room art (spatial/ images and GLBs) never reaches the image payload."""
    import base64
    import hashlib
    from common import UNIFIED
    spatial = "scaffold/interface/genesis/spatial/"
    art = {p for p in payload_packager.git(UNIFIED, "ls-tree", "-r", "--name-only", "HEAD").decode().splitlines()
           if p.startswith(spatial) and p.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".glb", ".gltf"))}
    # Pantheon god art expanded spatial/ beyond the initial 21 files; lines below still assert ZERO art ships.
    assert len(art) >= 21
    blobs = {p: payload_packager.git(UNIFIED, "show", "HEAD:" + p) for p in art}
    art_sha = {hashlib.sha256(b).hexdigest() for b in blobs.values()}
    rows = payload_packager.entries(vlock=None)
    # Owner decision 22 Dec: the kiosk shows the Home Room with placeholder art, so the ONE room build ships as
    # HomeRoom.html. Nothing else changes: no spatial sources, no loose image or GLB, no flat-page copy of the art.
    assert not [p for p in rows if "/spatial/" in p or p.endswith(("Pantheon.local.html", ".glb"))]
    assert "usr/lib/hexgenie/interface/genesis/Pantheon.local.html" not in rows
    assert not art_sha & {hashlib.sha256(blob).hexdigest() for blob, _ in rows.values()}

    def embeds(hay, b):  # same windows as genesis/desk-art.test.mjs found(): base64 of the file, or raw bytes
        b64 = base64.b64encode(b)
        return any(b64[at // 3 * 4:at // 3 * 4 + 128] in hay or (len(b) > 64 and b[at:at + 64] in hay)
                   for at in (0, len(b) // 6 * 3, max(0, (len(b) - 96) // 3 * 3)))
    # Grok W1A I1: the shipped desk HTML (and every other text member) carries no embedded copy either.
    text = [blob for p, (blob, _) in rows.items()
            if p.endswith((".html", ".mjs", ".js", ".css", ".json", ".svg")) and p != common.ROOM_INSTALL]
    assert "usr/lib/hexgenie/interface/genesis/HexGenieOS.html" in rows and common.ROOM_INSTALL in rows
    assert not [p for p, b in blobs.items() if any(embeds(t, b) for t in text)]
    one = next(iter(blobs.values()))
    assert embeds(b"<img src='data:x;base64," + base64.b64encode(one) + b"'>", one)  # control: detector works


# ---- Focus 21 H1b kiosk room: the kiosk page is the pinned Home Room build ----------------------------------

def test_room_is_shipped_only_if_it_matches_the_pin(tmp_path):
    blob = b"<!doctype html><title>room</title>"
    room, pin = _room_fixture(tmp_path, blob)
    room.unlink()
    with pytest.raises(ValueError, match="missing"):
        payload_packager.room_html(room, pin)  # no local build at all
    room.write_bytes(blob + b"x")  # a stale local file: same name, different bytes
    with pytest.raises(ValueError, match="stale"):
        payload_packager.room_html(room, pin)
    room.write_bytes(blob[::-1])  # same size, different content
    with pytest.raises(ValueError, match="stale"):
        payload_packager.room_html(room, pin)
    room.write_bytes(blob)
    assert payload_packager.room_html(room, pin) == blob
    rows = payload_packager.entries(vlock=None, room=room, room_pin=pin)
    assert rows[common.ROOM_INSTALL] == (blob, "genesis-room")
    assert rows["usr/lib/hexgenie/interface/genesis/HexGenieOS.html"][1] == "genesis"  # the flat page still ships


def test_isolated_build_slot():
    baseline = common.build_paths("")
    assert baseline[0].name == "hx-focus19-work" and baseline[1] == common.RUNTIME
    work, reports = common.build_paths("proof-a12")
    assert work.parent == baseline[0].parent and work != baseline[0]
    assert reports == common.RUNTIME / "proofs" / "proof-a12"
    for bad in ("..", "x/../proof", "D:/owner", " slot", "x" * 100, "a\\b", "job,extra"):
        try:
            common.build_paths(bad)
        except ValueError:
            continue
        raise AssertionError("A directory escape was accepted")


def test_partial_sculta_staging_refused():
    pack = payload_packager
    for missing in (pack.SCULTA_PIN, pack.SCULTA_CLI, pack.SCULTA_NOTICE):
        files = {p: b"partial" for p in (pack.SCULTA_PIN, pack.SCULTA_CLI, pack.SCULTA_NOTICE) if p != missing}
        try:
            pack.checked_engines(files)
        except ValueError as exc:
            assert "incomplete Sculta" in str(exc)
        else:
            raise AssertionError("An incomplete Sculta image was accepted")


@pytest.mark.skipif(not (HERE.parents[1] / "scaffold/interface/genesis/Pantheon.local.html").exists(),
                    reason="Pantheon.local.html not built (node build.mjs --spatial)")
def test_real_room_build_matches_its_pin():
    g = HERE.parents[1] / "scaffold/interface/genesis"
    pin = json.loads((g / "spatial/kiosk-room.pin.json").read_text("utf-8"))
    blob = payload_packager.room_html(g / "Pantheon.local.html", g / "spatial/kiosk-room.pin.json")
    assert len(blob) == pin["bytes"] and sha256_bytes(blob) == pin["sha256"]
    assert b'<meta name="hg-coordinator"' not in blob and b"Home Room" in blob
    assert {"main.mjs", "spatial/room.mjs", "spatial/entry.mjs", "build.mjs", "shell.html", "spatial/room.css"} <= set(pin["inputs"])


def test_room_build_from_older_sources_is_refused(tmp_path):
    room, pin = _room_fixture(tmp_path, b"<!doctype html><title>room</title>", source=b"one\ntwo\n")
    (tmp_path / "main.mjs").write_bytes(b"one\r\ntwo\r\n")  # a CRLF checkout of the same source
    assert payload_packager.room_html(room, pin)
    (tmp_path / "main.mjs").write_bytes(b"one\nchanged\n")  # the pin still matches the old HTML
    with pytest.raises(ValueError, match="source main.mjs changed"):
        payload_packager.room_html(room, pin)
    (tmp_path / "main.mjs").write_bytes(b"one\ntwo\n")
    (tmp_path / "shapes").mkdir()
    (tmp_path / "shapes/new.json").write_text("{}", "utf-8")
    with pytest.raises(ValueError, match="new source shapes/new.json"):
        payload_packager.room_html(room, pin)
    (tmp_path / "shapes/new.json").unlink()
    (tmp_path / "main.mjs").unlink()
    with pytest.raises(ValueError, match="source main.mjs"):
        payload_packager.room_html(room, pin)


@pytest.mark.parametrize("bad", ['{', '[]', '{}', '{"file":"x","bytes":"3","sha256":"%s","inputs":{"a":"%s"}}',
                                 '{"file":"x","bytes":3,"sha256":"short","inputs":{"a":"%s"}}',
                                 '{"file":"x","bytes":3,"sha256":"%s","inputs":{}}', '{"bytes":3,"sha256":"%s"}'])
def test_damaged_pin_is_a_message_not_a_keyerror(tmp_path, bad):
    room, pin = _room_fixture(tmp_path, b"abc")
    pin.write_text(bad.replace("%s", "a" * 64), "utf-8")
    with pytest.raises(ValueError, match="pin"):
        payload_packager.room_html(room, pin)


def test_image_audit_refuses_a_room_that_is_not_the_pinned_build(tmp_path):
    blob = b"<!doctype html><title>room</title>"
    _room, pin = _room_fixture(tmp_path, blob)
    key = common.ROOM_INSTALL
    assert image_audit.room_matches_pin({key: blob}, pin) is True
    assert image_audit.room_matches_pin({key: blob[::-1]}, pin) is False
    assert image_audit.room_matches_pin({key: blob + b"x"}, pin) is False
    assert image_audit.room_matches_pin({}, pin) is False


def test_kiosk_loads_the_room_and_the_coordinator_still_serves_the_flat_page():
    libexec = OV / "usr/libexec/hexgenie"
    kiosk = (libexec / "hexgenie-kiosk.py").read_text("utf-8")
    contract = (libexec / "kiosk_contract.py").read_text("utf-8")
    assert 'HTML = "/usr/lib/hexgenie/interface/genesis/HomeRoom.html"' in kiosk
    assert 'COMMITTED_URI = "file:///usr/lib/hexgenie/interface/genesis/HomeRoom.html"' in contract
    # the flat page is only the fallback (test_kiosk_fallback.py), never the start page
    assert "HexGenieOS.html" not in contract.split("COMMITTED_URI = ")[1].splitlines()[0]
    assert "session = DocumentSession(URI)" in kiosk and "KioskLifecycle(session, URI," in kiosk
    assert common.ROOM_INSTALL == "usr/lib/hexgenie/interface/genesis/HomeRoom.html"
    assert "--html /usr/lib/hexgenie/interface/genesis/HexGenieOS.html" in (OV / "etc/systemd/system/hexgenie-coordinator.service").read_text("utf-8")
    # console messages reach the journal only when the proof overlay is present
    assert "enable_write_console_messages_to_stdout=test_overlay_present()" in kiosk


def test_webgl_off_op_exists_only_behind_the_proof_gate_socket():
    kiosk = (OV / "usr/libexec/hexgenie/hexgenie-kiosk.py").read_text("utf-8")
    ipc = (OV / "usr/libexec/hexgenie/kiosk_gate_ipc.py").read_text("utf-8")
    assert 'if op == "webgl":' in kiosk and kiosk.index('if op == "webgl":') > kiosk.index("def on_gate(req):")
    assert "if not test_overlay_present():\n        return None" in ipc      # no overlay, no socket, so no such op
    assert "NO_WEBGL_JS" in kiosk and "/webgl/i.test" in kiosk
