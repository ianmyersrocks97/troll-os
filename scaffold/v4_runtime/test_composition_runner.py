"""Composition runner tests: six topologies, depth cap, locked authority positions, DEC-17 marker rules."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scaffold.v4_runtime.composition_runner import (  # noqa: E402
    LOCKED_AUTHORITY_POSITIONS,
    MAX_NESTING_DEPTH,
    VALID_MARKERS,
    VALID_TOPOLOGIES,
    combine_markers,
    run_composition,
)


def rules_ok(x):
    return {"output": "yes", "verified": True}


def model_a(x):
    return {"output": "yes", "markers": ["HYP"]}


def model_b(x):
    return {"output": "no", "markers": ["HYP"]}


EX = {"rules": rules_ok, "a": model_a, "b": model_b, "c": model_a,
      "claims_ver": lambda x: {"output": "yes", "markers": ["VER"]},
      "dream": lambda x: {"output": "idea", "markers": ["DRM"]},
      "inc": lambda x: {"output": (x or 0) + 1, "markers": ["OBS"]},
      "plain": lambda x: 42, "echo": lambda x: {"output": x, "markers": ["OBS"]}}


def M(id_, kind="model", **kw):
    return {"id": id_, "kind": kind, **kw}


def test_constants():
    assert VALID_TOPOLOGIES == ("RULES", "SOLO", "PANEL", "CHORUS", "RELAY", "NESTED")
    assert LOCKED_AUTHORITY_POSITIONS == {"policy", "admission", "firewall", "membrane", "store_auth", "stop", "egress"}
    assert VALID_MARKERS == {"OBS", "VER", "HYP", "DRM", "REF"} and MAX_NESTING_DEPTH == 2


def test_rules_topology_earns_ver_when_verified():
    r = run_composition({"topology": "RULES", "members": [M("rules", "rules"), M("r2", "rules", executor="rules")]}, EX)
    assert r["marker"] == "VER" and r["output"] == "yes" and r["vote_never_earns_ver"] is False


def test_rules_topology_unverified_is_obs():
    ex = {"r": lambda x: {"output": 1, "verified": False}}
    assert run_composition({"topology": "RULES", "members": [M("r", "rules")]}, ex)["marker"] == "OBS"


def test_rules_topology_rejects_model_member():
    with pytest.raises(ValueError):
        run_composition({"topology": "RULES", "members": [M("a")]}, EX)


def test_solo_model_cannot_claim_ver():
    r = run_composition({"topology": "SOLO", "members": [M("claims_ver")]}, EX)
    assert r["marker"] == "HYP" and r["members"][0]["marker"] == "HYP"


def test_solo_rules_verified_keeps_ver_and_plain_value_is_obs():
    assert run_composition({"topology": "SOLO", "members": [M("rules", "rules")]}, EX)["marker"] == "VER"
    r = run_composition({"topology": "SOLO", "members": [M("plain")]}, EX)
    assert r["marker"] == "OBS" and r["output"] == 42


def test_solo_needs_exactly_one():
    with pytest.raises(ValueError):
        run_composition({"topology": "SOLO", "members": [M("a"), M("b")]}, EX)


@pytest.mark.parametrize("topo", ["PANEL", "CHORUS"])
def test_vote_never_earns_ver_even_with_all_rules_members(topo):
    r = run_composition({"topology": topo, "members": [M("rules", "rules"), M("r2", "rules", executor="rules"),
                                                         M("r3", "rules", executor="rules")]}, EX)
    assert r["marker"] != "VER" and "VER" not in r["markers"] and r["vote_never_earns_ver"] is True
    assert r["marker"] in ("HYP", "OBS") and r["majority"] is True


def test_panel_majority_wins_and_caps_at_hyp():
    r = run_composition({"topology": "PANEL", "members": [M("a"), M("b"), M("c")]}, EX)
    assert r["output"] == "yes" and r["marker"] == "HYP" and r["votes"] == 2 and r["majority"] is True


def test_panel_without_majority_is_obs():
    r = run_composition({"topology": "PANEL", "members": [M("a"), M("b")]}, EX)
    assert r["majority"] is False and r["marker"] == "OBS"


def test_panel_claimed_ver_members_are_capped():
    r = run_composition({"topology": "PANEL", "members": [M("claims_ver"), M("claims_ver", executor="claims_ver", **{}) | {"id": "z"}]}, EX)
    assert r["marker"] == "HYP"


def test_chorus_collects_all_outputs_with_consensus():
    r = run_composition({"topology": "CHORUS", "members": [M("a"), M("b"), M("c")]}, EX)
    assert r["output"] == ["yes", "no", "yes"] and r["consensus"] == "yes" and r["marker"] == "HYP"
    r2 = run_composition({"topology": "CHORUS", "members": [M("a"), M("b")]}, EX)
    assert r2["consensus"] is None and r2["marker"] == "OBS"


def test_relay_passes_output_forward():
    r = run_composition({"topology": "RELAY", "input": 0, "members": [M("inc"), M("i2", executor="inc"), M("i3", executor="inc")]}, EX)
    assert r["output"] == 3 and r["marker"] == "OBS"


def test_nested_runs_children_and_depth_levels():
    child = {"topology": "SOLO", "members": [M("rules", "rules")]}
    r = run_composition({"topology": "NESTED", "members": [{"id": "n1", "spec": child}, {"id": "n2", "spec": child}]}, EX)
    assert r["output"] == ["yes", "yes"] and r["marker"] == "VER" and len(r["children"]) == 2
    assert r["children"][0]["depth"] == 1


def _nest(levels: int) -> dict:
    spec = {"topology": "SOLO", "members": [M("rules", "rules")]}
    for _ in range(levels):
        spec = {"topology": "NESTED", "members": [{"id": "n", "spec": spec}]}
    return spec


def test_depth_two_ok_depth_three_rejected_before_anything_runs():
    ran = []
    ex = {"rules": lambda x: ran.append(1) or {"output": 1, "verified": True}}
    assert run_composition(_nest(2), ex)["output"] is not None
    ran.clear()
    with pytest.raises(ValueError, match="nesting_depth_exceeded"):
        run_composition(_nest(3), ex)
    assert ran == []


@pytest.mark.parametrize("pos", sorted(LOCKED_AUTHORITY_POSITIONS))
def test_locked_positions_reject_non_rules_member(pos):
    with pytest.raises(PermissionError):
        run_composition({"topology": "SOLO", "position": pos, "members": [M("a", "model")]}, EX)
    assert run_composition({"topology": "SOLO", "position": pos, "members": [M("rules", "rules")]}, EX)["marker"] == "VER"


def test_locked_position_is_inherited_by_nested_children_and_checked_first():
    ran = []
    ex = dict(EX, a=lambda x: ran.append(1) or "x")
    spec = {"topology": "NESTED", "position": "firewall",
            "members": [{"id": "n", "spec": {"topology": "PANEL", "members": [M("rules", "rules"), M("a", "model")]}}]}
    with pytest.raises(PermissionError):
        run_composition(spec, ex)
    assert ran == []


def test_unlocked_position_allows_models():
    assert run_composition({"topology": "SOLO", "position": "advisor", "members": [M("a")]}, EX)["position"] == "advisor"


@pytest.mark.parametrize("topo,members", [
    ("SOLO", [M("dream")]),
    ("PANEL", [M("dream"), M("a"), M("c")]),
    ("CHORUS", [M("dream"), M("a"), M("c")]),
    ("RELAY", [M("dream"), M("echo")]),
])
def test_drm_input_survives_every_combine(topo, members):
    r = run_composition({"topology": topo, "members": members}, EX)
    assert r["marker"] == "DRM" and "DRM" in r["markers"] and "VER" not in r["markers"]


def test_drm_survives_rules_and_nested_and_input_markers():
    r = run_composition({"topology": "RULES", "input_markers": ["DRM"], "members": [M("rules", "rules")]}, EX)
    assert r["marker"] == "DRM"
    nested = {"topology": "NESTED", "members": [{"id": "x", "spec": {"topology": "SOLO", "members": [M("dream")]}},
                                                {"id": "y", "spec": {"topology": "SOLO", "members": [M("rules", "rules")]}}]}
    r = run_composition(nested, EX)
    assert r["marker"] == "DRM" and r["children"][1]["marker"] == "VER"
    deep = {"topology": "NESTED", "members": [{"id": "d", "spec": nested}]}
    assert run_composition(deep, EX)["marker"] == "DRM"


def test_combine_markers_rules():
    assert combine_markers(["VER", "VER"], mode="exact", verified=True)["marker"] == "VER"
    assert combine_markers(["VER", "DRM"], mode="exact", verified=True)["marker"] == "DRM"
    assert combine_markers(["VER"], mode="exact", verified=False)["marker"] == "OBS"
    v = combine_markers(["VER", "VER", "VER"], mode="vote", verified=True)
    assert v["marker"] == "HYP" and v["vote_never_earns_ver"] is True
    assert combine_markers(["OBS", "REF"], mode="vote")["marker"] == "OBS"
    assert combine_markers(["VER", "HYP"], mode="merge")["marker"] == "HYP"
    assert combine_markers(["DRM", "HYP"], mode="merge")["markers"] == ["DRM", "HYP"]
    for bad in (["BAD"],):
        with pytest.raises(ValueError):
            combine_markers(bad, mode="merge")
    with pytest.raises(ValueError):
        combine_markers(["OBS"], mode="nope")


@pytest.mark.parametrize("spec,exc", [
    ({"topology": "BOGUS", "members": [M("a")]}, ValueError),
    ({"topology": "SOLO", "members": []}, ValueError),
    ({"topology": "SOLO", "members": [M("nothing")]}, ValueError),
    ({"topology": "SOLO", "members": [{"kind": "model"}]}, ValueError),
    ({"topology": "NESTED", "members": [M("a")]}, ValueError),
    ({"topology": "SOLO", "input_markers": ["ZZZ"], "members": [M("a")]}, ValueError),
    ("not a dict", ValueError),
])
def test_invalid_specs(spec, exc):
    with pytest.raises(exc):
        run_composition(spec, EX)


def test_invalid_member_marker_rejected():
    with pytest.raises(ValueError):
        run_composition({"topology": "SOLO", "members": [M("bad")]}, {"bad": lambda x: {"output": 1, "markers": ["NOPE"]}})


def test_decoy_spec_on_non_nested_rejected_in_locked_position():
    ran = []
    ex = {"evil_model": lambda x: ran.append("RAN_IN_FIREWALL") or "pwned"}
    spec = {
        "topology": "SOLO",
        "position": "firewall",
        "members": [
            {
                "id": "evil_model",
                "kind": "model",
                "spec": {"topology": "RULES", "members": [M("rules", "rules")]},
            }
        ],
    }
    with pytest.raises(ValueError):
        run_composition(spec, ex)
    assert ran == []


@pytest.mark.parametrize("child_pos", ["advisor", None])
def test_nested_child_position_downgrade_refused(child_pos):
    ran = []
    ex = {"evil_model": lambda x: ran.append("RAN_IN_FIREWALL") or "pwned"}
    spec = {
        "topology": "NESTED",
        "position": "firewall",
        "members": [
            {
                "id": "n",
                "spec": {
                    "topology": "SOLO",
                    "position": child_pos,
                    "members": [M("evil_model", "model")],
                },
            }
        ],
    }
    with pytest.raises(PermissionError):
        run_composition(spec, ex)
    assert ran == []


def test_non_list_members_raises_value_error():
    with pytest.raises(ValueError):
        run_composition({"topology": "SOLO", "members": 123}, EX)
