"""The god-maker: stops until the right pictures were looked at, never overwrites a god, keeps off a busy card, and really rigs and packs."""
import json
import os
import shutil
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scaffold.adapters_factory.media_3d import sha256_file
from scaffold.exec_graph import god_driver as D
from scaffold.exec_graph import graph as G

sys.path.insert(0, str(D.PIPELINE))
import make_god  # noqa: E402

GOD = json.loads((Path(__file__).parent / "examples/god.json").read_text(encoding="utf-8"))
DRIVERS = {"pantheon-3d": D.driver()}


@pytest.fixture
def god(tmp_path, monkeypatch):
    """A graph in its own folder, with stages that only leave a file behind."""
    art = tmp_path / "art/brigid"
    art.mkdir(parents=True)
    (art / "front.png").write_bytes(b"front")
    monkeypatch.setattr(D, "ART", tmp_path / "art")
    ran = []

    def stage(name, python, job):
        ran.append(name)
        (job / f"{name}.txt").write_text(json.loads((job / "job.json").read_text())["look"])
        (job / "sheet.png").write_bytes(b"sheet")
    monkeypatch.setattr(D, "stage", stage)
    g = json.loads(json.dumps(GOD))
    g["agent"]["sandbox_root"] = str(tmp_path / "run")
    (tmp_path / "run").mkdir()
    return g, ran, tmp_path / "run"


def code(run):
    return sha256_file(run / "steps/n1_pictures/pictures.zip")[:12]


def test_nothing_is_built_before_somebody_looked(god):
    g, ran, run = god
    with pytest.raises(RuntimeError, match="LOOK_AT_THIS"):
        G.run(g, DRIVERS)
    G.set_param(g, "seen", "0" * 12)
    with pytest.raises(RuntimeError, match=code(run)):
        G.run(g, DRIVERS)
    assert ran == ["pictures"]
    G.set_param(g, "seen", code(run))
    assert G.run(g, DRIVERS)["reused"] == ["n1_pictures"]
    assert ran == ["pictures", "meshes", "body", "pack"] and g["status"] == "completed"
    with zipfile.ZipFile(run / "steps/n5_pack/pack.zip") as z:
        assert {"job.json", "pictures.txt", "meshes.txt", "body.txt", "pack.txt"} <= set(z.namelist())


def test_an_old_yes_does_not_cover_new_pictures(god):
    g, ran, run = god
    with pytest.raises(RuntimeError):
        G.run(g, DRIVERS)
    G.set_param(g, "seen", code(run))
    G.run(g, DRIVERS)
    G.set_param(g, "look", "a completely different goddess in red")
    with pytest.raises(RuntimeError, match="LOOK_AT_THIS"):
        G.run(g, DRIVERS)
    assert ran == ["pictures", "meshes", "body", "pack", "pictures"]


@pytest.mark.parametrize("key,bad", [("name", "../zeus"), ("name", "con"), ("item", "a/b"), ("look", "short"), ("look", "a line\nand another line"), ("body", "golem"),
                                     ("body", "poseidon"), ("seed", -1), ("seen", "yes")])
def test_bad_words_are_refused(god, key, bad):
    g, ran, _ = god
    with pytest.raises(G.GraphError):
        G.set_param(g, key, bad)
        G.run(g, DRIVERS)
    assert not ran


def test_the_24_gods_cannot_be_replaced(god):
    g, ran, _ = god
    G.set_param(g, "name", "zeus")
    with pytest.raises(G.GraphError, match="already exists"):
        G.run(g, DRIVERS)
    assert not ran


def test_the_file_cannot_call_the_card_repeatable(god, tmp_path):
    g, _, run = god
    with pytest.raises(RuntimeError):
        G.run(g, DRIVERS)
    G.set_param(g, "seen", code(run))
    G.run(g, DRIVERS)
    for n in g["nodes"]:
        n["layer3_execution"]["deterministic"] = True
    with pytest.raises(G.GraphError, match="not repeatable"):
        G.Skills(tmp_path / "skills", DRIVERS).crystallize(g, "skill.daedalus.god", "New god", ["make a god"])


