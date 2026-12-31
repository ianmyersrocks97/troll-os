"""Bounded Charter Invariant Checker & Lean 4 Spec Sketch Exporter (Phase 4 #40 FoldSim/Lean 4).

Checks key discrete Charter safety scenarios across `MacroPadDeck`, `LanVoiceSatelliteHub`,
`SiteApprovalCardStore`, and `ecosystem.factory.render_nftables_update` (both negative
refusals AND positive permitted cases so vacuous deny-all bugs cannot slip through), and
exports a standalone Lean 4 spec sketch (`by decide`) for future formal compilation.
"""
from __future__ import annotations

import itertools
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"


@dataclass(frozen=True)
class InvariantResult:
    name: str
    passed: bool
    states_checked: int
    counterexample: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _check_a9_and_voice_stop() -> tuple[InvariantResult, InvariantResult]:
    """Check MacroPadDeck AND LanVoiceSatelliteHub A9 escalation, positive T2 allow, and punctuated voice-STOP."""
    from scaffold.coordinator.macropad_deck import MacroButton, MacroPadDeck
    from scaffold.voice.lan_satellite import LanVoiceSatelliteHub

    deck = MacroPadDeck(pairing_secret="formal-check-secret-1234")
    deck.register_button(MacroButton("btn_t2", "T2 Action", "do_t2", risk_tier=2))
    deck.register_handler("latch_stop", lambda b, e: {"stopped": True})
    deck.register_handler("do_t2", lambda b, e: {"ran": True})

    hub = LanVoiceSatelliteHub()
    hub.pair_satellite(
        satellite_id="dot-formal",
        room_label="Formal Room",
        secret="formal-satellite-secret-99",
        allowed_peer_ip="192.168.1.90",
        default_desk="omni_terminal",
    )

    a9_states = 0
    a9_ce = None
    stop_states = 0
    stop_ce = None

    # 1. MacroPadDeck matrix: voice never runs T2; keyboard+confirmed+not-stopped MUST succeed (non-vacuous!)
    for mode, stopped, t2_conf in itertools.product(
        ("touch", "pointer", "keyboard", "voice"), (False, True), (False, True)
    ):
        a9_states += 1
        res_t2 = deck.press(
            "btn_t2",
            token="formal-check-secret-1234",
            input_mode=mode,
            stopped=stopped,
            t2_confirmed=t2_conf,
        )
        expected_ok = (mode != "voice") and (not stopped) and t2_conf
        if bool(res_t2["ok"]) != expected_ok:
            a9_ce = {"component": "macropad", "mode": mode, "stopped": stopped, "t2_conf": t2_conf, "expected": expected_ok, "res": res_t2}

        stop_states += 1
        res_stop = deck.press(
            "btn_stop",
            token="formal-check-secret-1234",
            input_mode=mode,
            stopped=stopped,
            t2_confirmed=t2_conf,
        )
        if not res_stop["ok"]:
            stop_ce = {"component": "macropad", "mode": mode, "stopped": stopped, "res": res_stop}

    # 2. LanVoiceSatelliteHub matrix: punctuated STOP phrases x stopped; T2/T3 MUST escalate; T0/T1 allowed when not stopped
    for phrase, stopped in itertools.product(
        ("Stop.", "STOP!", "halt!", "emergency stop.", "please stop", "Trollie, stop.", "freeze"),
        (False, True),
    ):
        stop_states += 1
        res = hub.route_transcript(satellite_id="dot-formal", transcript=phrase, risk_tier=0, stopped=stopped)
        if not res["ok"] or res.get("action") != "latch_stop":
            stop_ce = {"component": "lan_satellite", "phrase": phrase, "stopped": stopped, "res": res}

    for tier, stopped in itertools.product((0, 1, 2, 3), (False, True)):
        a9_states += 1
        res = hub.route_transcript(satellite_id="dot-formal", transcript="check calendar", risk_tier=tier, stopped=stopped)
        if stopped:
            if res["ok"] or res.get("status") != 423:
                a9_ce = {"component": "lan_satellite", "tier": tier, "stopped": True, "res": res}
        elif tier >= 2:
            if res["ok"] or res.get("verdict") != "ESCALATE":
                a9_ce = {"component": "lan_satellite", "tier": tier, "stopped": False, "res": res}
        else:
            if not res["ok"] or res.get("action") != "dispatch_intent":
                a9_ce = {"component": "lan_satellite", "tier": tier, "stopped": False, "res": res}

    return (
        InvariantResult("A9_voice_never_confirms_T2", a9_ce is None, a9_states, a9_ce),
        InvariantResult("Charter_voice_always_triggers_STOP", stop_ce is None, stop_states, stop_ce),
    )


