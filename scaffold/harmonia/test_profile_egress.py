"""Rank 1 / 5.1: active-profile boundaries on check_egress (stricter wins, backward compatible)."""
from __future__ import annotations

import pytest

from scaffold.harmonia.egress import check_egress


def _hook(_rec):  # satisfies the remote-P1 provenance requirement
    return None


def _remote(data_class, *, route_max="P1", profile=None):
    return check_egress(
        "r", data_class, is_local=False, route_max_class=route_max, opted_in_p1=True,
        provenance_hook=_hook, profile_boundaries=profile,
    )


def test_none_and_empty_profile_are_backward_compatible():
    assert _remote("P1") == "P1"
    assert _remote("P1", profile={}) == "P1"
    assert _remote("P2", profile=None) == "P2"


def test_profile_p0_blocks_all_remote_classes():
    for dc in ("P0", "P1", "P2"):
        with pytest.raises(PermissionError, match="Rank 1 / 5.1: active profile boundary caps egress at P0"):
            _remote(dc, profile={"data_class_max": "P0"})


def test_profile_p2_blocks_p1_but_allows_p2():
    with pytest.raises(PermissionError, match="caps egress at P2"):
        _remote("P1", profile={"data_class_max": "P2"})
    assert _remote("P2", profile={"data_class_max": "P2"}) == "P2"


def test_profile_p1_allows_p1_and_p2():
    assert _remote("P1", profile={"data_class_max": "P1"}) == "P1"
    assert _remote("P2", profile={"data_class_max": "P1"}) == "P2"


def test_permissive_profile_never_weakens_stricter_route_cap():
    # route capped at P2 (P2 only); a P1 profile must not let P1 through
    with pytest.raises(PermissionError, match="remote P1 egress requires route_max_class"):
        _remote("P1", route_max="P2", profile={"data_class_max": "P1"})
    # route capped at P0; a P1 profile must not let P2 through
    with pytest.raises(PermissionError, match="data_class_max=P0"):
        _remote("P2", route_max="P0", profile={"data_class_max": "P1"})


def test_stricter_profile_wins_over_permissive_route():
    with pytest.raises(PermissionError, match="Rank 1 / 5.1"):
        _remote("P1", route_max="P1", profile={"data_class_max": "P2"})


def test_allow_remote_false_blocks_every_remote_route_but_not_local():
    for dc in ("P1", "P2"):
        with pytest.raises(PermissionError, match="Rank 1 / 5.1: active profile boundary allow_remote=False"):
            _remote(dc, profile={"allow_remote": False})
    assert check_egress("loc", "P0", is_local=True, profile_boundaries={"allow_remote": False, "data_class_max": "P0"}) == "P0"


def test_allow_remote_true_or_missing_does_not_block():
    assert _remote("P2", profile={"allow_remote": True}) == "P2"
    assert _remote("P2", profile={"data_class_max": "P2"}) == "P2"


def test_invalid_profile_cap_fails_closed():
    with pytest.raises(ValueError):
        _remote("P2", profile={"data_class_max": "P9"})


def test_child_profile_default_blocks_all_remote_egress(tmp_path):
    from scaffold.stage6 import ProfileManager

    pm = ProfileManager(tmp_path / "st")
    try:
        cid = pm.create_profile("Kid", "child")
        bounds = pm.get_profile(cid)["boundaries"]
        assert bounds["allow_remote"] is False and bounds["data_class_max"] == "P1"
        for dc in ("P1", "P2"):
            with pytest.raises(PermissionError, match="allow_remote=False"):
                _remote(dc, profile=bounds)
        assert check_egress("loc", "P0", is_local=True, profile_boundaries=bounds) == "P0"
    finally:
        pm.close()
