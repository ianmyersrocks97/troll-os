"""Host-side security tests. Only in-memory synthetic targets and a temporary Store."""
from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scaffold.durable.pantheon_guide import Guide, MAX_AGE_NS, DOUBLE_ESC_NS, PREVIEW
from scaffold.runner.test_pantheon_memory import pinned_store


def stats():
    now = time.monotonic()
    return dict(at=now, obs_at=now, cpu=10, gpu=5, temp_c=42, ram_free=12 << 30,
                ram_total=16 << 30, disk_free=80 << 30, disk_total=120 << 30, vram_free=5 << 30,
                vram_total=8 << 30, vram_used=3 << 30, renderSkippedFrames=0,
                outputSkippedFrames=0, outputTotalFrames=0, renderTotalFrames=1000, activeFps=60)


class GuideTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = pinned_store()(Path(tmp.name))
        self.addCleanup(self.store.close)
        self.now = 10**9

    def fresh(self, job="one"):
        g = Guide(self.store, job, clock=lambda: self.now)
        g.update_obs(stats())
        g.grant_fixture(window=True, camera=True)
        return g

    def test_only_one_disposable_preview_even_after_restart(self):
        g = self.fresh()
        step = g.preview()
        self.assertEqual((g.adapter.mode, g.effects), ("Guide", 0))
        self.assertTrue(g.apply(step))
        self.assertEqual((g.effects, g.preview_scene), (1, PREVIEW))
        self.assertEqual(self.store.get("freefall/a2/" + step.effect)["state"], "verified")
        self.assertTrue(g.stopped)
        root = self.store.root
        self.store.close()
        self.store = pinned_store()(root)
        self.addCleanup(self.store.close)
        replay = self.fresh()
        with self.assertRaises(PermissionError):
            replay.apply(replay.preview())
        self.assertEqual(replay.effects, 0)

    def test_guide_background_drive_and_forged_plan(self):
        g = Guide(self.store, "one")
        with self.assertRaises(PermissionError):
            g.preview()
        g = self.fresh()
        step = g.preview()
        for mode in ("Drive", "Background", "Guide"):
            with self.assertRaises(PermissionError):
                g.apply(replace(step, mode=mode))
        with self.assertRaises(PermissionError):
            g.apply(replace(step, intent="start-recording"))
        self.assertEqual(g.effects, 0)

    def test_focus_age_revision_and_marker(self):
        for change in (dict(intent_revision=2), dict(native_marker="other"), dict(peer_marker="other"),
                       dict(captured_ns=self.now-MAX_AGE_NS-1), dict(captured_ns=self.now+1),
                       dict(recording=True), dict(streaming=True), dict(profile="live"),
                       dict(recording=None), dict(intent_revision=True)):
            with self.subTest(change=change):
                g = self.fresh()
                step = g.preview()
                g.observation = replace(g.observation, **change)
                with self.assertRaises(PermissionError):
                    g.apply(step)
                self.assertEqual(g.effects, 0)
                self.assertTrue(g.stopped)
        for change in (dict(focused=False), dict(interrupted=True), dict(window="other"),
                       dict(process="other"), dict(revision=2)):
            g = self.fresh()
            step = g.preview()
            g.observation = replace(g.observation, frame=replace(step.frame, **change))
            with self.assertRaises(PermissionError):
                g.apply(step)
            self.assertEqual(g.effects, 0)

    def test_double_escape_latches_and_revocation(self):
        for trigger in ("double-escape", "window", "camera", "stop"):
            g = self.fresh()
            step = g.preview()
            if trigger == "double-escape":
                g.escape()
                self.now += DOUBLE_ESC_NS + 1
                g.escape()
                self.assertFalse(g.stopped)
                self.now += 1
                g.escape()
            elif trigger == "stop":
                g.stop()
            else:
                g.withdraw(trigger)
            self.assertTrue(g.stopped)
            self.assertEqual((g.releases, g.peer_stops), (1, 1))
            for attempt in range(3):
                with self.assertRaises(PermissionError):
                    g.apply(step)
            g.grant_fixture(window=True, camera=True)
            with self.assertRaises(PermissionError):
                g.apply(step)
            self.assertEqual(g.effects, 0)

    def test_takeover_between_reservation_and_effect(self):
        for trigger in ("focus", "takeover", "camera", "age"):
            g = self.fresh(trigger)
            step = g.preview()
            record = g.adapter._record
            def interrupt(plan, state, native=None):
                record(plan, state, native)
                if state == "dispatched":
                    if trigger == "takeover":
                        g.stop("takeover")
                    elif trigger == "camera":
                        g.withdraw("camera")
                    elif trigger == "age":
                        self.now += MAX_AGE_NS+1
                    else:
                        g.observation = replace(g.observation, frame=replace(step.frame, focused=False))
            with patch.object(g.adapter, "_record", side_effect=interrupt):
                with self.assertRaises(PermissionError):
                    g.apply(step)
            self.assertEqual(g.effects, 0)
            self.assertEqual(self.store.get("freefall/a2/" + step.effect)["state"], "unknown")

    def test_obs_pressure_or_stale_reading_stops(self):
        for change in (dict(obs_at=time.monotonic()-5), dict(renderSkippedFrames=1), dict(cpu=95)):
            g = self.fresh()
            step = g.preview()
            new = dict(stats(), renderTotalFrames=1001)
            new.update(change)
            with self.assertRaises((ValueError, PermissionError)):
                g.update_obs(new)
            self.assertTrue(g.stopped)
            with self.assertRaises(PermissionError):
                g.apply(step)
            self.assertEqual(g.effects, 0)


if __name__ == "__main__":
    unittest.main()
