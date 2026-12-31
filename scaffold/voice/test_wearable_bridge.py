"""Tests for Edge Voice + Vision Wearable Session Bridge (#21, post-Claude-audit)."""
from __future__ import annotations

import pytest

from scaffold.voice.wearable_bridge import EdgeWearableBridge


def test_wearable_bridge_p0_loopback_consent_voice_stop_offline_and_kill_switch():
    with pytest.raises(ValueError, match="loopback only"):
        EdgeWearableBridge(vision_endpoint="https://api.anthropic.com/v1/messages")
    with pytest.raises(ValueError, match="backslashes"):
        EdgeWearableBridge(vision_endpoint=r"http://evil.com\@127.0.0.1/")
    with pytest.raises(ValueError, match="userinfo"):
        EdgeWearableBridge(vision_endpoint="http://user@127.0.0.1:8080/")

    bridge = EdgeWearableBridge()
    bridge.pair_device(
        device_id="glasses-1",
        label="Workbench Glasses",
        token="wearable-secret-token-42",
        allowed_peer_ip="192.168.1.55",
        camera_enabled=False,
        mic_enabled=False,
    )

    fake_jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 64

    # B1 regression: voice STOP works on wearable right after auth+IP check EVEN when mic_enabled=False!
    vstop = bridge.submit_turn(
        device_id="glasses-1",
        token="wearable-secret-token-42",
        peer_ip="192.168.1.55",
        transcript="Trollie, stop!",
    )
    assert vstop["ok"] is True
    assert vstop["action"] == "latch_stop"
    assert vstop["sensors_killed"] is True

    # B5 regression: Offline Switch blocks LAN wearable turns (423)
    off = bridge.submit_turn(
        device_id="glasses-1",
        token="wearable-secret-token-42",
        peer_ip="192.168.1.55",
        transcript="hello",
        offline_switch=True,
    )
    assert off["status"] == 423

    # Re-pair with mic on, camera off -> camera frame 403
    bridge.pair_device(
        device_id="glasses-1",
        label="Workbench Glasses",
        token="wearable-secret-token-42",
        allowed_peer_ip="192.168.1.55",
        camera_enabled=False,
        mic_enabled=True,
    )
    no_cam = bridge.submit_turn(
        device_id="glasses-1",
        token="wearable-secret-token-42",
        peer_ip="192.168.1.55",
        transcript="What resistor value is this?",
        image_bytes=fake_jpeg,
    )
    assert no_cam["status"] == 403

    # Re-pair with camera + mic enabled -> succeeds with ephemeral RAM-only local VLM target
    bridge.pair_device(
        device_id="glasses-1",
        label="Workbench Glasses",
        token="wearable-secret-token-42",
        allowed_peer_ip="192.168.1.55",
        camera_enabled=True,
        mic_enabled=True,
    )
    ok = bridge.submit_turn(
        device_id="glasses-1",
        token="wearable-secret-token-42",
        peer_ip="192.168.1.55",
        transcript="What resistor value is this?",
        image_bytes=fake_jpeg,
    )
    assert ok["ok"] is True
    assert ok["ephemeral_ram_only"] is True
    assert ok["target_endpoint"].startswith("http://127.0.0.1:8080")

    # Non-image payload -> 415
    bad_img = bridge.submit_turn(
        device_id="glasses-1",
        token="wearable-secret-token-42",
        peer_ip="192.168.1.55",
        image_bytes=b"NOT_AN_IMAGE",
    )
    assert bad_img["status"] == 415

    # STOP / kill switch halts sensors immediately and revokes consent
    halted = bridge.submit_turn(
        device_id="glasses-1",
        token="wearable-secret-token-42",
        peer_ip="192.168.1.55",
        transcript="hello",
        stopped=True,
    )
    assert halted["status"] == 423
    after = bridge.submit_turn(
        device_id="glasses-1",
        token="wearable-secret-token-42",
        peer_ip="192.168.1.55",
        transcript="hello",
        stopped=False,
    )
    assert after["status"] == 403
