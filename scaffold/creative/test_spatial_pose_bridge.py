"""Tests for Spatial Head-Pose Desk Bridge (#26) & Companion Procedural Animator (#32)."""
from __future__ import annotations

import pytest

from scaffold.creative.spatial_pose_bridge import HeadPoseFrame, map_pose_to_desk_focus, select_companion_animation


def test_head_pose_opt_in_desk_mapping_and_stop_freeze():
    center = HeadPoseFrame(yaw_deg=2.0, pitch_deg=0.0, roll_deg=0.0, confidence=0.95)
    # Disabled without explicit P0 opt-in
    off = map_pose_to_desk_focus(center, tracking_opted_in=False)
    assert off["ok"] is False

    # Opted-in maps cleanly to Craft Workbench (center) and Bookshelf Nook (far left)
    ok_center = map_pose_to_desk_focus(center, tracking_opted_in=True)
    assert ok_center["ok"] is True
    assert ok_center["desk_id"] == "craft_workbench"
    assert ok_center["ephemeral_ram_only"] is True

    ok_left = map_pose_to_desk_focus(HeadPoseFrame(-55.0, 0.0, 0.0, 0.9), tracking_opted_in=True)
    assert ok_left["desk_id"] == "bookshelf_nook"

    # Non-finite NaN pose rejected
    with pytest.raises(ValueError, match="finite"):
        map_pose_to_desk_focus(HeadPoseFrame(float("nan"), 0.0, 0.0, 1.0), tracking_opted_in=True)

    # STOP freezes both pose tracking and companion animation immediately
    assert map_pose_to_desk_focus(center, tracking_opted_in=True, stopped=True)["frozen"] is True
    assert select_companion_animation(activity_state="building", stopped=True)["clip"] == "stop_freeze"
    assert select_companion_animation(activity_state="idle", idle_seconds=400.0)["clip"] == "sleep_curl"
    assert select_companion_animation(activity_state="clarifying", head_roll_deg=15.0)["clip"] == "curious_tilt_right"
