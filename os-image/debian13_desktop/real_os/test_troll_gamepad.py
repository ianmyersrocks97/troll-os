"""Unit tests for the pure-stdlib Linux evdev Xbox + 4-paddle bridge."""
from __future__ import annotations

import struct
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent / "overlay" / "usr" / "libexec" / "hexgenie"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import troll_gamepad as tg


def ev(kind: int, code: int, value: int) -> bytes:
    return tg.EVENT.pack(0, 0, kind, code, value)


class TrollGamepadTests(unittest.TestCase):
    def test_paddles_happy_and_prog_codes_and_safety_invariants(self):
        events = []
        bridge = tg.GamepadBridge(on_action=events.append)

        # P2 hold (BTN_TRIGGER_HAPPY6) scales stick output to 0.25x.
        bridge.feed(ev(tg.EV_KEY, 0x2C5, 1), now=1.0)
        bridge.feed(ev(tg.EV_ABS, tg.ABS_X, 32768), now=1.01)
        pan = [e for e in events if e["action"] == "pan_view"][-1]
        self.assertAlmostEqual(pan["dx"], 0.25, places=4)
        self.assertFalse(pan["can_approve_t2"])
        bridge.feed(ev(tg.EV_KEY, 0x2C5, 0), now=1.02)

        # P1 hold via KEY_PROG1 emits voice_ptt_hold down/up.
        events.clear()
        bridge.feed(ev(tg.EV_KEY, 148, 1), now=2.0)
        bridge.feed(ev(tg.EV_KEY, 148, 0), now=2.1)
        self.assertEqual(
            [e["phase"] for e in events if e["action"] == "voice_ptt_hold"],
            ["down", "up"],
        )

        # P3 tap -> readback; P3 hold -> edit_draft.
        events.clear()
        bridge.feed(ev(tg.EV_KEY, 0x2C6, 1), now=3.0)
        bridge.feed(ev(tg.EV_KEY, 0x2C6, 0), now=3.1)
        self.assertEqual(events[0]["mode"], "readback")

        events.clear()
        bridge.feed(ev(tg.EV_KEY, 202, 1), now=4.0)
        bridge.tick(4.5)
        bridge.feed(ev(tg.EV_KEY, 202, 0), now=4.6)
        self.assertEqual([e["mode"] for e in events if e["action"] == "clarify_or_readback"], ["edit_draft"])

        # P4 tap -> toggle_gesture_bridge.
        events.clear()
        bridge.feed(ev(tg.EV_KEY, 0x2C7, 1), now=5.0)
        self.assertEqual(events[0]["action"], "toggle_gesture_bridge")
        self.assertTrue(all(e["can_approve_t2"] is False for e in events))

    def test_stop_chords_and_voice_block(self):
        stops = []
        events = []
        bridge = tg.GamepadBridge(on_action=events.append, on_stop=stops.append, stop_hold_s=1.2)

        # LB + RB + P4 held 1.19s must not trigger yet.
        bridge.feed(ev(tg.EV_KEY, tg.BTN_TL, 1) + ev(tg.EV_KEY, tg.BTN_TR, 1) + ev(tg.EV_KEY, 0x2C7, 1), now=10.0)
        bridge.tick(11.19)
        self.assertEqual(len(stops), 0)
        # At 1.2s triggers once.
        bridge.tick(11.21)
        bridge.tick(12.0)
        self.assertEqual(len(stops), 1)
        self.assertEqual(stops[0]["chord"], "LB+RB+P4")
        self.assertFalse(stops[0]["can_approve_t2"])
        self.assertTrue(bridge.stopped)

        # Release chord and confirm P1 voice PTT is blocked while stopped.
        bridge.feed(ev(tg.EV_KEY, tg.BTN_TL, 0) + ev(tg.EV_KEY, tg.BTN_TR, 0) + ev(tg.EV_KEY, 0x2C7, 0), now=12.1)
        events.clear()
        bridge.feed(ev(tg.EV_KEY, 0x2C4, 1), now=12.2)
        self.assertFalse(bridge.voice_held)
        self.assertEqual(events, [])

        # Reset and verify P1+P4 chord.
        bridge.set_stopped(False)
        bridge.feed(ev(tg.EV_KEY, 0x2C4, 0), now=12.3)
        bridge.feed(ev(tg.EV_KEY, 0x2C4, 1) + ev(tg.EV_KEY, 0x2C7, 1), now=13.0)
        bridge.tick(14.25)
        self.assertEqual(len(stops), 2)
        self.assertEqual(stops[1]["chord"], "P1+P4")

    def test_syn_dropped_clears_state(self):
        events = []
        bridge = tg.GamepadBridge(on_action=events.append)
        bridge.feed(ev(tg.EV_KEY, tg.BTN_TL, 1) + ev(tg.EV_KEY, 0x2C5, 1) + ev(tg.EV_ABS, tg.ABS_X, 32768), now=1.0)
        self.assertTrue(bridge.precision_held)
        out = bridge.feed(ev(tg.EV_SYN, tg.SYN_DROPPED, 0), now=1.1)
        self.assertEqual(out[0]["action"], "syn_dropped_reset")
        self.assertEqual(bridge.held, set())
        self.assertFalse(bridge.precision_held)
        self.assertEqual(bridge.axes[tg.ABS_X], 0.0)

    def test_deadzone_and_watch_dormant_on_empty_dir(self):
        events = []
        bridge = tg.GamepadBridge(on_action=events.append, deadzone=0.14)
        bridge.feed(ev(tg.EV_ABS, tg.ABS_X, 1000), now=1.0)
        self.assertEqual(events[-1]["dx"], 0.0)
        with tempfile.TemporaryDirectory() as tmp:
            rc = tg.watch(Path(tmp), max_polls=1)
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
