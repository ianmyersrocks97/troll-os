"""The page depends on the Everywhere vocabulary and complete project coverage."""
import json
import unittest

from hand_lab.bundle import HERE, validate_map


class GestureMap(unittest.TestCase):
    def test_map(self):
        guide = json.loads((HERE / "map.json").read_bytes())
        validate_map(guide)
        groups = guide["groups"]
        groups["renamed"] = groups.pop("Everywhere")
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            validate_map(guide)

    def test_missing_exercise(self):
        guide = json.loads((HERE / "map.json").read_bytes())
        guide["groups"]["Everywhere"].pop()
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            validate_map(guide)
