"""The library rows with and without their libraries, and one plain request each."""
import os
from pathlib import Path
import subprocess
import sys

import pytest

from scaffold.adapters_factory import catalog_registry as registry
from scaffold.coordinator.test_intent_jobs import client  # noqa: F401
from scaffold.creative.design import ActionError

from . import libraries
from .library_language import REQUESTS, parse
from .operations import OPERATIONS, get_tool, unavailable
from .test_planning import spoken

# Run in a fresh Python that finds none of the five libraries, installed or not.
WITHOUT = """
import importlib.util, sys, tempfile
LIBS = ("cv2", "fontTools", "shapely", "networkx", "onnx")
sys.modules.update(dict.fromkeys(LIBS))   # None means: Python says it is not there
from pathlib import Path
from scaffold.adapters_factory import catalog_registry as registry
from scaffold.capabilities import libraries
from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import execute
from scaffold.capabilities.operations import MISSING_PACKS, get_tool, unavailable
from scaffold.coordinator.operation_intent import resolve_request
from scaffold.creative.design import ActionError

assert not any(importlib.util.find_spec(m) for m, _ in libraries.NEEDS.values())
assert not MISSING_PACKS, dict(MISSING_PACKS)
for number, (module, label) in libraries.NEEDS.items():
    key = f"HIVE-{number}"
    assert f"needs the {label} library" in unavailable(get_tool(key))
    entry = registry.get_catalog_entry(key)
    assert entry["availability"] == "blocked" and label in entry["blocked_reason"]
    try:
        execute(get_tool(key), {}, Path(tempfile.mkdtemp()))
    except Blocked as exc:
        assert f"needs the {label} library" in str(exc)
    else:
        raise AssertionError(key)
    try:
        resolve_request(f"Run an example of {key}", {})
    except ActionError as exc:
        assert f"{key} is unavailable" in str(exc) and label in str(exc)
    else:
        raise AssertionError(key)
assert not any(sys.modules[m] for m in LIBS)
folder = Path(tempfile.mkdtemp())
tool = get_tool("HIVE-702")  # a tool from a shared file keeps working
execute(tool, tool.example(folder), folder)
assert registry.verify_catalog_bindings()["gate_passed"]
print("BLOCKED-AS-EXPECTED")
"""


def installed(number):
    return libraries.missing(number) is None


def test_without_the_libraries_rows_say_so_and_the_rest_works():
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    done = subprocess.run([sys.executable, "-B", "-c", WITHOUT], cwd=Path(__file__).resolve().parents[2],
                          env=env, capture_output=True, text=True, timeout=300)
    assert done.returncode == 0 and "BLOCKED-AS-EXPECTED" in done.stdout, done.stderr[-2000:]


def test_the_rows_are_the_library_rows_and_all_have_a_request():
    assert set(REQUESTS) == {f"HIVE-{n}" for n in libraries.NEEDS} <= set(OPERATIONS)
    assert sorted(libraries.NEEDS) == [*range(641, 646), *range(691, 701), 703, 710]


@pytest.mark.parametrize("number", sorted(libraries.NEEDS))
def test_an_installed_row_reports_ready(number):
    if not installed(number):
        pytest.skip(libraries.missing(number))
    entry = registry.get_catalog_entry(f"HIVE-{number}")
    assert unavailable(get_tool(f"HIVE-{number}")) is None
    assert entry["operation"] and entry["live_backed"] and not entry["review_flag"]
    assert entry["availability"] == "check_on_run"


def spoken_files(number, root):
    """The tool's own example, written out as the files a person would attach."""
    import json
    data = get_tool(f"HIVE-{number}").example(root)
    words, _ = REQUESTS[f"HIVE-{number}"]

    def rename(old, new):
        (root / old).rename(root / new)
        return root / new

    def dump(name, value):
        (root / name).write_text(json.dumps(value), "utf-8")
        return root / name

    if number == 641:
        return words, [root / n for n in data["images"]]
    if number == 642:
        return words, [root / data["image"], dump("profile.json", data["profile"])]
    if number in (643, 645, 696, 697, 698, 699, 700):
        value = {k: v for k, v in data.items() if number != 699 or k != "tolerance"}
        return words, [dump("data.json", value)]
    if number == 644:
        return words, [dump("rig.json", data), *(root / n for pair in data["pairs"] for n in pair)]
    if number == 691:
        (root / "palette.txt").write_text(data["characters"], "utf-8")
        return words, [root / "palette.txt", root / data["font"]]
    if number == 693:
        return words, [root / n for n in data["fonts"]]
    if number == 694:
        return words, [rename(data["font"], "variable.ttf")]
    if number in (692, 695):
        return words, [root / data["font"]]
    if number == 703:
        return words, [root / data["mesh"]]
    return words, [root / data["float_model"], root / data["quantized_model"]]


@pytest.mark.parametrize("number", sorted(libraries.NEEDS))
def test_plain_words_run_through_the_coordinator(client, tmp_path, number):  # noqa: F811
    if not installed(number):
        pytest.skip(libraries.missing(number))
    words, files = spoken_files(number, tmp_path)
    spoken(tmp_path, number, words, files)


@pytest.mark.parametrize("words", [
    "Preview a repair of this menu outline and then delete it", "Do not divide the room between these anchors",
    "Compare the identities of these people", "Estimate the profile of this lens",
])
def test_other_sentences_are_left_alone(words):
    assert parse(words, ["data.json"]) is None


def test_board_size_and_rights_come_only_from_the_words():
    with pytest.raises(ActionError, match="inner corners"):
        parse("Estimate the lens profile from these board views", ["a.png"])
    assert parse("Make a companion font pack from this font for the characters \"AB\"", ["a.ttf"]) == (
        695, {"font": "a.ttf", "characters": "AB"})
