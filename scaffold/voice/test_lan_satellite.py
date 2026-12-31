"""Tests for Authenticated LAN Voice Satellite Pairing & Routing (#22, post-Claude-audit)."""
from __future__ import annotations

import pytest

from scaffold.voice.lan_satellite import LanVoiceSatelliteHub, sign_satellite_frame


def test_lan_satellite_pairing_hmac_replay_offline_and_voice_stop_a9():
    now = [1000.0]
    hub = LanVoiceSatelliteHub(clock=lambda: now[0])

    # Public WAN, Teredo, documentation/benchmark, and link-local IPs are strictly refused (B3)
    for bad_ip in ("8.8.8.8", "2001:0:4136:e378:8000:63bf:3fff:fdd2", "192.0.2.1", "198.18.0.1", "2001:db8::1"):
        with pytest.raises(PermissionError, match="WAN/public"):
            hub.pair_satellite(
                satellite_id="dot-bad",
                room_label="Outside",
                secret="super-secret-key-1234",
                allowed_peer_ip=bad_ip,
            )
    with pytest.raises(PermissionError, match="link-local"):
        hub.pair_satellite(
            satellite_id="dot-ll",
            room_label="Meta",
            secret="super-secret-key-1234",
            allowed_peer_ip="169.254.169.254",
        )

    reg = hub.pair_satellite(
        satellite_id="dot-kitchen",
        room_label="Kitchen Counter",
        secret="kitchen-satellite-secret-99",
        allowed_peer_ip="192.168.1.44",
        default_desk="kitchen_counter",
    )
    assert reg.wyoming_host == "127.0.0.1"

    pcm = b"\x00\x01" * 1600
    sig = sign_satellite_frame(
        satellite_id="dot-kitchen",
        secret="kitchen-satellite-secret-99",
        timestamp=now[0],
        nonce="n-001",
        payload_bytes=pcm,
    )

    # Non-finite or bad timestamp returns clean 400 (never throws)
    for bad_ts in (float("nan"), "abc", 1e20):
        res_bad = hub.verify_and_wrap_audio(
            satellite_id="dot-kitchen", peer_ip="192.168.1.44", timestamp=bad_ts, nonce="n-bad", signature=sig, pcm_audio=pcm
        )
        assert res_bad["status"] == 400

    # Valid signed frame wraps cleanly into RAM-only WyomingEvent
    ok = hub.verify_and_wrap_audio(
        satellite_id="dot-kitchen",
        peer_ip="192.168.1.44",
        timestamp=now[0],
        nonce="n-001",
        signature=sig,
        pcm_audio=pcm,
    )
    assert ok["ok"] is True
    assert ok["ram_only"] is True
    assert ok["wyoming_target"] == "127.0.0.1"
    assert ok["event"].data["default_desk"] == "kitchen_counter"

    # Replaying the exact same nonce is rejected (409)
    replay = hub.verify_and_wrap_audio(
        satellite_id="dot-kitchen",
        peer_ip="192.168.1.44",
        timestamp=now[0],
        nonce="n-001",
        signature=sig,
        pcm_audio=pcm,
    )
    assert replay["status"] == 409

    # Offline Switch blocks LAN satellites (423)
    off = hub.verify_and_wrap_audio(
        satellite_id="dot-kitchen",
        peer_ip="192.168.1.44",
        timestamp=now[0],
        nonce="n-002",
        signature=sig,
        pcm_audio=pcm,
        offline_switch=True,
    )
    assert off["status"] == 423

    # B1 regression: punctuated STT STOP phrases ALWAYS trigger latch_stop (both unlatched & latched), while "don't stop" does NOT!
    for stop_phrase in ("Stop.", "STOP!", "halt!", "emergency stop.", "please stop", "Trollie, stop.", "freeze"):
        assert hub.route_transcript(satellite_id="dot-kitchen", transcript=stop_phrase, risk_tier=0, stopped=False)["action"] == "latch_stop"
        assert hub.route_transcript(satellite_id="dot-kitchen", transcript=stop_phrase, risk_tier=0, stopped=True)["action"] == "latch_stop"
    assert hub.route_transcript(satellite_id="dot-kitchen", transcript="don't stop", risk_tier=0, stopped=False)["action"] == "dispatch_intent"

    # Missing/invalid risk_tier fails closed (400); T2 escalates (A9); T0 dispatches
    assert hub.route_transcript(satellite_id="dot-kitchen", transcript="set timer 5m")["status"] == 400
    assert hub.route_transcript(satellite_id="dot-kitchen", transcript="set timer 5m", risk_tier=-1)["status"] == 400
    assert hub.route_transcript(satellite_id="dot-kitchen", transcript="set timer 5m", risk_tier=0, stopped=True)["status"] == 423
    assert hub.route_transcript(satellite_id="dot-kitchen", transcript="delete files", risk_tier=2)["verdict"] == "ESCALATE"
    assert hub.route_transcript(satellite_id="dot-kitchen", transcript="set timer 5m", risk_tier=0)["ok"] is True
