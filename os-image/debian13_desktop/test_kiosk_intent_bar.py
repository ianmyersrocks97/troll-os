"""Tests for COMP-11 Sway $mod+space Intent Bar focus helper & kiosk read-only contract.

Note: Headless KVM VM real keystroke delivery is NOT_RUN; these tests verify the compositor config,
helper script safety (no nft/nmcli/NetworkManager), and read-only kiosk contract gating.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
OVERLAY = HERE / "rootfs_overlay"


def _load_contract():
    path = OVERLAY / "usr" / "libexec" / "hexgenie" / "kiosk_contract.py"
    spec = importlib.util.spec_from_file_location("kiosk_contract_comp11", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_sway_binds_mod_space_and_preserves_stop_and_reload():
    cfg = (OVERLAY / "etc" / "hexgenie" / "sway" / "config").read_text(encoding="utf-8")
    assert "bindsym --locked --inhibited $mod+Escape exec /usr/libexec/hexgenie/hardware-stop.sh" in cfg
    assert "bindsym --locked --inhibited XF86Stop exec /usr/libexec/hexgenie/hardware-stop.sh" in cfg
    assert "bindsym --locked --inhibited $mod+z exec /usr/libexec/hexgenie/kiosk-reload.sh" in cfg
    assert "bindsym --locked --inhibited $mod+space exec /usr/libexec/hexgenie/kiosk-focus-intent.sh" in cfg


def test_focus_intent_helper_never_calls_nft_or_network_manager():
    helper = (OVERLAY / "usr" / "libexec" / "hexgenie" / "kiosk-focus-intent.sh").read_text(encoding="utf-8")
    assert helper.startswith("#!/bin/sh")
    assert "/run/hexgenie" in helper
    assert "kiosk-focus-intent" in helper
    assert "mktemp" in helper and 'mv -f "$tmp" "$flag"' in helper
    assert '[ ! -L "$dir" ]' in helper
    assert '> "$flag"' not in helper
    low = helper.lower()
    for forbidden in ("nft", "nmcli", "networkmanager", "systemctl", "sudo"):
        assert forbidden not in low


def test_kiosk_host_checks_lexists_islink_and_dispatches_only_on_remove():
    kiosk_src = (OVERLAY / "usr" / "libexec" / "hexgenie" / "hexgenie-kiosk.py").read_text(encoding="utf-8")
    assert "os.path.lexists(INTENT_FOCUS_FLAG)" in kiosk_src
    assert "is_link = os.path.islink(INTENT_FOCUS_FLAG)" in kiosk_src
    assert "if not is_link:" in kiosk_src
    assert "else:" in kiosk_src


def test_kiosk_contract_allows_comp_reads_and_refuses_comp_effects():
    kc = _load_contract()
    assert kc.INTENT_FOCUS_FLAG == "/run/hexgenie/kiosk-focus-intent"
    assert "hg-focus-intent" in kc.FOCUS_INTENT_JS_BODY
    for p in ("/api/comp/profiles/status", "/api/comp/apps", "/api/comp/models/packs", "/api/comp/folders"):
        assert p in kc.READ_GET_EXACT
    for p in ("/api/comp/intent/plan", "/api/comp/intent/confirm", "/api/comp/profiles/switch", "/api/comp/apps/open"):
        assert p not in kc.READ_GET_EXACT
