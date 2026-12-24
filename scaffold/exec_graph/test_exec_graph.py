"""Behaviour of the execution graph: order, partial re-run, refusal of code, crash safety, receipt, zero-model skills."""
import json
import time
from pathlib import Path

import pytest

from scaffold.exec_graph import graph as G
from scaffold.exec_graph.blender_driver import Blender

ROSE = json.loads((Path(__file__).parent / "examples/rose.json").read_text(encoding="utf-8"))
CALLS: list = []


def _fake(kind):
    def fn(args, inputs, out):
        CALLS.append(kind)
        path = out / f"{kind}.txt"
        path.write_text(json.dumps([args, [p.read_text() for p in inputs]], sort_keys=True))
        return path
    return fn


DRIVERS = {"blender-headless-mcp": {n: G.Action(_fake(k), True) for n, k in (
    ("create_rose_petals", "petals"), ("set_principled_bsdf", "color"), ("bpy.ops.export_scene.gltf", "glb"))}}
N1, N2, N3 = (n["node_id"] for n in ROSE["nodes"])


@pytest.fixture
def rose(tmp_path):
    CALLS.clear()
    g = json.loads(json.dumps(ROSE))
    g["agent"]["sandbox_root"] = str(tmp_path)
    return g


def test_only_the_changed_part_runs_again(rose):
    assert G.run(rose, DRIVERS)["ran"] == [N1, N2, N3]
    assert G.run(rose, DRIVERS) == {"ran": [], "reused": [N1, N2, N3]}
    assert G.set_param(rose, "petal_color", "#0000FF") == [N2, N3]
    assert [n["state"]["status"] for n in rose["nodes"]] == ["done", "stale", "stale"]
    assert G.run(rose, DRIVERS) == {"ran": [N2, N3], "reused": [N1]}
    assert G.set_command(rose, N1, "create_rose_petals(count={{petal_count}}, golden_angle=90.0)", DRIVERS) == [N1, N2, N3]
    assert G.run(rose, DRIVERS)["ran"] == [N1, N2, N3]
    rose["parameters"]["petal_color"]["value"] = "#00FF00"  # edited by hand, behind set_param's back
    assert G.run(rose, DRIVERS)["ran"] == [N2, N3]


def test_a_damaged_or_missing_file_is_made_again(rose, tmp_path):
    G.run(rose, DRIVERS)
    assert G.receipt(rose)["status"] == "completed"
    (tmp_path / "steps" / N2 / "color.txt").write_text("damaged")
    r = G.receipt(rose)
    assert r["status"] == "draft" and [s["status"] for s in r["steps"]] == ["done", "stale", "stale"]
    assert G.run(rose, DRIVERS)["ran"] == [N2, N3]
    rose["nodes"][0]["state"]["artifact_uri"] = Path(__file__).as_uri()  # outside the sandbox
    rose["nodes"][0]["state"]["artifact_sha256"] = G.sha256_file(__file__)
    assert N1 in G.run(rose, DRIVERS)["ran"]


@pytest.mark.parametrize("edit,stale", [
    (lambda g: g["parameters"]["petal_count"].update(value=20), [N1, N2, N3]),
    (lambda g: g["parameters"]["petal_color"].update(value="#0000FF"), [N2, N3]),
    (lambda g: g["nodes"][0]["layer3_execution"].update(command_template="create_rose_petals(count={{petal_count}}, golden_angle=90.0)"), [N1, N2, N3]),
    (lambda g: g["nodes"][2].update(depends_on=[N1]), [N3])])
def test_run_receipt_and_skills_agree_after_a_hand_edit(rose, tmp_path, edit, stale):
    G.run(rose, DRIVERS)
    edit(rose)
    r = G.receipt(rose)
    assert r["status"] == "draft" and [s["node_id"] for s in r["steps"] if s["status"] == "stale"] == stale
    with pytest.raises(G.GraphError):
        G.Skills(tmp_path / "skills", DRIVERS).crystallize(rose, "skill.daedalus.rose", "3D Rose", ["make a 3D rose"])
    assert G.run(rose, DRIVERS)["ran"] == stale and G.receipt(rose)["status"] == "completed"


def test_stop_and_failure_keep_finished_work(rose):
    assert G.run(rose, DRIVERS, should_stop=lambda: bool(CALLS))["ran"] == [N1] and rose["status"] == "draft"

    def boom(*_):
        raise RuntimeError("no disk")
    actions = DRIVERS["blender-headless-mcp"]
    with pytest.raises(RuntimeError):
        G.run(rose, {"blender-headless-mcp": {**actions, "set_principled_bsdf": G.Action(boom, True)}})
    assert rose["status"] == "failed" and "no disk" in G.receipt(rose)["steps"][1]["error"]
    assert G.run(rose, DRIVERS) == {"ran": [N2, N3], "reused": [N1]}


def test_a_crash_never_leaves_later_steps_looking_finished(rose):
    G.run(rose, DRIVERS)
    G.set_param(rose, "petal_count", 20)
    disk = []
    G.run(rose, DRIVERS, save=lambda g: disk.append(json.dumps(g)))
    assert [n["state"]["status"] for n in json.loads(disk[0])["nodes"]] == ["running", "stale", "stale"]
    assert G.run(json.loads(disk[0]), DRIVERS)["ran"] == [N1, N2, N3]


