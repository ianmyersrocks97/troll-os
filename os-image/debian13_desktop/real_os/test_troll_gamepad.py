"""Unit tests for the pure-stdlib Linux evdev Xbox + 4-paddle bridge and troll-stop-keys gamepad chord."""
from __future__ import annotations

import errno
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent / "overlay" / "usr" / "libexec" / "hexgenie"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import troll_gamepad as tg


def _load_stop_keys():
    spec = importlib.util.spec_from_file_location("troll_stop_keys", HERE / "troll-stop-keys.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def ev(kind: int, code: int, value: int) -> bytes:
    return tg.EVENT.pack(0, 0, kind, code, value)


SYN = ev(tg.EV_SYN, tg.SYN_REPORT, 0)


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

        # P4 emits on tap release only when unused in a chord.
        events.clear()
        bridge.feed(ev(tg.EV_KEY, 0x2C7, 1) + SYN, now=5.0)
        self.assertEqual(events, [])
        bridge.feed(ev(tg.EV_KEY, 0x2C7, 0) + SYN, now=5.1)
        self.assertEqual(events[0]["action"], "toggle_gesture_bridge")
        self.assertTrue(all(e["can_approve_t2"] is False for e in events))

    def test_single_packet_staggered_chord_and_release_before_tick(self):
        stops = []
        events = []
        bridge = tg.GamepadBridge(on_action=events.append, on_stop=lambda e: (stops.append(e) or True), stop_hold_s=1.2)

        # Single packet P1+P4 never emits voice_ptt_hold.
        bridge.feed(ev(tg.EV_KEY, 0x2C4, 1) + ev(tg.EV_KEY, 0x2C7, 1) + SYN, now=1.0)
        self.assertEqual([e for e in events if e["action"] == "voice_ptt_hold"], [])
        # Release at 1.21s BEFORE any tick() still triggers STOP.
        bridge.feed(ev(tg.EV_KEY, 0x2C7, 0) + ev(tg.EV_KEY, 0x2C4, 0) + SYN, now=2.21)
        self.assertEqual(len(stops), 1)
        self.assertEqual(stops[0]["chord"], "P1+P4")
        self.assertTrue(stops[0]["acknowledged"])
        self.assertTrue(bridge.stopped)

        # Clear STOP and verify staggered LB->RB->P4 suppresses undo/redo/toggle_gesture_bridge.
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

        # P1 held then P4 added cancels voice PTT immediately.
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
            on_stop=lambda _ev: False,  # refused acknowledgement
            is_stopped=lambda: auth["stopped"],
            stop_hold_s=1.2,
        )
        bridge.feed(ev(tg.EV_KEY, 0x2C4, 1) + ev(tg.EV_KEY, 0x2C7, 1) + SYN, now=1.0)
        bridge.tick(2.3)
        self.assertFalse(bridge.stopped)
        self.assertEqual(events[-1]["action"], "emergency_stop_unacknowledged")
        self.assertFalse(events[-1]["acknowledged"])

        # External STOP latches; external clear resets.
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

    def test_syn_dropped_and_multi_device_isolation(self):
        stops = []
        events = []
        bridge = tg.GamepadBridge(on_action=events.append, on_stop=lambda e: (stops.append(e) or True), stop_hold_s=1.2)

        # Device 1 holds P1; Device 2 holds P4 -> must NOT form a cross-device STOP chord.
        bridge.feed(ev(tg.EV_KEY, 0x2C4, 1) + SYN, now=1.0, device_id="event1")
        bridge.feed(ev(tg.EV_KEY, 0x2C7, 1) + SYN, now=1.0, device_id="event2")
        bridge.tick(3.0)
        self.assertEqual(stops, [])

        # SYN_DROPPED discards subsequent events until SYN_REPORT.
        events.clear()
        out = bridge.feed(
            ev(tg.EV_SYN, tg.SYN_DROPPED, 0)
            + ev(tg.EV_KEY, tg.BTN_SOUTH, 1)
            + SYN
            + ev(tg.EV_KEY, tg.BTN_EAST, 1)
            + SYN,
            now=4.0,
            device_id="event1",
        )
        actions = [e["action"] for e in out]
        self.assertEqual(actions[0], "syn_dropped_reset")
        self.assertNotIn("select_primary", actions)
        self.assertIn("cancel_or_back", actions)

    def test_deadzone_mask_refusal_and_watch_dormant(self):
        events = []
        bridge = tg.GamepadBridge(on_action=events.append, deadzone=0.14)
        bridge.feed(ev(tg.EV_ABS, tg.ABS_X, 1000) + SYN, now=1.0)
        self.assertEqual(events[-1]["dx"], 0.0)
        with tempfile.TemporaryDirectory() as tmp:
            rc = tg.watch(Path(tmp), max_polls=1)
        self.assertEqual(rc, 0)
        # Mask refusal path must close fd cleanly without registering it.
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

    def test_troll_stop_keys_gamepad_chord_and_release_before_tick(self):
        if os.name == "nt":
            self.skipTest("troll-stop-keys.py requires Linux fcntl")
        sk = _load_stop_keys()
        keys = sk.Keys(hold_s=1.2)
        self.assertIn(sk.BTN_TL, sk.ALL_WANTED)
        self.assertIn(sk.BTN_TR, sk.ALL_WANTED)
        self.assertTrue(set(sk.PAD_P1).issubset(sk.ALL_WANTED))
        self.assertTrue(set(sk.PAD_P4).issubset(sk.ALL_WANTED))

        # Cross-device isolation on troll-stop-keys.py.
        self.assertFalse(keys.feed("ev1", ev(sk.EV_KEY, 708, 1), now=1.0))
        self.assertFalse(keys.feed("ev2", ev(sk.EV_KEY, 711, 1), now=1.0))
        self.assertFalse(keys.tick(3.0))

        # Same-device 1.21s release before tick still triggers STOP.
        keys.forget("ev1")
        keys.forget("ev2")
        self.assertFalse(keys.feed("gp0", ev(sk.EV_KEY, 708, 1) + ev(sk.EV_KEY, 711, 1), now=10.0))
        self.assertIsNotNone(keys.next_deadline(10.5))
        self.assertTrue(keys.feed("gp0", ev(sk.EV_KEY, 711, 0), now=11.21))

        # SYN_DROPPED ignores gamepad events until SYN_REPORT.
        keys.forget("gp0")
        self.assertFalse(
            keys.feed(
                "gp0",
                ev(0, 3, 0) + ev(sk.EV_KEY, 708, 1) + ev(sk.EV_KEY, 711, 1) + ev(0, 0, 0),
                now=20.0,
            )
        )
        self.assertFalse(keys.tick(22.0))


if __name__ == "__main__":
    unittest.main()
