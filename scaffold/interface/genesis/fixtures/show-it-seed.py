"""Fills a throwaway state folder for show-it.browser.test.mjs: pretend models from a pretend site and pretend job times.

usage: show-it-seed.py STATE_DIR   (HIVE_FLIGHT_ROOT must point into a throwaway folder too). No network."""
import hashlib
import random
import sys
from pathlib import Path
from types import SimpleNamespace

from scaffold.learning import flight_recorder
from scaffold.learning.recursive_loop import Signer
from scaffold.learning.self_tune import JOB_ORDER, SelfTuner
from scaffold.scout import door, scout
from scaffold.scout.test_scout import Site, punctuator

state = Path(sys.argv[1]).resolve()
state.mkdir(parents=True, exist_ok=True)
assert str(flight_recorder.root() or "").startswith(str(state.parent)), "a throwaway recorder is required"
signer = Signer(seed=hashlib.sha256(f"focus5-signer:{state}".encode()).digest())   # the key the server derives for this folder

tuner = SelfTuner(state / "self_tune", lambda: signer, busy=lambda: None)
dice = random.Random(1)
tuner.tick()
for n in (40, 60):
    for i in range(n):
        kind, usual = (("rose", 20.0), ("film", 60.0))[i % 2]
        wait = usual * (.5 if tuner.value(JOB_ORDER) else 1) * dice.gauss(1, .1)
        tuner.job_done(kind, 2 + i // 2 % 2, tuner.arm(JOB_ORDER), "ok", wait * 1000, usual * 200)
    assert flight_recorder.flush(60)
    tuner.tick()
assert tuner.next_undo(), tuner.status()
tuner.close()

site = Site()
site.add("test-maker/punctuation-small", punctuator())
site.add("test-maker/punctuation-other", punctuator(extra=b""), downloads=5)
site.add("test-maker/no-licence", punctuator(), cardData={})
door.shutil = SimpleNamespace(disk_usage=lambda p: SimpleNamespace(free=500 * door.GB))   # only in this process


def call(request, *, stop):
    import json
    folder = desk.root / "door"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "request.json").write_text(json.dumps(request), encoding="utf-8")
    return door.serve(folder, handlers=[site])


desk = scout.Scout(state / "scout", lambda: signer, call_door=call)
for text in ("look for new models", "try number 1"):
    desk.run(desk.plan(text)["params"], state, lambda: False)
assert desk.status()["can_keep"], desk.status()
print("seeded")