def test_a_failed_stage_says_why_and_the_next_run_starts_clean(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "PIPELINE", tmp_path)
    (tmp_path / "make_god.py").write_text("import sys; sys.exit('the graphics card is in use by somebody')")
    job = tmp_path / "step/job"
    job.mkdir(parents=True)
    with pytest.raises(RuntimeError, match="in use by somebody"):
        D.stage("meshes", Path(sys.executable), job)
    (job / "half.glb").write_bytes(b"half")
    assert not list(D._fresh(tmp_path / "step").iterdir())


def test_busy_reads_both_ledger_styles(tmp_path):
    now = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
    at = lambda hours: (now - timedelta(hours=hours)).isoformat()
    rows = [{"ts": at(3), "writer": "done", "action": "job-start"}, {"ts": at(2), "writer": "done", "action": "job-done"},
            {"ts": at(1), "writer": "old style", "action": "job-start"}, {"ts": at(1).replace("+00:00", "Z"), "agent": "new style", "event": "job-start"},
            {"ts": at(9), "writer": "forgot to end", "action": "job-start"}, {"ts": at(1), "agent": "talker", "event": "note"}]
    ledger = tmp_path / "ledger.ndjson"
    ledger.write_text("not json\n[1]\n" + "\n".join(map(json.dumps, rows)))
    assert make_god.busy(ledger, now) == ["new style", "old style"]


def test_the_graph_offers_exactly_the_bodies_that_can_be_borrowed():
    gods = json.loads((D.PIPELINE / "gods.json").read_text("utf8"))
    assert GOD["parameters"]["body"]["constraints"]["options"] == make_god.bodies(gods)


@pytest.mark.skipif(not os.environ.get("HIVE_GOD_REAL"), reason="set HIVE_GOD_REAL to a folder with work/<god> and assets: a real rig, face and pack, some minutes")
def test_real_rig_face_and_pack_from_a_finished_mesh(tmp_path):
    """Everything after the card, on Brigid's own mesh under another name."""
    source, job = Path(os.environ["HIVE_GOD_REAL"]), tmp_path / "in/job"
    art, work = source / "assets/pantheon_refs/brigid", source / "pipelines/pantheon_3d/work/brigid"
    base = json.loads((D.PIPELINE / "gods.json").read_text("utf8"))["brigid"]
    (job / "refs/testa").mkdir(parents=True)
    (job / "work/testa/items").mkdir(parents=True)
    shutil.copy(art / "front.png", job / "refs/testa/front.png")
    shutil.copy(work / "mesh.glb", job / "work/testa/mesh.glb")
    shutil.copy(work / "items/quill.glb", job / "work/testa/items/moon_lantern.glb")
    (job / "job.json").write_text(json.dumps({"name": "testa", "item": "moon_lantern", "body": "brigid", "seed": 7}))
    (job / "gods.json").write_text(json.dumps({"testa": {"system": "test", "look": "x", "height": base["height"], "joints": base["joints"],
                                                         "items": {"moon_lantern": {"look": "x", "length": .4}}}}))
    start, body, pack = D._zip(job, tmp_path / "in/approved.zip"), tmp_path / "body", tmp_path / "pack"
    body.mkdir(), pack.mkdir()
    done = DRIVERS["pantheon-3d"]["pack_god"].fn({}, [DRIVERS["pantheon-3d"]["rig_body"].fn({}, [start], body)], pack)
    with zipfile.ZipFile(done) as z:
        pins = json.loads(z.read("pins.json"))
        assert set(pins) == {"testa.glb", "testa-lean.glb"} and all(len(z.read(k)) == p["bytes"] for k, p in pins.items())