def _check_p0_egress_never_carded() -> InvariantResult:
    from scaffold.harmonia.approval_cards import SiteApprovalCardStore

    store = SiteApprovalCardStore()
    states = 0
    ce = None
    for dc, host in itertools.product(
        ("P0", "", "private", "P0-journal", "P1", "P2"),
        ("api.github.com", "169.254.169.254", "127.1", "0x7f.1", "*.github.com"),
    ):
        states += 1
        allowed_expected = dc in ("P1", "P2") and host == "api.github.com"
        try:
            store.issue(site_host=host, verb="GET", purpose="formal", data_class=dc)
            got_allowed = True
        except (ValueError, PermissionError):
            got_allowed = False
        if got_allowed != allowed_expected:
            ce = {"data_class": dc, "host": host, "expected": allowed_expected, "got": got_allowed}
            break
    return InvariantResult("P0_and_bad_hosts_never_receive_approval_cards", ce is None, states, ce)


def _check_offline_switch_flushes_eco_sets() -> InvariantResult:
    import sys
    real_os = Path(__file__).resolve().parents[2] / "os-image" / "debian13_desktop" / "real_os"
    if str(real_os) not in sys.path:
        sys.path.insert(0, str(real_os))
    from ecosystem.factory import render_nftables_update

    states = 0
    ce = None
    for lan, dns, wg in itertools.product((False, True), (False, True), (False, True)):
        states += 1
        rules = render_nftables_update(online=False, enable_lan_https=lan, enable_dns_redirect=dns, enable_wireguard=wg)
        if "add element" in rules or "flush set inet troll_firewall eco_tcp" not in rules or "flush set inet troll_firewall eco_udp" not in rules:
            ce = {"lan": lan, "dns": dns, "wg": wg, "rules": rules}
            break
    return InvariantResult("Offline_switch_always_flushes_eco_firewall_sets", ce is None, states, ce)


def verify_all_charter_invariants() -> dict[str, Any]:
    """Run bounded Charter invariant checks across MacroPad, LAN Satellite, Approval Cards, and Firewall."""
    a9, vstop = _check_a9_and_voice_stop()
    p0 = _check_p0_egress_never_carded()
    offline = _check_offline_switch_flushes_eco_sets()
    results = [a9, vstop, p0, offline]
    all_ok = all(r.passed for r in results)
    return {
        "ok": all_ok,
        "total_invariants": len(results),
        "total_states_checked": sum(r.states_checked for r in results),
        "lean_cli_installed": shutil.which("lean") is not None,
        "results": [r.to_dict() for r in results],
    }


def export_lean4_spec() -> str:
    """Emit a standalone Lean 4 specification sketch (not linked to Python runtime; requires `lean` to compile)."""
    return """-- Troll OS / HIVE Charter Core Formal Invariants — Standalone Lean 4 Spec Sketch
-- Generated by scaffold/evals/formal_invariants.py (compile with `lean` when installed)

namespace TrollOS.Charter

inductive InputMode where
  | keyboard | pointer | touch | voice
  deriving DecidableEq, Repr

inductive DataClass where
  | P0 | P1 | P2
  deriving DecidableEq, Repr

inductive SliceKind where
  | trollEcosystem | trollAiEco
  deriving DecidableEq, Repr

def a9PermitsT2 (m : InputMode) : Bool :=
  match m with
  | .voice => false
  | _ => true

def canTriggerStop (_m : InputMode) : Bool := true

def egressPermitted (dc : DataClass) (offline : Bool) : Bool :=
  if offline then false else
  match dc with
  | .P0 => false
  | .P1 | .P2 => true

def killedByStop (s : SliceKind) : Bool :=
  match s with
  | .trollAiEco => true
  | .trollEcosystem => false

theorem a9_voice_never_confirms_t2 : a9PermitsT2 .voice = false := by decide

theorem voice_always_triggers_stop : canTriggerStop .voice = true := by decide

theorem p0_never_egresses (offline : Bool) : egressPermitted .P0 offline = false := by
  cases offline <;> decide

theorem offline_blocks_all_egress (dc : DataClass) : egressPermitted dc true = false := by
  cases dc <;> decide

theorem home_assistant_core_slice_survives_stop : killedByStop .trollEcosystem = false := by decide

theorem ai_eco_slice_killed_by_stop : killedByStop .trollAiEco = true := by decide

end TrollOS.Charter
"""
