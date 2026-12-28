"""The download service of Troll OS: who may ask, whose yes counts, and that nothing half done is ever handed over.

  python -B -m unittest scaffold.scout.test_door_service      (the socket tests need Linux; no test uses the network)
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from scaffold.scout import door, scout
from scaffold.scout.door_service import Service

HANDSFREE_LEVEL = "H1"
CORE, PERSON, REV = 990, 1000, "a" * 40
RAW = b"tiny pretend model"
FILES = [{"name": "model.onnx", "bytes": len(RAW), "hash": "sha256:" + hashlib.sha256(RAW).hexdigest()}]
ITEM = {"repo": "maker/tiny", "revision": REV, "files": FILES}
FETCH = {"asked": True, "do": "fetch", "items": [ITEM]}
SEARCH = {"asked": True, "do": "search", "items": [{"words": "ner", "task": "", "onnx": False}], "budget": 60}


def yes(**other):
    return f"Download {door.exactly(**{**ITEM, **other})} (1 KB, licence MIT) into quarantine."


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home, self.ran, self.ok = Path(tmp.name), [], True
        self.service = Service(self.home, CORE, self.run_door)

    def run_door(self, request, stop):
        """In place of the door's own process."""
        self.ran.append(request)
        if request["do"] != "fetch":
            return {"ok": True, "results": [{"ok": True, "value": []}], "left": request["budget"] - 1}
        target = Path(request["items"][0]["target"])
        target.mkdir(parents=True)
        (target / "model.onnx").write_bytes(RAW)
        if not self.ok:
            return {"ok": True, "results": [{"ok": False, "error": "A downloaded file did not match its published hash."}], "left": 1}
        return {"ok": True, "results": [{"ok": True, "value": {"folder": str(target)}}], "left": 1}

    def refused(self, request):
        with self.assertRaises(door.Refused):
            self.service.answer(request, lambda: False)
        self.assertEqual(self.ran, [])

    def left(self):
        return [p.name for d in ("part", "ready") for p in (self.home / d).iterdir()]


class Yes(Base):
    def test_a_search_needs_a_fresh_yes_and_shares_one_budget(self):
        self.refused(SEARCH)
        self.assertTrue(self.service.hear(door.LOOK))
        for left in (60, 59):
            self.service.answer(SEARCH, lambda: False)
            self.assertEqual(self.ran.pop()["budget"], left)
        with mock.patch("scaffold.scout.door_service.time.monotonic", lambda: time.time() + 1e9):
            self.refused(SEARCH)

    def test_a_download_needs_a_yes_for_exactly_this(self):
        self.refused(FETCH)
        self.service.hear(door.LOOK)
        bigger = [{**FILES[0], "bytes": 99}]
        changed = [{**FILES[0], "hash": "sha256:" + "0" * 64}]
        for other in ({"repo": "maker/other"}, {"revision": "b" * 40}, {"files": bigger}, {"files": changed},
                      {"files": [*FILES, {"name": "config.json", "bytes": 1, "hash": "git-sha1:" + "0" * 40}]}):
            self.service.hear(yes(**other))
            self.refused(FETCH)
        for bad in ({**ITEM, "repo": "../x"}, {**ITEM, "revision": "main"}):
            self.refused({**FETCH, "items": [bad]})
        self.refused({**FETCH, "items": [ITEM, ITEM]})
        self.refused({**FETCH, "do": "delete"})

    def test_a_yes_is_used_up_and_the_core_cannot_choose_the_place(self):
        self.service.hear(yes())
        reply = self.service.answer({**FETCH, "items": [{**ITEM, "target": "/etc", "yes": "x"}]}, lambda: False)
        self.assertEqual(self.ran[0]["items"][0]["yes"], door.yes_for(**ITEM))
        self.assertTrue(Path(self.ran.pop()["items"][0]["target"]).is_relative_to(self.home / "part"))
        folder = Path(reply["results"][0]["value"]["folder"])
        self.assertEqual((folder.parent, (folder / "model.onnx").read_bytes()), (self.home / "ready", RAW))
        self.refused(FETCH)

    def test_a_wrong_hash_or_a_stop_hands_over_nothing(self):
        self.ok = False
        self.service.hear(yes())
        self.assertFalse(self.service.answer(FETCH, lambda: False)["results"][0]["ok"])
        self.assertEqual(self.left(), [])

        def stopped(request, stop):
            Path(request["items"][0]["target"]).mkdir()
            raise InterruptedError
        self.service.run = stopped
        self.service.hear(yes())
        with self.assertRaises(InterruptedError):
            self.service.answer(FETCH, lambda: True)
        self.assertEqual(self.left(), [])

    def test_a_power_cut_leaves_nothing_that_counts(self):
        for folder in ("part", "ready"):
            (self.home / folder / "x").mkdir()
        Service(self.home, CORE, self.run_door)
        self.assertEqual(self.left(), [])

    def test_only_the_two_known_sentences_are_a_yes(self):
        self.assertFalse(self.service.hear("Delete everything"))
        self.assertEqual(self.service.yes, {})