@pytest.mark.parametrize("bad", [
    "__import__('os').system('calc')", "create_rose_petals(count=__import__('os'))", "create_rose_petals(5)", "create_rose_petals(**{})",
    "create_rose_petals(count=1); x()", "os.system(count=1)", "create_rose_petals(count={{nope}})", "create_rose_petals(count=[1])",
    "create_rose_petals(count='a{{petal_count}}')", "create_rose_petals(count=1, count=2)", "create_rose_petals", "(" * 3000, ""])
def test_commands_are_never_code(rose, bad):
    before = json.dumps(rose)
    with pytest.raises(G.GraphError):
        G.set_command(rose, N1, bad, DRIVERS)
    assert json.dumps(rose) == before and not CALLS


@pytest.mark.parametrize("key,bad", [("petal_count", 4), ("petal_count", 37), ("petal_count", True), ("petal_count", "9"), ("petal_count", 9.5),
                                     ("petal_color", "#FFF"), ("petal_color", "#FFFFFF\n"), ("petal_color", "'); x('"), ("nope", 1)])
def test_bad_values_are_refused(rose, key, bad):
    with pytest.raises(G.GraphError):
        G.set_param(rose, key, bad)


def test_numbers_must_be_real_and_text_stays_text():
    for v in (float("nan"), float("inf")):
        with pytest.raises(G.GraphError):
            G.check_value("x", {"type": "number"}, v)
    assert G.parse_command("f(a='{{x}}')", {"x": "', b='1"})[1] == {"a": "', b='1"}


def test_bad_graphs_are_refused(rose):
    for change in (lambda g: g["nodes"][0].update(depends_on=[N3]), lambda g: g["nodes"][0].update(node_id="../x"),
                   lambda g: g["nodes"][1].update(layer2_param_refs=[]), lambda g: g["nodes"][1].update(depends_on=["ghost"]),
                   lambda g: g["agent"].update(mcp_server="other"), lambda g: g["agent"].update(sandbox_root="relative"),
                   lambda g: g["nodes"][0].update(layer1_plain_english="Made {{petal_color}} petals"),
                   lambda g: (g["parameters"].update(size=dict(g["parameters"]["petal_count"])), g["intent"].update(deliverable_summary="{{size}} cm"))):
        g = json.loads(json.dumps(rose))
        change(g)
        with pytest.raises(G.GraphError):
            G.run(g, DRIVERS)
    assert not CALLS


def test_skill_runs_from_a_sentence_and_a_changed_file_is_ignored(rose, tmp_path):
    skills = G.Skills(tmp_path / "skills", DRIVERS)
    ask = ("skill.daedalus.rose", "3D Rose", ["make a 3D rose"])
    with pytest.raises(G.GraphError):
        skills.crystallize(rose, *ask)  # never ran
    G.run(rose, DRIVERS)
    once = {"blender-headless-mcp": {k: G.Action(a.fn, False) for k, a in DRIVERS["blender-headless-mcp"].items()}}
    with pytest.raises(G.GraphError):
        G.Skills(tmp_path / "other", once).crystallize(rose, *ask)  # the driver decides, not the file
    skills.crystallize(rose, *ask)
    with pytest.raises(G.GraphError):
        skills.crystallize(rose, "skill.daedalus.other", "Other", ["Make a 3d rose!"])
    assert skills.match("make a 3d rosette") is None
    folder = tmp_path / "next"
    folder.mkdir()
    g = skills.start(skills.match("Hey, make a 3D rose for mom?"), folder, {"petal_count": 21})
    assert G.run(g, DRIVERS)["ran"] == [N1, N2, N3] and g["status"] == "crystallized" and "21 petals" in G.receipt(g)["summary"]
    g["nodes"][0]["layer3_execution"]["command_template"] = "create_rose_petals(count=9, golden_angle=1.0)"
    assert G.run(g, DRIVERS)["ran"] and g["status"] == "completed"  # edited, so no longer that skill
    text = tmp_path / "skills" / "skill.daedalus.rose.json"
    assert rose["intent"]["raw_dialogue"] not in text.read_text(encoding="utf-8")
    text.write_text(text.read_text(encoding="utf-8").replace("137.5", "90.0"), encoding="utf-8")
    assert skills.match("make a 3d rose") is None


def test_real_blender_changes_colour_in_under_a_second(rose):
    try:
        from scaffold.adapters_factory.media_3d import find_blender_binary
        find_blender_binary()
    except FileNotFoundError:
        pytest.skip("Blender is not installed")
    with Blender() as b:
        d = {"blender-headless-mcp": b.driver()}
        G.run(rose, d)
        first = rose["nodes"][2]["state"]["artifact_sha256"]
        G.set_param(rose, "petal_color", "#2040C8")
        start = time.perf_counter()
        assert G.run(rose, d)["ran"] == [N2, N3]
        assert time.perf_counter() - start < 1
        assert G.artifact(rose["nodes"][2], rose["agent"]["sandbox_root"]).read_bytes()[:4] == b"glTF"
        G.set_param(rose, "petal_color", ROSE["parameters"]["petal_color"]["value"])
        G.run(rose, d)
        assert rose["nodes"][2]["state"]["artifact_sha256"] == first  # same inputs, same file
        G.set_command(rose, N3, "bpy.ops.export_scene.gltf(filepath='../x.glb')", d)
        with pytest.raises(G.GraphError):
            G.run(rose, d)
