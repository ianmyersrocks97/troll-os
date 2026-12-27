"""The headless 3D contract, using the real pinned CLI when the local cache is present."""
import copy
import hashlib
import json
import tempfile
import time
from pathlib import Path

import pytest

from scaffold.coordinator.genie_actions import ActionError, portable_recipe, recognize
from scaffold.creative.sculta import model as m
from scaffold.creative.sculta import admission

PLATE = "TEE, make a blue 120 by 80 by 8 mm mounting plate with four 6 mm holes"
REAL = pytest.mark.skipif(not m.available(), reason="No verified local Sculta executable")


def test_compiler_accepts_only_bounded_settings():
    p = recognize(PLATE)
    assert p["action"] == "sculta" and p == portable_recipe(p)
    assert p["params"] == {"shape": "plate", "width": 120, "depth": 80, "height": 8, "holes": 4, "hole": 6,
                           "radius": 4, "color": "#2040C8", "format": "glb"}
    for bad in ({"extra": "go"}, {"width": -1}, {"hole": float("nan")}, {"holes": False}, {"holes": 20000},
                {"shape": "cylinder"}, {"color": "red()"}, {"format": "blend"}, {"filename": "../x.glb"}):
        with pytest.raises(ActionError):
            portable_recipe({**p, "params": {**p["params"], **bad}})
    assert recognize("make this gold with two holes", p)["params"]["holes"] == 2
    assert recognize("make a purple 3d gear with twenty four teeth")["params"]["teeth"] == 24
    assert recognize("make a blue vase 18 cm tall and 9 cm wide")["params"]["diameter"] == 90
    assert recognize("make a 3D cube 50 mm wide")["params"]["depth"] == 50
    with pytest.raises(ActionError):
        recognize("Sculta make a cube; load other scripts")
    with pytest.raises(ActionError):
        recognize("Make a 3D plate with five holes")
    assert recognize("Do not make a 3D mug") is None


@pytest.mark.parametrize("prompt,expected", [
    ("make a 3d box 80 by 60 by 40 in red", dict(width=80, depth=60, height=40)),
    ("make a 3d plate 120 by 80 in blue", dict(width=120, depth=80)),
    ("make a 3d cylinder 60 in diameter and 80 tall", dict(diameter=60, height=80)),
    ("make a 3d mug 80 in diameter", dict(diameter=80)),
    ("make a 3d vase 100 in height", dict(height=100)),
    ("make a 3d vase 80 mm diameter 100 mm tall", dict(diameter=80, height=100)),
    ("make a 3d box 4 in wide 3 in deep 2 in tall", dict(width=101.6, depth=76.2, height=50.8)),
    ("make a box width 80 mm depth 60 mm height 40 mm", dict(width=80, depth=60, height=40)),
    ("make a box width 4 in depth 3 in height 2 in", dict(width=101.6, depth=76.2, height=50.8)),
    ("make a box width 4 in depth 3 in thickness 2 in", dict(width=101.6, depth=76.2, height=50.8)),
    ("make a mug diameter 4 in walls 3 mm", dict(diameter=101.6, wall=3)),
    ("make a plate width 4 in depth 3 in height 1 in holes 2", dict(width=101.6, depth=76.2, height=25.4, holes=2)),
    ("make a plate width 120 depth 80 height 8 hole diameter 6", dict(height=8, hole=6, holes=4)),
    ("make a plate width 120 depth 80 height 2 hole diameter 6", dict(height=2, hole=6, holes=4)),
    ("make a box 4 in by 3 in by 2 in", dict(width=101.6, depth=76.2, height=50.8)),
    ("make a box 4 by 3 by 2 inches in blue", dict(width=101.6, depth=76.2, height=50.8)),
    ("make a box 4 cm by 20 mm by 1 inch", dict(width=40, depth=20, height=25.4)),
])
def test_english_sizes(prompt, expected):
    actual = recognize(prompt)["params"]
    assert expected.items() <= actual.items()


@pytest.mark.parametrize("shape", ["vase", "bowl"])
def test_open_revolve_rejects_excessive_wall(shape):
    with pytest.raises(ActionError, match="wall"):
        recognize("make an 80 mm " + shape + " 100 mm high with 18 mm walls")