@unittest.skipUnless(sys.platform == "linux", "Linux sockets")
class Line(Base):
    def setUp(self):
        super().setUp()
        self.path, self.uid = str(self.home / "s"), CORE
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(self.path)
        self.server.listen()
        self.addCleanup(self.server.close)
        threading.Thread(target=self.listen, daemon=True).start()
        self.quarantine = self.home / "core/quarantine"
        self.quarantine.parent.mkdir()
        with mock.patch.dict(os.environ, HIVE_SCOUT_DOOR=self.path):
            self.scout = scout.Scout(self.home / "core", lambda: None)

    def listen(self):
        while True:
            try:
                line, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self.service.handle, args=(line, self.uid), daemon=True).start()

    def ask(self, request=None, stop=lambda: False):
        request = request or {**FETCH, "items": [{**ITEM, "target": str(self.quarantine), "yes": "x"}]}
        return self.scout.call_door(request, stop=stop)

    def say(self, uid, text):
        self.uid = uid
        try:
            return door.call(self.path, {"yes": text}, lambda: False, 5)
        except ConnectionError:
            return None
        finally:
            self.uid = CORE

    def settled(self):
        end = time.monotonic() + 5
        while self.left() and time.monotonic() < end:
            time.sleep(.02)
        self.assertEqual(self.left(), [])

    def test_the_whole_way(self):
        self.assertIn("did not approve", self.ask()["error"])
        self.say(CORE, yes())
        self.assertEqual((self.service.yes, self.ran), ({}, []), "the core cannot say yes for the person")
        for uid in (0, 33, 65534):
            self.assertIsNone(self.say(uid, yes()))
        self.assertEqual(self.say(PERSON, yes()), {"ok": True})
        self.assertTrue(self.ask()["results"][0]["ok"])
        self.assertTrue(scout.intact(self.quarantine, FILES))
        self.settled()
        self.uid = PERSON
        self.assertFalse(self.ask(SEARCH)["ok"], "a person's program cannot use the service as the core does")

    def test_stop_and_going_offline_end_a_slow_download(self):
        ended = threading.Event()

        def slow(request, stop):
            while not stop():
                time.sleep(.02)
            ended.set()
            raise InterruptedError
        self.service.run = slow
        self.say(PERSON, yes())
        begun = time.monotonic()
        with self.assertRaises(InterruptedError):
            self.ask(stop=lambda: time.monotonic() - begun > .3)
        self.assertTrue(ended.wait(3))
        self.settled()

        def offline():
            if time.monotonic() - begun > .5:
                raise PermissionError
        ended.clear()
        self.say(PERSON, yes())
        begun = time.monotonic()
        self.scout.may_go_online = offline
        self.assertEqual(self.ask()["error"], scout.OFFLINE)
        self.assertTrue(ended.wait(3))

    def test_broken_slow_or_missing_is_a_plain_sentence(self):
        def broken(request, stop):
            raise ValueError
        self.service.run = broken
        self.say(PERSON, yes())
        self.assertIn("could not do that", self.ask()["error"])
        with mock.patch.object(door, "RUN_SECONDS", -59.5):
            self.service.run = lambda request, stop: time.sleep(2)
            self.say(PERSON, door.LOOK)
            self.assertIn("did not answer in time", self.ask(SEARCH)["error"])
        self.service.handle = lambda line, uid: line.close()
        self.assertIn("broken answer", self.ask()["error"])
        self.server.close()
        os.unlink(self.path)
        self.assertEqual(self.ask()["error"], scout.NO_DOOR)
        self.assertEqual(self.scout.no_door(), scout.NO_DOOR)

    def test_a_wrong_file_from_the_service_is_not_kept(self):
        (self.home / "bad").mkdir()
        (self.home / "bad/model.onnx").symlink_to("/etc/passwd")
        self.service.answer = lambda asked, stop: {"ok": True, "results": [{"ok": True, "value": {"folder": str(self.home / "bad")}}]}
        self.assertIn("broken answer", self.ask()["error"])
        self.assertFalse(self.quarantine.exists())


if __name__ == "__main__":
    unittest.main()
