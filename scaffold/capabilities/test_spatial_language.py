"""One plain-words request per tool through the real coordinator intent path."""
import base64
import io
import json
import zipfile

import pytest

from scaffold.capabilities.operations import get_tool
from scaffold.capabilities.spatial_language import REQUESTS, parse
from scaffold.coordinator.test_intent_jobs import client  # noqa: F401
from scaffold.coordinator.test_operation_intent import job

# tool -> (report file, field, expected), from the tool's own example inputs
EXPECT = {
    646: ("room-preview.json", "scan_points", None), 647: ("surface-anchor.json", "inliers", 625),
    648: ("prop-clusters.json", "unassigned", 3), 649: ("prop-size.json", "incomplete", False),
    650: ("visibility.json", "visible", 3600), 651: ("islands.json", "components", 2),
    652: ("cutouts.json", "difference", 1), 653: ("hit-polygons.json", "rule", "even-odd"),
    654: ("glow-profile.json", "low", 0.0), 655: ("orb-shape.json", "centroid_travel", 6.0),
    701: ("bodies.json", "faces", 25), 702: ("balance-point.json", "center_of_mass", [3.0, 4.0, 5.0]),
    704: ("inertia.json", "density", 1000), 705: ("collision-proxy.json", "recommended", "cylinder"),
}


def test_every_built_row_has_a_request():
    assert set(REQUESTS) == {f"HIVE-{n}" for n in EXPECT}


@pytest.mark.parametrize("n", sorted(EXPECT))
def test_plain_words_through_the_coordinator(client, tmp_path, n):  # noqa: F811
    words, names = REQUESTS[f"HIVE-{n}"]
    data = get_tool(f"HIVE-{n}").example(tmp_path)
    made = data.get("frames") or [data[k] for k in ("scan", "mesh", "image", "reference") if k in data]
    files = [{"name": name, "b64": base64.b64encode((tmp_path / real).read_bytes()).decode()}
             for name, real in zip([x.replace(".ply", ".xyz") for x in names], made)]
    words = words.replace(".ply", ".xyz")
    task, content = job(client, words, input_files=files)
    assert f"HIVE-{n}" in task["goal"]
    report, field, expected = EXPECT[n]
    if zipfile.is_zipfile(io.BytesIO(content)):
        content = zipfile.ZipFile(io.BytesIO(content)).read("results/" + report)
    out = json.loads(content)
    assert field in out and (expected is None or out[field] == expected)


@pytest.mark.parametrize("words", [
    "Find the balance point of this mesh and then delete it", "Do not find the balance point of this mesh",
    "Find the balance point of my bank account", "Inspect this mesh",
])
def test_other_sentences_are_left_alone(words):
    assert parse(words, ["prop.obj"]) is None


def test_millimetres_and_density_come_only_from_the_words():
    assert parse("Estimate the rotation resistance of this mesh in millimetres at 2700 kg per m3", ["a.stl"]) == (
        704, {"mesh": "a.stl", "units": "mm", "density": 2700})
    assert parse("Estimate the rotation resistance of this mesh", ["a.stl"]) == (704, {"mesh": "a.stl"})
