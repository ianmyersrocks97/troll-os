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


def real_moves(undo):
    """What the test copy of the rescue screen says about a real restore, or about undoing one, on folders of our own."""
    import json
    import os
    import sys as sys_
    sys_.path.insert(0, str(HERE / "overlay/usr/libexec/hexgenie"))
    import troll_safe as safe
    source = (HERE / "proof/usr/libexec/hexgenie/test/rescue-cuts.py").read_text("utf-8").replace("Path(__file__).resolve().parent.parent", repr(str(HERE / "overlay/usr/libexec/hexgenie")))
    tool, said = {"__name__": "cuts"}, []
    exec(compile(source, "rescue-cuts.py", "exec"), tool)
    with tempfile.TemporaryDirectory() as t, mock.patch.object(safe, "tell", said.append), mock.patch.object(tool["time"], "sleep"), mock.patch.object(os, "sync"), mock.patch.object(os, "fsync"):
        backup = tool["rescue"].backup
        backup.move, backup.finish_restore = tool["slow"](backup.move, backup.finish_restore)
        for p in backup.PARTS:
            for at, who in ((Path(t, p), "old"), (Path(t, "restore.part/all", p), "new")):
                at.mkdir(parents=True); (at / "passwd").write_text(who)
        for d in ("etc", "var"):
            Path(t, "system", d, "work").mkdir()
        safe.save(Path(t, "restore.json"), {"aside": "before-restore-1"})
        if undo:
            with mock.patch.object(backup.os, "unlink"), mock.patch.object(backup.shutil, "rmtree"), mock.patch.object(backup.os, "makedirs", lambda p, *a, **k: Path(p).mkdir(parents=True, exist_ok=True)):
                backup.finish_restore(t)
            said.clear()
        backup.finish_restore(t, undo)
    return [json.loads(x.partition("HX_TROLL_MOVED:")[2]) for x in said if x.startswith("HX_TROLL_MOVED:")]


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
        self.assertEqual(sp.PLACES, ast.literal_eval("(" + re.search(r"^PARTS = \((.*?)\)", (HERE / "overlay/usr/libexec/hexgenie/troll-backup.py").read_text("utf-8"), re.M)[1] + ")"))
        def run(undo, starts=False, skip=0, wrong=lambda moves: None):
            way = real_moves(False) + (real_moves(True) if undo else [])
            wrong(way)
            left = way[sp.MOVES if undo else 1:]
            def boot(name, *a, **k):
                row = {"ended": "seen", "first": [], "moved": [], "rescue": [], "health": None, "facts": dict(sp.FAIL), "grub": "default=rescue"}
                if name.endswith("-start"):
                    return {**row, "ended": "off", "first": ["restore_waiting"], "health": {"pass": True} if starts else None}
                if name.endswith("0"):
                    row["moved"] = way[:sp.MOVES if undo else 1]
                elif left:
                    row["moved"] = [left.pop(0)]; del left[:skip]
                else:
                    row["rescue"] = [{"job": 5, "ok": True}]
                return row
            with mock.patch.object(sp, "boot", boot):
                return all(sp.cut_restore("x", None, None, None, "key", sp.MOVES if undo else 1, undo)[0].values())
        for undo in (False, True):
            self.assertTrue(run(undo))
            self.assertFalse(run(undo, starts=True))
            self.assertFalse(run(undo, skip=1))
            def swapped(m): m[1], m[2] = m[2], m[1]
            def other_path(m): m[-1][1] = "live/home/elsewhere"
            def lost(m): m[-1][2]["home"]["live"] = None
            def somebody_else(m): m[-1][2]["system/etc/upper"]["live"] = "another account"
            def two_places(m): m[-1][2]["home"]["staged" if not undo else "aside"] = "x"
            def mixed_up(m):
                for row in m: row[2]["home"] = {k: v and "the same" for k, v in row[2]["home"].items()}
            for wrong in (swapped, other_path, lost, somebody_else, two_places, mixed_up):
                self.assertFalse(run(undo, wrong=wrong), (undo, wrong.__name__))

    def test_a_restored_pc_is_still_itself(self):
        pc = lambda *ids: [{"facts": {"machine": i}} for i in ids]
        old, new = {"machine": "a" * 32}, "b" * 32
        self.assertTrue(sp.own_identity(old, pc(new, new)))
        for rows in (pc("a" * 32), pc(new, "c" * 32), pc(new, None), pc(None), []):
            self.assertFalse(sp.own_identity(old, rows), rows)
        self.assertFalse(sp.own_identity({}, pc(new)))

    def test_what_begins_after_stop(self):
        """Made from a real run: a job without the product's conditions lived for 0.4 seconds, everything else was held."""
        no = {"ok": False, "why": "STOP is on. Clear STOP first."}
        good = {"pressed": True, "backup_runs": True, "whole": True, "job_gone": True, "tries": 49, "ran": {"cond": [], "bare": [5.95]}, "asked": 98, "journal": 30, "begun": [], "wish_written": [], "left": [],
                "lived": [[5.99, 0.42, "sleep 9000 "], [29.21, None, "/usr/lib/systemd/systemd-executor "]], "action": [[0.34, no, 15.6], [0.79, no, 15.4]]}
        self.assertTrue(sp.nothing_began(good))
        for bad in ({"ran": {"cond": [1.0], "bare": []}}, {"ran": {}}, {"begun": [[1, "troll-backup.service", "Starting"]]}, {"wish_written": [1]}, {"left": ["hx-bare-1.service"]}, {"lived": [[5.9, None, "sleep 9000 "]]}, {"lived": None},
                    {"journal": 0}, {"tries": 3}, {"pressed": False}, {"backup_runs": False}, {"job_gone": False}, {"action": []}, {"action": [[0, no, 1], [1, {"ok": True}, 1]]}, {"action": [[0, no, 1], [1, {"broken": "timeout"}, 1]]}):
            self.assertFalse(sp.nothing_began({**good, **bad}), bad)
        clear = {"window": "(true, 'Clear STOP')", "off": True, "still_off": True, "late": [], "clearing_left": False}
        self.assertTrue(sp.signs_went(clear))
        for bad in ({"window": ""}, {"off": False}, {"still_off": False}, {"late": [[3, ["core"]]]}, {"late": None}, {"clearing_left": True}):
            self.assertFalse(sp.signs_went({**clear, **bad}), bad)

    def test_silence_is_not_a_refusal(self):
        row = lambda **k: {"facts": {"x": k}}
        self.assertTrue(sp.refused(row(ran=True, code=0, says='{"ok": false}'), "x"))
        self.assertTrue(sp.refused(row(ran=True, code=1, says="PermissionError: [Errno 13]"), "x"))
        for bad in (row(ran=True, code="timeout", says=""), row(ran=False, code=127, says="PermissionError"), row(ran=True, code=0, says='{"ok": true}'),
                    row(ran=True, code=1, says="No such file"), {"facts": {}}):
            self.assertFalse(sp.refused(bad, "x"))

    def test_stop_is_timed_from_the_key(self):
        good = dict.fromkeys(("kill_sent", "process_gone", "own_mark", "core_mark", "saved", "core_settled", "systemd_says_so", "page_updated"), 0.25)
        self.assertTrue(sp.in_seconds(good) and sp.in_seconds({**good, "own_mark": 0}))
        for bad in (None, {}, {**good, "own_mark": -0.001}, {**good, "own_mark": 15}, {**good, "own_mark": None}, {**good, "own_mark": True},
                    {**good, "other": 1}, {k: v for k, v in good.items() if k != "core_mark"}):
            self.assertFalse(sp.in_seconds(bad), bad)

    def test_the_kill_and_the_exit_come_from_the_kernel(self):
        tool = {"re": re}
        exec(GUEST[GUEST.index("def traced("):GUEST.index("def timed_stop")], tool)
        rows = ["# tracer: nop", " troll-stop-12 [001] d..2.  50.100000: signal_generate: sig=9 errno=0 code=128 comm=sleep pid=770 grp=1 res=0",
                " troll-stop-12 [001] d..2.  50.250000: signal_generate: sig=9 errno=0 code=128 comm=sleep pid=77 grp=1 res=0",
                " troll-stop-12 [001] d..2.  50.900000: signal_generate: sig=9 errno=0 code=128 comm=sleep pid=77 grp=1 res=0",
                " sleep-77 [000] .....  51.500000: sched_process_exit: comm=sleep pid=77 prio=120"]
        self.assertEqual(tool["traced"](rows, 77), {"kill_sent": 50.25, "process_gone": 51.5})
        self.assertEqual(tool["traced"](rows, 7), {})

    def test_who_made_a_mark_comes_from_the_kernel(self):
        tool = {"re": re}
        exec(GUEST[GUEST.index("def writers(rows, began):"):GUEST.index("def awake():")], tool)
        rows = ['# tracer: nop', ' troll-stop.py-812     [001] ...1.   107.250000: hx_open: (do_sys_openat2+0x0/0x100) name="/var/lib/troll-os/STOP" flags=0x80241',
                '  python3 -B x-9 [000] .....   108.5: hx_move: (do_renameat2+0x0/0x5) from="/var/lib/hexgenie/STOP.ab" name="/var/lib/hexgenie/STOP"',
                ' troll-stop.py-812 [001] ..... 109.000000: hx_gone: (do_unlinkat+0x0/0x1) name="/var/lib/troll-os/STOP"',
                *(f' troll-stop.py-812 [001] ..... {109 + n / 2}00000: hx_gone: (do_unlinkat+0x0/0x1) name="/var/lib/troll-os/STOP"' for n in range(1, 9))]
        self.assertEqual(tool["writers"](rows, 100), [[7.25, "made", "troll-stop.py", "/var/lib/troll-os/STOP"], [8.5, "renamed", "python3 -B x", "/var/lib/hexgenie/STOP"],
                                                       [9.0, "removed", "troll-stop.py", "/var/lib/troll-os/STOP"]])

    def test_the_key_brings_its_own_time(self):
        import os
        import struct
        import time
        source = GUEST[GUEST.index("def when_pressed"):GUEST.index("def marks()")]
        end, other = os.pipe()
        clock, tool = [], {"os": os, "struct": struct, "threading": __import__("threading"), "select": __import__("select"), "time": time,
                           "fcntl": mock.Mock(ioctl=lambda *a: clock.append(a))}
        tool["Path"] = lambda _: mock.Mock(glob=lambda _: ["event0"])
        with mock.patch.object(os, "open", lambda *_: end):
            exec(compile(source, "when_pressed", "exec"), tool)
            at = tool["when_pressed"]()
        self.assertEqual(clock, [(end, 0x400445A0, struct.pack("i", time.CLOCK_MONOTONIC))])
        os.write(other, struct.pack("qqHHi", 5, 0, 1, 30, 1) + struct.pack("qqHHi", 7, 250000, 1, 1, 1))
        for _ in range(100):
            if at: break
            time.sleep(0.02)
        self.assertEqual(at, [7.25])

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
