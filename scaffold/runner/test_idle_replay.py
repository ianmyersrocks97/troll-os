import sys
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scaffold.runner import idle_replay as replay


class RecipeReplay(unittest.TestCase):
    def setUp(self):
        self.trial = replay.Trial()

    def tearDown(self):
        self.assertIs(self.trial.recipe, replay.incumbent)

    def test_paired(self):
        result = self.trial.replay()
        for key in ("completed", "incumbent_pass", "candidate_pass"):
            self.assertEqual(result[key], 30)
        self.assertFalse(result["regressions"])
        self.assertTrue(result["eligible"])
        self.assertFalse(result["promoted"])

    def test_regression(self):
        first = replay.retained()[0]
        result = self.trial.replay(candidate=lambda t: () if t == first else replay.indexed(t))
        self.assertEqual(result["regressions"], [0])
        self.assertFalse(result["eligible"])

    def test_duplicates(self):
        with patch.object(replay, "retained", return_value=(replay.retained()[0],) * 30):
            with self.assertRaises(ValueError):
                self.trial.replay()

    def test_foreground(self):
        candidate = Mock(wraps=replay.indexed)
        with self.assertRaises(InterruptedError):
            self.trial.replay(candidate=candidate, foreground=lambda: candidate.call_count == 3)
        self.assertEqual(candidate.call_count, 3)

    def test_deadline(self):
        with self.assertRaises(InterruptedError):
            self.trial.replay(seconds=0)

    def test_failed_candidate_rolls_back(self):
        with self.assertRaises(RuntimeError):
            self.trial.replay(candidate=Mock(side_effect=RuntimeError("injected")))
