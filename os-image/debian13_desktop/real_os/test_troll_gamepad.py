"""Unit tests for the pure-stdlib Linux evdev Xbox + 4-paddle bridge and troll-stop-keys gamepad chord."""
from __future__ import annotations

import errno
import importlib.util
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent / "overlay" / "usr" / "libexec" / "hexgenie"
KIOSK = Path(__file__).resolve().parents[1] / "rootfs_overlay" / "usr" / "libexec" / "hexgenie"
for p in (HERE, KIOSK):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import kiosk_contract
import troll_gamepad as tg


def _load_stop_keys():
    spec = importlib.util.spec_from_file_location("troll_stop_keys", HERE / "troll-stop-keys.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def ev(kind: int, code: int, value: int, sec: int = 0, usec: int = 0) -> bytes:
    return tg.EVENT.pack(sec, usec, kind, code, value)


def syn(sec: int = 0, usec: int = 0) -> bytes:
    return ev(tg.EV_SYN, tg.SYN_REPORT, 0, sec, usec)


SYN = syn()


class TrollGamepadTests(unittest.TestCase):
    def test_paddles_happy_and_prog_codes_and_safety_invariants(self):
        events = []
        bridge = tg.GamepadBridge(on_action=events.append)

        # P2 hold (BTN_TRIGGER_HAPPY6) scales stick output to 0.25x.
        bridge.feed(ev(tg.EV_KEY, 0x2C5, 1) + SYN, now=1.0)
        bridge.feed(ev(tg.EV_ABS, tg.ABS_X, 32768) + SYN, now=1.01)
        pan = [e for e in events if e["action"] == "pan_view"][-1]
        self.assertAlmostEqual(pan["dx"], 0.25, places=4)
        self.assertFalse(pan["can_approve_t2"])
        bridge.feed(ev(tg.EV_KEY, 0x2C5, 0) + SYN, now=1.02)

        # P1 hold via KEY_PROG1 emits voice_ptt_hold down/up.
        events.clear()
        bridge.feed(ev(tg.EV_KEY, 148, 1) + SYN, now=2.0)
        bridge.feed(ev(tg.EV_KEY, 148, 0) + SYN, now=2.1)
        self.assertEqual(
            [e["phase"] for e in events if e["action"] == "voice_ptt_hold"],
            ["down", "up"],
        )

        # P3 tap -> readback; P3 hold -> edit_draft.
        events.clear()
        bridge.feed(ev(tg.EV_KEY, 0x2C6, 1) + SYN, now=3.0)
        bridge.feed(ev(tg.EV_KEY, 0x2C6, 0) + SYN, now=3.1)
        self.assertEqual(events[0]["mode"], "readback")

        events.clear()
        bridge.feed(ev(tg.EV_KEY, 202, 1) + SYN, now=4.0)
        bridge.tick(4.5)
        bridge.feed(ev(tg.EV_KEY, 202, 0) + SYN, now=4.6)
        self.assertEqual([e["mode"] for e in events if e["action"] == "clarify_or_readback"], ["edit_draft"])

        # P4 emits on tap release only after valid down and unused in a chord.
        events.clear()
        bridge.feed(ev(tg.EV_KEY, 0x2C7, 1) + SYN, now=5.0)
        self.assertEqual(events, [])
        bridge.feed(ev(tg.EV_KEY, 0x2C7, 0) + SYN, now=5.1)
        self.assertEqual(events[0]["action"], "toggle_gesture_bridge")
        self.assertTrue(all(e["can_approve_t2"] is False for e in events))

    def test_h1_batched_timestamps_and_exact_boundary_hold(self):
        stops = []
        bridge = tg.GamepadBridge(on_stop=lambda e: (stops.append(e) or True), stop_hold_s=1.2)

        # Batched 2.0s hold + release arriving in ONE read using kernel tv_sec/tv_usec.
        batch = (
            ev(tg.EV_KEY, 0x2C4, 1, 100, 0)
            + ev(tg.EV_KEY, 0x2C7, 1, 100, 0)
            + syn(100, 0)
            + ev(tg.EV_KEY, 0x2C7, 0, 102, 0)
            + ev(tg.EV_KEY, 0x2C4, 0, 102, 0)
            + syn(102, 0)
        )
        bridge.feed(batch, now=102.0)
        self.assertEqual(len(stops), 1)
        self.assertEqual(stops[0]["chord"], "P1+P4")

        # Exact 10.0 -> 11.2 float boundary triggers STOP cleanly via integer microseconds.
        stops.clear()
        bridge2 = tg.GamepadBridge(on_stop=lambda e: (stops.append(e) or True), stop_hold_s=1.2)
        bridge2.feed(ev(tg.EV_KEY, 0x2C4, 1) + ev(tg.EV_KEY, 0x2C7, 1) + SYN, now=10.0)
        bridge2.feed(ev(tg.EV_KEY, 0x2C7, 0) + SYN, now=11.2)
        self.assertEqual(len(stops), 1)

    def test_m1_split_frame_buffers_until_syn_report(self):
        events = []
        bridge = tg.GamepadBridge(on_action=events.append)
        # First read ends after P1 without SYN_REPORT -> must NOT dispatch PTT yet.
        bridge.feed(ev(tg.EV_KEY, 0x2C4, 1), now=1.0)
        self.assertEqual(events, [])
        # Second read supplies P4 + SYN_REPORT -> chord suppresses PTT completely.
        bridge.feed(ev(tg.EV_KEY, 0x2C7, 1) + SYN, now=1.01)
        self.assertEqual([e for e in events if e["action"] == "voice_ptt_hold"], [])

    def test_single_packet_staggered_chord_and_release_before_tick(self):
        stops = []
        events = []
        bridge = tg.GamepadBridge(on_action=events.append, on_stop=lambda e: (stops.append(e) or True), stop_hold_s=1.2)

        bridge.feed(ev(tg.EV_KEY, 0x2C4, 1) + ev(tg.EV_KEY, 0x2C7, 1) + SYN, now=1.0)
        self.assertEqual([e for e in events if e["action"] == "voice_ptt_hold"], [])
        bridge.feed(ev(tg.EV_KEY, 0x2C7, 0) + ev(tg.EV_KEY, 0x2C4, 0) + SYN, now=2.21)
        self.assertEqual(len(stops), 1)
        self.assertEqual(stops[0]["chord"], "P1+P4")
        self.assertTrue(stops[0]["acknowledged"])
        self.assertTrue(bridge.stopped)

        bridge.set_stopped(False)
        events.clear()
        bridge.feed(ev(tg.EV_KEY, tg.BTN_TL, 1) + SYN, now=5.0)
        bridge.feed(ev(tg.EV_KEY, tg.BTN_TR, 1) + SYN, now=5.05)
        bridge.feed(ev(tg.EV_KEY, 0x2C7, 1) + SYN, now=5.1)
        bridge.feed(ev(tg.EV_KEY, tg.BTN_TL, 0) + ev(tg.EV_KEY, tg.BTN_TR, 0) + ev(tg.EV_KEY, 0x2C7, 0) + SYN, now=5.3)
        self.assertEqual(
            [e for e in events if e["action"] in ("undo_or_prev", "redo_or_next", "toggle_gesture_bridge")],
            [],
        )

        events.clear()
        bridge.feed(ev(tg.EV_KEY, 0x2C4, 1) + SYN, now=6.0)
        self.assertTrue(bridge.voice_held)
        bridge.feed(ev(tg.EV_KEY, 0x2C7, 1) + SYN, now=6.1)
        self.assertFalse(bridge.voice_held)
        self.assertTrue(any(e["action"] == "voice_ptt_hold" and e.get("cancelled") is True for e in events))

    def test_unacknowledged_stop_and_authoritative_stop_sync(self):
        auth = {"stopped": False}
        events = []
        bridge = tg.GamepadBridge(
            on_action=events.append,
            on_stop=lambda _ev: False,
            is_stopped=lambda: auth["stopped"],
            stop_hold_s=1.2,
        )
        bridge.feed(ev(tg.EV_KEY, 0x2C4, 1) + ev(tg.EV_KEY, 0x2C7, 1) + SYN, now=1.0)
        bridge.tick(2.3)
        self.assertFalse(bridge.stopped)
        self.assertEqual(events[-1]["action"], "emergency_stop_unacknowledged")
        self.assertFalse(events[-1]["acknowledged"])

        auth["stopped"] = True
        bridge.tick(3.0)
        self.assertTrue(bridge.stopped)
        events.clear()
        bridge.feed(ev(tg.EV_KEY, 0x2C4, 0) + ev(tg.EV_KEY, 0x2C7, 0) + SYN, now=3.1)
        bridge.feed(ev(tg.EV_KEY, 0x2C4, 1) + SYN, now=3.2)
        self.assertFalse(bridge.voice_held)

        auth["stopped"] = False
        bridge.tick(3.3)
        self.assertFalse(bridge.stopped)

    def test_m2_syn_dropped_and_multi_device_isolation(self):
        stops = []
        events = []
        bridge = tg.GamepadBridge(on_action=events.append, on_stop=lambda e: (stops.append(e) or True), stop_hold_s=1.2)

        bridge.feed(ev(tg.EV_KEY, 0x2C4, 1) + SYN, now=1.0, device_id="event1")
        bridge.feed(ev(tg.EV_KEY, 0x2C7, 1) + SYN, now=1.0, device_id="event2")
        bridge.tick(3.0)
        self.assertEqual(stops, [])

        # SYN_DROPPED followed by stray LB/RB/P4 releases after SYN_REPORT must emit ZERO tap actions.
        events.clear()
        out = bridge.feed(
            ev(tg.EV_SYN, tg.SYN_DROPPED, 0)
            + ev(tg.EV_KEY, tg.BTN_SOUTH, 1)
            + SYN
            + ev(tg.EV_KEY, tg.BTN_TL, 0)
            + ev(tg.EV_KEY, tg.BTN_TR, 0)
            + ev(tg.EV_KEY, 0x2C7, 0)
            + SYN
            + ev(tg.EV_KEY, tg.BTN_EAST, 1)
            + SYN,
            now=4.0,
            device_id="event1",
        )
        actions = [e["action"] for e in out]
        self.assertEqual(actions[0], "syn_dropped_reset")
        self.assertNotIn("select_primary", actions)
        self.assertNotIn("undo_or_prev", actions)
        self.assertNotIn("redo_or_next", actions)
        self.assertNotIn("toggle_gesture_bridge", actions)
        self.assertIn("cancel_or_back", actions)

    def test_m7_stop_verified_returns_false_on_timeout(self):
        def _slow_lexists(_path):
            time.sleep(0.5)
            return False

        with mock.patch.object(kiosk_contract.os.path, "lexists", _slow_lexists):
            self.assertFalse(kiosk_contract.stop_verified(hardware="/nonexistent/STOP", wait=0.05))

    def test_deadzone_mask_refusal_and_m8_inode_reprobe(self):
        events = []
        bridge = tg.GamepadBridge(on_action=events.append, deadzone=0.14)
        bridge.feed(ev(tg.EV_ABS, tg.ABS_X, 1000) + SYN, now=1.0)
        self.assertEqual(events[-1]["dx"], 0.0)
        with tempfile.TemporaryDirectory() as tmp:
            rc = tg.watch(Path(tmp), max_polls=1)
        self.assertEqual(rc, 0)
        if hasattr(os, "mkfifo") and hasattr(tg.select, "poll"):
            closed = []
            with tempfile.TemporaryDirectory() as tmp:
                node = Path(tmp) / "event9"
                node.write_bytes(b"")
                real_close = os.close

                def fake_close(fd):
                    closed.append(fd)
                    return real_close(fd)

                with mock.patch.object(os, "close", fake_close):
                    tg.watch(
                        Path(tmp),
                        probe=lambda _fd: True,
                        apply_mask=lambda _fd: (_ for _ in ()).throw(OSError(errno.EINVAL, "no mask")),
                        max_polls=1,
                    )
                self.assertTrue(closed)

            # M8: _node_id changes when an eventN path is replaced by a different inode.
            with tempfile.TemporaryDirectory() as tmp:
                node = Path(tmp) / "event9"
                node.write_bytes(b"a")
                id1 = tg._node_id(node)
                replacement = Path(tmp) / "event9.new"
                replacement.write_bytes(b"b")
                os.replace(replacement, node)
                id2 = tg._node_id(node)
                self.assertIsNotNone(id1)
                self.assertIsNotNone(id2)
                self.assertNotEqual(id1, id2)

    def test_troll_stop_keys_gamepad_chord_timestamps_and_drop_recovery(self):
        if os.name == "nt":
            self.skipTest("troll-stop-keys.py requires Linux fcntl")
        sk = _load_stop_keys()
        keys = sk.Keys(hold_s=1.2)
        self.assertIn(sk.BTN_TL, sk.ALL_WANTED)
        self.assertIn(sk.BTN_TR, sk.ALL_WANTED)
        self.assertTrue(set(sk.PAD_P1).issubset(sk.ALL_WANTED))
        self.assertTrue(set(sk.PAD_P4).issubset(sk.ALL_WANTED))

        # Cross-device isolation.
        self.assertFalse(keys.feed("ev1", ev(sk.EV_KEY, 708, 1), now=1.0))
        self.assertFalse(keys.feed("ev2", ev(sk.EV_KEY, 711, 1), now=1.0))
        self.assertFalse(keys.tick(3.0))

        # H1: batched 2.0s hold + release in one read with tv_sec/tv_usec fires STOP.
        keys.forget("ev1")
        keys.forget("ev2")
        batch = (
            ev(sk.EV_KEY, 708, 1, 200, 0)
            + ev(sk.EV_KEY, 711, 1, 200, 0)
            + ev(sk.EV_KEY, 711, 0, 202, 0)
        )
        self.assertTrue(keys.feed("gp0", batch, now=202.0))

        # H1: exact 10.0 -> 11.2 float boundary fires STOP.
        keys.forget("gp0")
        self.assertFalse(keys.feed("gp0", ev(sk.EV_KEY, 708, 1) + ev(sk.EV_KEY, 711, 1), now=10.0))
        self.assertIsNotNone(keys.next_deadline(10.5))
        self.assertTrue(keys.feed("gp0", ev(sk.EV_KEY, 711, 0), now=11.2))

        # M2: SYN_DROPPED discards META pressed during dropped interval so later Escape alone does NOT fire STOP,
        # while dedicated STOP key still fires immediately even inside drop recovery.
        keys.forget("kb0")
        self.assertFalse(
            keys.feed(
                "kb0",
                ev(0, 3, 0) + ev(sk.EV_KEY, 125, 1) + ev(0, 0, 0) + ev(sk.EV_KEY, 1, 1),
                now=30.0,
            )
        )
        self.assertTrue(keys.feed("kb0", ev(0, 3, 0) + ev(sk.EV_KEY, 128, 1), now=31.0))

        # SYN_DROPPED ignores gamepad events until SYN_REPORT.
        keys.forget("gp0")
        self.assertFalse(
            keys.feed(
                "gp0",
                ev(0, 3, 0) + ev(sk.EV_KEY, 708, 1) + ev(sk.EV_KEY, 711, 1) + ev(0, 0, 0),
                now=40.0,
            )
        )
        self.assertFalse(keys.tick(42.0))


if __name__ == "__main__":
    unittest.main()