def test_change_music_preserves_other_controls():
    original = recognize("make a dreamy 140 bpm instrumental loop for 19 seconds")
    faster = recognize("change the tempo to 150", original)
    assert faster["params"] == dict(mood="dreamy", bpm=150, seconds=19)
    changed = recognize("make it dark for 24 seconds", faster)
    assert changed["params"] == dict(mood="dark", bpm=150, seconds=24)
    assert original["params"]["bpm"] == 140
    with pytest.raises(ActionError):
        recognize("make it purple", original)


def test_release_tampering_rejected(tmp_path):
    pin = json.loads(admission.Path(admission.__file__).with_name("pins.yaml").read_bytes())
    changed = copy.deepcopy(pin)
    changed["tools"]["sculta"]["platforms"]["linux-x86_64"]["binary_sha256"] = "a"*64
    with pytest.raises(ValueError):
        admission.lock(json.dumps(changed))
    file = tmp_path/"binary"
    file.write_bytes(b"broken")
    with pytest.raises(ValueError):
        admission.checked(file, hashlib.sha256(b"original").hexdigest())


@REAL
@pytest.mark.parametrize("shape", m.DEFAULTS)
def test_local_cli_roundtrip(shape, tmp_path):
    import trimesh
    p = m.interpret("make a 3d " + shape)
    assert p["shape"] == shape
    mesh = m.create(p, tmp_path)
    loaded = trimesh.load(mesh, force="mesh", process=False)
    loaded.merge_vertices(merge_tex=True, merge_norm=True)
    assert loaded.is_volume and loaded.body_count == 1
    assert loaded.volume > 0
    assert m.resolve().name in ("sculta", "sculta.exe")


@REAL
def test_real_approved_3d_to_picture_edit_and_reopen(tmp_path):
    from scaffold.coordinator.server import create_app
    from fastapi.testclient import TestClient
    import trimesh
    import io
    from PIL import Image
    import secrets

    token = secrets.token_urlsafe()
    def opened():
        return TestClient(create_app(tmp_path, token=token, use_dbos=False), base_url="http://127.0.0.1:8765",
                          headers={"X-HG-Token": token})

    def ask(text, parent=None):
        data = {"text": text, "data_class": "speech"}
        if parent:
            data["parent_task_id"] = parent
        reply = c.post("/api/comp/intent/plan", json=data)
        assert reply.status_code == 200, reply.text
        v = reply.json()
        assert v["model_calls"] == 0 and v["steps"][0].startswith("Sculta")
        assert text not in reply.text
        confirmation = {"proposal_id": v["t2_proposal"]["id"], "input_modality": "keyboard",
                        "plan_sha256": v["plan_sha256"]}
        r = c.post("/api/comp/intent/confirm", json=confirmation)
        assert r.status_code == 200, r.text
        t = r.json()["task"]
        end = time.monotonic() + 60
        while t["state"] in ("queued", "running") and time.monotonic() < end:
            time.sleep(.1)
            t = c.get("/api/comp/intent/jobs/" + t["id"]).json()["task"]
        assert t["state"] == "done", t["message"]
        result = c.get("/api/comp/intent/jobs/" + t["id"] + "/output")
        assert result.is_success and t["summary"]["engine"] == "Sculta 0.4.7"
        assert hashlib.sha256(result.content).hexdigest() == t["outputs"][0]["sha256"]
        return t, result.content

    with opened() as c:
        t, data = ask(PLATE)
        original = trimesh.load(io.BytesIO(data), file_type="glb", force="mesh", process=False)
        original.merge_vertices(merge_tex=True, merge_norm=True)
        assert original.euler_number == -6 and original.is_volume
        assert original.extents*1000 == pytest.approx([120,8,80], abs=.001)
        new, updated = ask("make it gold with two holes and 10 mm thick", t["id"])
        geometry = trimesh.load(io.BytesIO(updated), file_type="glb", force="mesh", process=False)
        geometry.merge_vertices(merge_tex=True, merge_norm=True)
        assert geometry.euler_number == -2 and geometry.extents*1000 == pytest.approx([120,10,80],abs=.001)
        assert new["parent_task_id"] == t["id"] and new["recipe"]["params"]["color"] == "#FFBE38"
        picture, png = ask("render a 2d preview", new["id"])
        with Image.open(io.BytesIO(png)) as im:
            assert im.format == "PNG" and min(im.size) > 100
            im.verify()
    with opened() as c:
        for task, expected in [(t,data),(new,updated),(picture,png)]:
            assert c.get("/api/comp/intent/jobs/"+task["id"]+"/output").content == expected
