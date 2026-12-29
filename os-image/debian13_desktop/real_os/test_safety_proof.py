"""The proof itself can fail (lane S): with no facts, broken steps or time limits no part may pass. No virtual PC is started.
python3 -B -m unittest test_safety_proof"""
import ast
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
if sys.platform == "win32":
    raise unittest.SkipTest("needs Linux")
sys.path.insert(0, str(HERE / "proof"))
import safety_proof as sp  # noqa: E402

GUEST = (HERE / "proof/usr/libexec/hexgenie/test/safety-guest.py").read_text("utf-8")


class CanFail(unittest.TestCase):
    def results(self, row):
        """Every check of every part when each start ended like this."""
        out = {}
        with tempfile.TemporaryDirectory() as t:
            def boot(name, *a, **k):
                return {"name": name, "ended": "too long", "seconds": 1, "grub": "", "graphics": None, "health": None, "rescue": [], "first": [], "moved": [], "colours": 0, **row}
            with mock.patch.multiple(sp, boot=boot, WORK=Path(t), update_file=lambda breaks: (Path(t, "u"), "nvme", "X")), \
                 mock.patch.multiple(sp.B, installed=lambda *a, **k: Path(t, "x"), qemu_tool=lambda *a: None), mock.patch.object(sp.subprocess, "run"):
                for name, part in sp.PARTS.items():
                    facts = dict(row["facts"])
                    if name == "backup":
                        facts |= {"key": "A" * 30, "key2": "B" * 30}
                    row = {**row, "facts": facts}
                    out[name] = part(None, None)[0]
        return out

    def test_nothing_known_is_nothing_passed(self):
        for facts in ({}, dict(sp.FAIL), {k: {"broken": "x"} for k in re.findall(r'R\["(\w+)"\]|step\("(\w+)"', GUEST) for k in k if k}):
            for part, checks in self.results({"facts": facts}).items():
                self.assertEqual([k for k, v in checks.items() if v], [], part)

    def test_a_cut_after_every_rename(self):
        """A pretend PC with the right behaviour passes. One that starts in between, or skips a rename, does not."""
        self.assertEqual(sp.MOVES, 2 * len(re.search(r"^PARTS = \((.*?)\)", (HERE / "overlay/usr/libexec/hexgenie/troll-backup.py").read_text("utf-8"), re.M)[1].split(",")))
        def run(undo, starts=False, skip=0):
            left = list(range(sp.MOVES))
            def boot(name, *a, **k):
                row = {"ended": "seen", "first": [], "moved": [], "rescue": [], "health": None, "facts": dict(sp.FAIL), "grub": "default=rescue"}
                if name.endswith("-start"):
                    return {**row, "ended": "off", "first": ["restore_waiting"], "health": {"pass": True} if starts else None}
                if name.endswith("0"):
                    n = sp.MOVES if undo else 1
                    row["moved"] = [["on", str(i)] for i in range(n)]
                    del left[:0 if undo else 1]
                elif left:
                    row["moved"] = [["back" if undo else "on", str(left.pop(0))]]; del left[:skip]
                else:
                    row["rescue"] = [{"job": 5, "ok": True}]
                return row
            with mock.patch.object(sp, "boot", boot):
                return all(sp.cut_restore("x", None, None, None, "key", sp.MOVES if undo else 1, undo)[0].values())
        for undo in (False, True):
            self.assertTrue(run(undo))
            self.assertFalse(run(undo, starts=True))
            self.assertFalse(run(undo, skip=1))

    def test_silence_is_not_a_refusal(self):
        row = lambda **k: {"facts": {"x": k}}
        self.assertTrue(sp.refused(row(ran=True, code=0, says='{"ok": false}'), "x"))
        self.assertTrue(sp.refused(row(ran=True, code=1, says="PermissionError: [Errno 13]"), "x"))
        for bad in (row(ran=True, code="timeout", says=""), row(ran=False, code=127, says="PermissionError"), row(ran=True, code=0, says='{"ok": true}'),
                    row(ran=True, code=1, says="No such file"), {"facts": {}}):
            self.assertFalse(sp.refused(bad, "x"))

    def test_both_halves_speak_about_the_same_things(self):
        """Every fact the outside half wants is made by the inside half, so no check can fail only because of a wrong name."""
        host = (HERE / "proof/safety_proof.py").read_text("utf-8")
        made = {k for pair in re.findall(r'R\["(\w+)"\]|step\("(\w+)"', GUEST) for k in pair if k} | {"core", "trollie", "network", "desktop"} | {"backup_check"}
        wanted = set(sp.UP)
        for call in re.findall(r"true\((?:a|b|d|z), ([^)]*)\)", host):
            wanted |= set(re.findall(r'"(\w+)"', call))
        wanted |= set(re.findall(r'\b[fgx]\.get\("(\w+)"\)', host))
        self.assertEqual(wanted - made, set())
        parts = set(re.findall(r'"([a-z-]+)": \w+', GUEST[GUEST.index("PARTS = {"):GUEST.index("def main")]))
        asked = set(re.findall(r'boot\([^,]+(?: \+ "\d")?, \w+, other, "([a-z-]+)"', host))
        self.assertEqual(asked - parts, {"never-picture", "cut-restore"})             # the screen's own part, and rescue-cuts.py
        ast.parse(GUEST)


if __name__ == "__main__":
    unittest.main()
