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

        # H1 (R3): EVIOCSCLOCKID failure (realtime epoch timestamps vs monotonic now) still triggers live STOP.
        keys.forget("gp_rt")
        keys.set_clock_monotonic("gp_rt", False)
        epoch = 1_800_000_000
        self.assertFalse(
            keys.feed("gp_rt", ev(sk.EV_KEY, 708, 1, epoch, 0) + ev(sk.EV_KEY, 711, 1, epoch, 0), now=100.0)
        )
        rem = keys.next_deadline(100.0)
        self.assertIsNotNone(rem)
        self.assertLessEqual(rem, 1.25)
        self.assertFalse(keys.tick(101.19))
        self.assertTrue(keys.tick(101.20))
        # Preserve monotonic_clock=False across SYN_DROPPED so realtime holds still fire live STOP.
        self.assertFalse(keys.feed("gp_rt", ev(0, 3, 0) + ev(0, 0, 0), now=102.0))
        self.assertIs(keys.monotonic_clock.get("gp_rt"), False)
        self.assertFalse(
            keys.feed("gp_rt", ev(sk.EV_KEY, 708, 1, epoch + 10, 0) + ev(sk.EV_KEY, 711, 1, epoch + 10, 0), now=110.0)
        )
        self.assertTrue(keys.tick(111.20))
        # M1 (R4): realtime clock rollback (mono +10s, rt +8s) must NOT trigger immediate STOP on chord down.
        self.assertFalse(keys.feed("gp_rt", ev(sk.EV_KEY, 711, 0, epoch + 11, 0), now=112.0))
        self.assertFalse(
            keys.feed("gp_rt", ev(sk.EV_KEY, 708, 1, epoch + 18, 0) + ev(sk.EV_KEY, 711, 1, epoch + 18, 0), now=120.0)
        )
        self.assertFalse(keys.tick(121.19))
        self.assertTrue(keys.tick(121.20))

        # H2 (R5) Repro A: 50ms delayed press read, genuine 1.21s hold -> MUST fire STOP.
        keys.forget("gp_rt_a")
        keys.set_clock_monotonic("gp_rt_a", False)
        self.assertFalse(
            keys.feed(
                "gp_rt_a",
                ev(sk.EV_KEY, 708, 1, epoch + 100, 0) + ev(sk.EV_KEY, 711, 1, epoch + 100, 0),
                now=100.05,
            )
        )
        self.assertTrue(
            keys.feed("gp_rt_a", ev(sk.EV_KEY, 711, 0, epoch + 101, 210_000), now=101.21)
        )

        # H2 (R5) Repro B: 100ms tap with 1.2s delayed release read -> MUST NOT fire STOP.
        keys.forget("gp_rt_b")
        keys.set_clock_monotonic("gp_rt_b", False)
        self.assertFalse(
            keys.feed(
                "gp_rt_b",
                ev(sk.EV_KEY, 708, 1, epoch + 200, 0) + ev(sk.EV_KEY, 711, 1, epoch + 200, 0),
                now=200.00,
            )
        )
        self.assertFalse(
            keys.feed("gp_rt_b", ev(sk.EV_KEY, 711, 0, epoch + 200, 100_000), now=201.30)
        )

        # H2 (R5) mid-hold realtime rollback: press at rt=300/mono=300, release at rt=299.25/mono=301.25 -> MUST fire STOP.
        keys.forget("gp_rt_c")
        keys.set_clock_monotonic("gp_rt_c", False)
        self.assertFalse(
            keys.feed(
                "gp_rt_c",
                ev(sk.EV_KEY, 708, 1, epoch + 300, 0) + ev(sk.EV_KEY, 711, 1, epoch + 300, 0),
                now=300.00,
            )
        )
        self.assertTrue(
            keys.feed("gp_rt_c", ev(sk.EV_KEY, 711, 0, epoch + 299, 250_000), now=301.25)
        )

        # H1 (R6) paired clock: 600ms delayed press read, genuine 1.21s hold -> MUST fire STOP.
        keys.forget("gp_pair_a")
        keys.set_clock_monotonic("gp_pair_a", False, now=100.00, realtime_now=epoch + 100.00)
        self.assertFalse(
            keys.feed(
                "gp_pair_a",
                ev(sk.EV_KEY, 708, 1, epoch + 100, 0) + ev(sk.EV_KEY, 711, 1, epoch + 100, 0),
                now=100.60,
                realtime_now=epoch + 100.60,
            )
        )
        self.assertTrue(
            keys.feed(
                "gp_pair_a",
                ev(sk.EV_KEY, 711, 0, epoch + 101, 210_000),
                now=101.21,
                realtime_now=epoch + 101.21,
            )
        )

        # H1 (R6) paired clock: 1.00s hold with +250ms forward clock step -> MUST NOT fire STOP.
        keys.forget("gp_pair_b")
        keys.set_clock_monotonic("gp_pair_b", False, now=100.00, realtime_now=epoch + 100.00)
        self.assertFalse(
            keys.feed(
                "gp_pair_b",
                ev(sk.EV_KEY, 708, 1, epoch + 100, 0) + ev(sk.EV_KEY, 711, 1, epoch + 100, 0),
                now=100.00,
                realtime_now=epoch + 100.00,
            )
        )
        self.assertFalse(
            keys.feed(
                "gp_pair_b",
                ev(sk.EV_KEY, 711, 0, epoch + 101, 250_000),
                now=101.00,
                realtime_now=epoch + 101.25,
            )
        )

        # H1 (R6) paired clock: batched single-read rollback -> MUST fire STOP.
        keys.forget("gp_pair_c")
        keys.set_clock_monotonic("gp_pair_c", False, now=100.00, realtime_now=epoch + 100.00)
        batch_rb = (
            ev(sk.EV_KEY, 708, 1, epoch + 100, 0)
            + ev(sk.EV_KEY, 711, 1, epoch + 100, 0)
            + ev(sk.EV_KEY, 711, 0, epoch + 99, 250_000)
        )
        self.assertTrue(keys.feed("gp_pair_c", batch_rb, now=101.25, realtime_now=epoch + 99.25))

        # H1 (R6) legacy now-only batched rollback (after prior clock calibration) -> MUST fire STOP.
        keys.forget("gp_leg_rb")
        keys.set_clock_monotonic("gp_leg_rb", False)
        self.assertFalse(keys.feed("gp_leg_rb", ev(0, 0, 0, epoch + 100, 0), now=100.00))
        self.assertTrue(keys.feed("gp_leg_rb", batch_rb, now=101.25))

        # H1 (R6) live injected paired clock (now=None) matches all three cases.
        clk = [100.00, epoch + 100.00]
        live_keys = sk.Keys(hold_s=1.2, clock=lambda: tuple(clk))
        live_keys.set_clock_monotonic("live_gp", False)
        self.assertFalse(live_keys.feed("live_gp", ev(sk.EV_KEY, 708, 1, epoch + 100, 0) + ev(sk.EV_KEY, 711, 1, epoch + 100, 0)))
        clk[:] = [101.00, epoch + 101.25]  # +250ms forward step on 1.00s hold
        self.assertFalse(live_keys.feed("live_gp", ev(sk.EV_KEY, 711, 0, epoch + 101, 250_000)))
        clk[:] = [200.60, epoch + 200.60]  # 600ms delayed press read
        self.assertFalse(live_keys.feed("live_gp", ev(sk.EV_KEY, 708, 1, epoch + 200, 0) + ev(sk.EV_KEY, 711, 1, epoch + 200, 0)))
        clk[:] = [201.21, epoch + 201.21]  # genuine 1.21s hold
        self.assertTrue(live_keys.feed("live_gp", ev(sk.EV_KEY, 711, 0, epoch + 201, 210_000)))

        # R7-5: forward clock step between press and delayed read must NOT fire STOP.
        keys.forget("gp_r7_a")
        keys.set_clock_monotonic("gp_r7_a", False, now=100.00, realtime_now=epoch + 100.00)
        self.assertFalse(
            keys.feed(
                "gp_r7_a",
                ev(sk.EV_KEY, 708, 1, epoch + 100, 0) + ev(sk.EV_KEY, 711, 1, epoch + 100, 0),
                now=100.21,
                realtime_now=epoch + 102.21,
            )
        )
        self.assertFalse(
            keys.feed(
                "gp_r7_a",
                ev(sk.EV_KEY, 711, 0, epoch + 102, 210_000),
                now=100.21,
                realtime_now=epoch + 102.21,
            )
        )
        keys.forget("gp_r7_b")
        keys.set_clock_monotonic("gp_r7_b", False, now=100.00, realtime_now=epoch + 100.00)
        self.assertFalse(keys.tick(100.00, realtime_now=epoch + 100.00))
        self.assertFalse(keys.tick(100.05, realtime_now=epoch + 100.30))  # step >10ms preserves pre-step sample
        self.assertFalse(
            keys.feed(
                "gp_r7_b",
                ev(sk.EV_KEY, 708, 1, epoch + 100, 0) + ev(sk.EV_KEY, 711, 1, epoch + 100, 0),
                now=100.10,
                realtime_now=epoch + 100.35,
            )
        )
        self.assertFalse(
            keys.feed(
                "gp_r7_b",
                ev(sk.EV_KEY, 711, 0, epoch + 101, 250_000),
                now=101.00,
                realtime_now=epoch + 101.25,
            )
        )

        # R8-6: forward clock step with 2s idle ticks between press and read must NOT fire STOP.
        keys.forget("gp_r8_a")
        keys.set_clock_monotonic("gp_r8_a", False, now=100.00, realtime_now=epoch + 100.00)
        self.assertFalse(keys.tick(100.00, realtime_now=epoch + 100.00))
        self.assertFalse(
            keys.feed(
                "gp_r8_a",
                ev(sk.EV_KEY, 708, 1, epoch + 101, 500_000) + ev(sk.EV_KEY, 711, 1, epoch + 101, 500_000),
                now=101.70,
                realtime_now=epoch + 102.20,
            )
        )
        self.assertFalse(
            keys.feed(
                "gp_r8_a",
                ev(sk.EV_KEY, 711, 0, epoch + 102, 900_000),
                now=102.40,
                realtime_now=epoch + 102.90,
            )
        )
        for i in range(250):
            dev = f"gp_r8_loop_{i}"
            step_us = 250_000 + (i % 15) * 100_000
            hold_us = 500_000 + (i % 12) * 50_000  # 0.50s .. 1.05s (< 1.20s)
            delay_us = 50_000 + (i % 7) * 50_000
            press_us = 1_500_000 + (i % 5) * 100_000
            read_us = press_us + delay_us
            rel_us = press_us + hold_us
            base_us = 500 * 1_000_000
            keys.forget(dev)
            keys.set_clock_monotonic(dev, False, now=500.0, realtime_now=epoch + 500.0)
            self.assertFalse(keys.tick(500.0, realtime_now=epoch + 500.0))
            t_press_rt = epoch * 1_000_000 + base_us + press_us
            t_rel_rt = epoch * 1_000_000 + base_us + rel_us + step_us
            self.assertFalse(
                keys.feed(
                    dev,
                    ev(sk.EV_KEY, 708, 1, t_press_rt // 1_000_000, t_press_rt % 1_000_000)
                    + ev(sk.EV_KEY, 711, 1, t_press_rt // 1_000_000, t_press_rt % 1_000_000),
                    now=(base_us + read_us) / 1_000_000,
                    realtime_now=epoch + (base_us + read_us + step_us) / 1_000_000,
                )
            )
            self.assertFalse(
                keys.feed(
                    dev,
                    ev(sk.EV_KEY, 711, 0, t_rel_rt // 1_000_000, t_rel_rt % 1_000_000),
                    now=(base_us + rel_us) / 1_000_000,
                    realtime_now=epoch + (base_us + rel_us + step_us) / 1_000_000,
                )
            )

        # R9-L1: +0.25s step followed by an hour of steady ticks still fires STOP on a 1.4s hold read 0.3s late.
        keys.forget("gp_r9_l1")
        keys.set_clock_monotonic("gp_r9_l1", False, now=100.00, realtime_now=epoch + 100.00)
        self.assertFalse(keys.tick(100.05, realtime_now=epoch + 100.30))
        self.assertFalse(keys.tick(3700.00, realtime_now=epoch + 3700.25))
        self.assertFalse(
            keys.feed(
                "gp_r9_l1",
                ev(sk.EV_KEY, 708, 1, epoch + 3700, 250_000) + ev(sk.EV_KEY, 711, 1, epoch + 3700, 250_000),
                now=3700.30,
                realtime_now=epoch + 3700.55,
            )
        )
        self.assertTrue(
            keys.feed(
                "gp_r9_l1",
                ev(sk.EV_KEY, 711, 0, epoch + 3701, 650_000),
                now=3701.40,
                realtime_now=epoch + 3701.65,
            )
        )

    def test_r3_clock_fallback_deferred_taps_monitor_and_safe_clarification(self):
        # H1 (R3): GamepadBridge normalizes realtime epoch timestamps when EVIOCSCLOCKID fails.
        stops = []
        bridge = tg.GamepadBridge(on_stop=lambda e: (stops.append(e) or True), stop_hold_s=1.2)
        bridge.set_clock_monotonic("gp_rt", False)
        epoch = 1_800_000_000
        bridge.feed(
            ev(tg.EV_KEY, 0x2C4, 1, epoch, 0) + ev(tg.EV_KEY, 0x2C7, 1, epoch, 0) + syn(epoch, 0),
            now=100.0,
            device_id="gp_rt",
        )
        rem = bridge.next_deadline(100.0)
        self.assertIsNotNone(rem)
        self.assertLessEqual(rem, 1.25)
        bridge.tick(101.19)
        self.assertEqual(stops, [])
        bridge.tick(101.20)
        self.assertEqual(len(stops), 1)
        # M1 (R4): realtime clock rollback (mono +10s, rt +8s) must NOT bypass hold threshold.
        bridge.feed(ev(tg.EV_KEY, 0x2C7, 0, epoch + 2, 0) + syn(epoch + 2, 0), now=102.0, device_id="gp_rt")
        bridge.feed(
            ev(tg.EV_KEY, 0x2C4, 1, epoch + 8, 0) + ev(tg.EV_KEY, 0x2C7, 1, epoch + 8, 0) + syn(epoch + 8, 0),
            now=110.0,
            device_id="gp_rt",
        )
        self.assertEqual(len(stops), 1)
        bridge.tick(111.19)
        self.assertEqual(len(stops), 1)
        bridge.tick(111.20)
        self.assertEqual(len(stops), 2)

        # H2 (R5) Repro A: 50ms delayed press read, genuine 1.21s hold -> MUST fire STOP.
        bridge.set_clock_monotonic("gp_rt_a", False)
        bridge.feed(
            ev(tg.EV_KEY, 0x2C4, 1, epoch + 100, 0)
            + ev(tg.EV_KEY, 0x2C7, 1, epoch + 100, 0)
            + syn(epoch + 100, 0),
            now=100.05,
            device_id="gp_rt_a",
        )
        bridge.feed(
            ev(tg.EV_KEY, 0x2C7, 0, epoch + 101, 210_000) + syn(epoch + 101, 210_000),
            now=101.21,
            device_id="gp_rt_a",
        )
        self.assertEqual(len(stops), 3)

        # H2 (R5) Repro B: 100ms tap with 1.2s delayed release read -> MUST NOT fire STOP.
        bridge.set_clock_monotonic("gp_rt_b", False)
        bridge.feed(
            ev(tg.EV_KEY, 0x2C4, 1, epoch + 200, 0)
            + ev(tg.EV_KEY, 0x2C7, 1, epoch + 200, 0)
            + syn(epoch + 200, 0),
            now=200.00,
            device_id="gp_rt_b",
        )
        bridge.feed(
            ev(tg.EV_KEY, 0x2C7, 0, epoch + 200, 100_000) + syn(epoch + 200, 100_000),
            now=201.30,
            device_id="gp_rt_b",
        )
        self.assertEqual(len(stops), 3)

        # H2 (R5) mid-hold realtime rollback: press at rt=300/mono=300, release at rt=299.25/mono=301.25 -> MUST fire STOP.
        bridge.set_clock_monotonic("gp_rt_c", False)
        bridge.feed(
            ev(tg.EV_KEY, 0x2C4, 1, epoch + 300, 0)
            + ev(tg.EV_KEY, 0x2C7, 1, epoch + 300, 0)
            + syn(epoch + 300, 0),
            now=300.00,
            device_id="gp_rt_c",
        )
        bridge.feed(
            ev(tg.EV_KEY, 0x2C7, 0, epoch + 299, 250_000) + syn(epoch + 299, 250_000),
            now=301.25,
            device_id="gp_rt_c",
        )
        self.assertEqual(len(stops), 4)

        # H1 (R6) paired clock: 600ms delayed press read, genuine 1.21s hold -> MUST fire STOP.
        bridge.set_clock_monotonic("gp_pair_a", False, now=100.00, realtime_now=epoch + 100.00)
        bridge.feed(
            ev(tg.EV_KEY, 0x2C4, 1, epoch + 100, 0) + ev(tg.EV_KEY, 0x2C7, 1, epoch + 100, 0) + syn(epoch + 100, 0),
            now=100.60,
            realtime_now=epoch + 100.60,
            device_id="gp_pair_a",
        )
        bridge.feed(
            ev(tg.EV_KEY, 0x2C7, 0, epoch + 101, 210_000) + syn(epoch + 101, 210_000),
            now=101.21,
            realtime_now=epoch + 101.21,
            device_id="gp_pair_a",
        )
        self.assertEqual(len(stops), 5)

        # H1 (R6) paired clock: 1.00s hold with +250ms forward clock step -> MUST NOT fire STOP.
        bridge.set_clock_monotonic("gp_pair_b", False, now=100.00, realtime_now=epoch + 100.00)
        bridge.feed(
            ev(tg.EV_KEY, 0x2C4, 1, epoch + 100, 0) + ev(tg.EV_KEY, 0x2C7, 1, epoch + 100, 0) + syn(epoch + 100, 0),
            now=100.00,
            realtime_now=epoch + 100.00,
            device_id="gp_pair_b",
        )
        bridge.feed(
            ev(tg.EV_KEY, 0x2C7, 0, epoch + 101, 250_000) + syn(epoch + 101, 250_000),
            now=101.00,
            realtime_now=epoch + 101.25,
            device_id="gp_pair_b",
        )
        self.assertEqual(len(stops), 5)

        # H1 (R6) paired clock: batched single-read rollback -> MUST fire STOP.
        bridge.set_clock_monotonic("gp_pair_c", False, now=100.00, realtime_now=epoch + 100.00)
        batch_gp_rb = (
            ev(tg.EV_KEY, 0x2C4, 1, epoch + 100, 0)
            + ev(tg.EV_KEY, 0x2C7, 1, epoch + 100, 0)
            + syn(epoch + 100, 0)
            + ev(tg.EV_KEY, 0x2C7, 0, epoch + 99, 250_000)
            + syn(epoch + 99, 250_000)
        )
        bridge.feed(batch_gp_rb, now=101.25, realtime_now=epoch + 99.25, device_id="gp_pair_c")
        self.assertEqual(len(stops), 6)

        # H1 (R6) legacy now-only batched rollback (after prior clock calibration) -> MUST fire STOP.
        bridge.set_clock_monotonic("gp_leg_rb", False)
        bridge.feed(syn(epoch + 100, 0), now=100.00, device_id="gp_leg_rb")
        bridge.feed(batch_gp_rb, now=101.25, device_id="gp_leg_rb")
        self.assertEqual(len(stops), 7)

        # H1 (R6) live injected paired clock (now=None) covers forward jump + 600ms delayed press.
        clk = [100.00, epoch + 100.00]
        live_stops = []
        live_b = tg.GamepadBridge(on_stop=lambda e: (live_stops.append(e) or True), stop_hold_s=1.2, clock=lambda: tuple(clk))
        live_b.set_clock_monotonic("live_gp", False)
        live_b.feed(
            ev(tg.EV_KEY, 0x2C4, 1, epoch + 100, 0) + ev(tg.EV_KEY, 0x2C7, 1, epoch + 100, 0) + syn(epoch + 100, 0),
            device_id="live_gp",
        )
        clk[:] = [101.00, epoch + 101.25]
        live_b.feed(ev(tg.EV_KEY, 0x2C7, 0, epoch + 101, 250_000) + syn(epoch + 101, 250_000), device_id="live_gp")
        self.assertEqual(live_stops, [])
        clk[:] = [200.60, epoch + 200.60]
        live_b.feed(
            ev(tg.EV_KEY, 0x2C4, 1, epoch + 200, 0) + ev(tg.EV_KEY, 0x2C7, 1, epoch + 200, 0) + syn(epoch + 200, 0),
            device_id="live_gp",
        )
        clk[:] = [201.21, epoch + 201.21]
        live_b.feed(ev(tg.EV_KEY, 0x2C7, 0, epoch + 201, 210_000) + syn(epoch + 201, 210_000), device_id="live_gp")
        self.assertEqual(len(live_stops), 1)

        # R7-5: forward clock step between press and delayed read in GamepadBridge must NOT fire STOP.
        r7_stops = []
        r7_b = tg.GamepadBridge(on_stop=lambda e: (r7_stops.append(e) or True), stop_hold_s=1.2)
        r7_b.set_clock_monotonic("r7_a", False, now=100.00, realtime_now=epoch + 100.00)
        r7_b.feed(
            ev(tg.EV_KEY, 0x2C4, 1, epoch + 100, 0) + ev(tg.EV_KEY, 0x2C7, 1, epoch + 100, 0) + syn(epoch + 100, 0),
            now=100.21,
            realtime_now=epoch + 102.21,
            device_id="r7_a",
        )
        r7_b.feed(
            ev(tg.EV_KEY, 0x2C7, 0, epoch + 102, 210_000) + syn(epoch + 102, 210_000),
            now=100.21,
            realtime_now=epoch + 102.21,
            device_id="r7_a",
        )
        self.assertEqual(r7_stops, [])
        r7_b.set_clock_monotonic("r7_b", False, now=100.00, realtime_now=epoch + 100.00)
        r7_b.tick(100.05, realtime_now=epoch + 100.30)
        r7_b.feed(
            ev(tg.EV_KEY, 0x2C4, 1, epoch + 100, 0) + ev(tg.EV_KEY, 0x2C7, 1, epoch + 100, 0) + syn(epoch + 100, 0),
            now=100.10,
            realtime_now=epoch + 100.35,
            device_id="r7_b",
        )
        r7_b.feed(
            ev(tg.EV_KEY, 0x2C7, 0, epoch + 101, 250_000) + syn(epoch + 101, 250_000),
            now=101.00,
            realtime_now=epoch + 101.25,
            device_id="r7_b",
        )
        self.assertEqual(r7_stops, [])

        # R8-6: forward clock step with 2s idle ticks between press and read in GamepadBridge must NOT fire STOP.
        r8_stops = []
        r8_b = tg.GamepadBridge(on_stop=lambda e: (r8_stops.append(e) or True), stop_hold_s=1.2)
        r8_b.set_clock_monotonic("r8_a", False, now=100.00, realtime_now=epoch + 100.00)
        r8_b.tick(100.00, realtime_now=epoch + 100.00)
        r8_b.feed(
            ev(tg.EV_KEY, 0x2C4, 1, epoch + 101, 500_000)
            + ev(tg.EV_KEY, 0x2C7, 1, epoch + 101, 500_000)
            + syn(epoch + 101, 500_000),
            now=101.70,
            realtime_now=epoch + 102.20,
            device_id="r8_a",
        )
        r8_b.feed(
            ev(tg.EV_KEY, 0x2C7, 0, epoch + 102, 900_000) + syn(epoch + 102, 900_000),
            now=102.40,
            realtime_now=epoch + 102.90,
            device_id="r8_a",
        )
        self.assertEqual(r8_stops, [])
        for i in range(250):
            dev = f"r8_loop_{i}"
            step_us = 250_000 + (i % 15) * 100_000
            hold_us = 500_000 + (i % 12) * 50_000  # 0.50s .. 1.05s (< 1.20s)
            delay_us = 50_000 + (i % 7) * 50_000
            press_us = 1_500_000 + (i % 5) * 100_000
            read_us = press_us + delay_us
            rel_us = press_us + hold_us
            base_us = 500 * 1_000_000
            r8_b.set_clock_monotonic(dev, False, now=500.0, realtime_now=epoch + 500.0)
            r8_b.tick(500.0, realtime_now=epoch + 500.0)
            t_press_rt = epoch * 1_000_000 + base_us + press_us
            t_rel_rt = epoch * 1_000_000 + base_us + rel_us + step_us
            r8_b.feed(
                ev(tg.EV_KEY, 0x2C4, 1, t_press_rt // 1_000_000, t_press_rt % 1_000_000)
                + ev(tg.EV_KEY, 0x2C7, 1, t_press_rt // 1_000_000, t_press_rt % 1_000_000)
                + syn(t_press_rt // 1_000_000, t_press_rt % 1_000_000),
                now=(base_us + read_us) / 1_000_000,
                realtime_now=epoch + (base_us + read_us + step_us) / 1_000_000,
                device_id=dev,
            )
            r8_b.feed(
                ev(tg.EV_KEY, 0x2C7, 0, t_rel_rt // 1_000_000, t_rel_rt % 1_000_000)
                + syn(t_rel_rt // 1_000_000, t_rel_rt % 1_000_000),
                now=(base_us + rel_us) / 1_000_000,
                realtime_now=epoch + (base_us + rel_us + step_us) / 1_000_000,
                device_id=dev,
            )
        self.assertEqual(r8_stops, [])

        # R9-L1: +0.25s step followed by an hour of steady ticks still fires STOP on a 1.4s hold read 0.3s late.
        l1_stops = []
        l1_b = tg.GamepadBridge(on_stop=lambda e: (l1_stops.append(e) or True), stop_hold_s=1.2)
        l1_b.set_clock_monotonic("gp_r9_l1", False, now=100.00, realtime_now=epoch + 100.00)
        l1_b.tick(100.05, realtime_now=epoch + 100.30)
        l1_b.tick(3700.00, realtime_now=epoch + 3700.25)
        l1_b.feed(
            ev(tg.EV_KEY, 0x2C4, 1, epoch + 3700, 250_000)
            + ev(tg.EV_KEY, 0x2C7, 1, epoch + 3700, 250_000)
            + syn(epoch + 3700, 250_000),
            now=3700.30,
            realtime_now=epoch + 3700.55,
            device_id="gp_r9_l1",
        )
        l1_b.feed(
            ev(tg.EV_KEY, 0x2C7, 0, epoch + 3701, 650_000) + syn(epoch + 3701, 650_000),
            now=3701.40,
            realtime_now=epoch + 3701.65,
            device_id="gp_r9_l1",
        )
        self.assertEqual(len(l1_stops), 1)

        # R7-7: P2 pressed or released inside an unfired STOP chord emits matched down/up events.
        p2_events = []
        p2_b = tg.GamepadBridge(on_action=p2_events.append, on_stop=lambda _e: True, stop_hold_s=1.2)
        p2_b.feed(ev(tg.EV_KEY, 0x2C4, 1) + ev(tg.EV_KEY, 0x2C7, 1) + SYN, now=1.0)
        p2_b.feed(ev(tg.EV_KEY, 0x2C5, 1) + SYN, now=1.1)
        p2_b.feed(ev(tg.EV_KEY, 0x2C4, 0) + ev(tg.EV_KEY, 0x2C7, 0) + SYN, now=1.2)
        p2_b.feed(ev(tg.EV_KEY, 0x2C5, 0) + SYN, now=1.3)
        self.assertEqual([e["phase"] for e in p2_events if e["action"] == "edit_precision_hold"], ["down", "up"])
        p2_events.clear()
        p2_b.feed(ev(tg.EV_KEY, 0x2C5, 1) + SYN, now=2.0)
        p2_b.feed(ev(tg.EV_KEY, 0x2C4, 1) + ev(tg.EV_KEY, 0x2C7, 1) + SYN, now=2.1)
        p2_b.feed(ev(tg.EV_KEY, 0x2C5, 0) + SYN, now=2.2)
        p2_b.feed(ev(tg.EV_KEY, 0x2C4, 0) + ev(tg.EV_KEY, 0x2C7, 0) + SYN, now=2.3)
        self.assertEqual([e["phase"] for e in p2_events if e["action"] == "edit_precision_hold"], ["down", "up"])

        # R3 New: deferred taps never survive STOP (pressed during STOP or pressed before STOP).
        events = []
        b2 = tg.GamepadBridge(on_action=events.append)
        b2.set_stopped(True)
        b2.feed(ev(tg.EV_KEY, 0x2C7, 1) + SYN, now=1.0)
        b2.set_stopped(False)
        b2.feed(ev(tg.EV_KEY, 0x2C7, 0) + SYN, now=1.1)
        self.assertEqual([e for e in events if e["action"] == "toggle_gesture_bridge"], [])
        # Pre-STOP press cleared by STOP must also not fire after clear.
        b2.feed(ev(tg.EV_KEY, 0x2C7, 1) + SYN, now=2.0)
        b2.set_stopped(True)
        b2.set_stopped(False)
        b2.feed(ev(tg.EV_KEY, 0x2C7, 0) + SYN, now=2.1)
        self.assertEqual([e for e in events if e["action"] == "toggle_gesture_bridge"], [])
        # M4 (R4): split evdev frames buffered before OR during STOP never fire after clear.
        b2.feed(ev(tg.EV_KEY, 0x2C7, 1), now=2.5)
        b2.set_stopped(True)
        b2.set_stopped(False)
        b2.feed(SYN + ev(tg.EV_KEY, 0x2C7, 0) + SYN, now=2.6)
        self.assertEqual([e for e in events if e["action"] == "toggle_gesture_bridge"], [])
        b2.set_stopped(True)
        b2.feed(ev(tg.EV_KEY, 0x2C7, 1), now=2.7)
        b2.set_stopped(False)
        b2.feed(SYN + ev(tg.EV_KEY, 0x2C7, 0) + SYN, now=2.8)
        self.assertEqual([e for e in events if e["action"] == "toggle_gesture_bridge"], [])
        # Split-frame P2 buffered across STOP must not emit spurious edit_precision_hold.
        b2.feed(ev(tg.EV_KEY, 0x2C5, 1), now=2.85)
        b2.set_stopped(True)
        b2.set_stopped(False)
        b2.feed(SYN, now=2.9)
        self.assertEqual([e for e in events if e["action"] == "edit_precision_hold"], [])
        self.assertFalse(b2.precision_held)
        # Fresh press+release after STOP clears works normally.
        b2.feed(ev(tg.EV_KEY, 0x2C7, 1) + SYN, now=3.0)
        b2.feed(ev(tg.EV_KEY, 0x2C7, 0) + SYN, now=3.1)
        self.assertEqual([e["action"] for e in events], ["toggle_gesture_bridge"])

        # M3 (R4+R5): StopStateMonitor starts fail-closed until first successful negative probe,
        # stays fail-closed on disk EIO errors, and returns cached state immediately without blocking.
        import threading
        release = threading.Event()

        def _gated_positive(path):
            if str(path).startswith("/run/"):
                raise FileNotFoundError(errno.ENOENT, "absent", str(path))
            release.wait(timeout=1.0)
            return None

        with mock.patch.object(kiosk_contract.os, "lstat", _gated_positive):
            mon_pos = kiosk_contract.StopStateMonitor(hardware="/nonexistent/STOP", verify_wait=0.05, disk_wait=0.5, interval=0.1)
            mon_pos.start()
            try:
                self.assertTrue(mon_pos.is_stopped())
                self.assertFalse(mon_pos.is_verified())
                release.set()
                deadline = time.monotonic() + 0.5
                while not mon_pos.is_verified() and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(mon_pos.is_stopped())
                self.assertTrue(mon_pos.is_verified())
            finally:
                release.set()
                mon_pos.stop()

        def _absent(path):
            raise FileNotFoundError(errno.ENOENT, "absent", str(path))

        with mock.patch.object(kiosk_contract.os, "lstat", _absent):
            mon_neg = kiosk_contract.StopStateMonitor(hardware="/nonexistent/STOP", verify_wait=0.05, disk_wait=0.1, interval=0.1)
            mon_neg.start()
            try:
                deadline = time.monotonic() + 0.5
                while mon_neg.is_stopped() and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertFalse(mon_neg.is_stopped())
                self.assertFalse(mon_neg.is_verified())
            finally:
                mon_neg.stop()

        def _slow_lstat(path):
            if str(path).startswith("/run/"):
                raise FileNotFoundError(errno.ENOENT, "absent", str(path))
            time.sleep(0.35)
            raise FileNotFoundError(errno.ENOENT, "absent", str(path))

        with mock.patch.object(kiosk_contract.os, "lstat", _slow_lstat):
            mon = kiosk_contract.StopStateMonitor(hardware="/nonexistent/STOP", verify_wait=0.04, disk_wait=0.08, interval=0.1)
            mon.start()
            try:
                time.sleep(0.15)
                t0 = time.monotonic()
                stopped = mon.is_stopped()
                verified = mon.is_verified()
                elapsed = time.monotonic() - t0
                self.assertLess(elapsed, 0.05)
                self.assertTrue(stopped)
                self.assertFalse(verified)
            finally:
                mon.stop()

        def _eio_lstat(path):
            if str(path).startswith("/run/"):
                raise FileNotFoundError(errno.ENOENT, "absent", str(path))
            raise OSError(errno.EIO, "disk i/o error", str(path))

        with mock.patch.object(kiosk_contract.os, "lstat", _eio_lstat):
            mon_eio = kiosk_contract.StopStateMonitor(hardware="/nonexistent/STOP", verify_wait=0.04, disk_wait=0.08, interval=0.08)
            mon_eio.start()
            try:
                time.sleep(0.25)
                self.assertTrue(mon_eio.is_stopped())
                self.assertFalse(mon_eio.is_verified())
            finally:
                mon_eio.stop()

        # L1 (R3): _safe_clarification validates optional question, missing_fields, and bool flags.
        import kiosk_intent
        base_cand = {"index": 1, "id": "studio:music", "label": "Compose music", "category": "audio",
                     "summary": "Loop", "canonical_prompt": "Create a dreamy instrumental loop at 88 BPM for 12 seconds"}
        base_clar = {"draft_id": "a" * 24, "round": 1, "candidates": [base_cand]}
        self.assertIsNotNone(
            kiosk_intent._safe_clarification({
                **base_clar,
                "question": "Which option?",
                "missing_fields": ["choice"],
                "can_answer_by_voice": True,
                "destructive_warning": False,
            })
        )
        self.assertIsNone(kiosk_intent._safe_clarification({**base_clar, "question": "q" * 361}))
        self.assertIsNone(kiosk_intent._safe_clarification({**base_clar, "missing_fields": ["ok"] * 9}))
        self.assertIsNone(kiosk_intent._safe_clarification({**base_clar, "missing_fields": ["x" * 41]}))
        self.assertIsNone(kiosk_intent._safe_clarification({**base_clar, "can_answer_by_voice": "yes"}))
        self.assertIsNone(kiosk_intent._safe_clarification({**base_clar, "destructive_warning": 1}))

        # Clarification UI (R3): clearing entry text keeps _clarification until explicit _clear_clarification.
        import kiosk_intent_ui

        class _FakeWidget:
            def __init__(self, text=""):
                self._text = text
                self.shown = False
            def get_text(self): return self._text
            def set_text(self, v): self._text = v
            def show(self): self.shown = True
            def hide(self): self.shown = False
            def grab_focus(self): pass

        class _FakeIntent:
            def dismiss_review(self): pass
            class shortcuts:
                @staticmethod
                def discard_pending(): pass

        dlg = object.__new__(kiosk_intent_ui.IntentDialog)
        dlg._review = None
        dlg._clarification = base_clar
        dlg._clarification_message = "1. Compose music"
        dlg._intent = _FakeIntent()
        dlg._cancel_clarification = _FakeWidget()
        dlg.entry = _FakeWidget("")
        dlg._shown = []
        dlg._show = dlg._shown.append
        dlg._controls = lambda: None
        dlg._can_guide = False
        dlg._selection = None
        dlg._version = None
        dlg._edited()
        self.assertEqual(dlg._clarification, base_clar)
        self.assertTrue(dlg._cancel_clarification.shown)
        self.assertEqual(dlg._shown[-1], "1. Compose music")
        dlg._clear_clarification()
        self.assertIsNone(dlg._clarification)
        self.assertFalse(dlg._cancel_clarification.shown)


if __name__ == "__main__":
    unittest.main()
