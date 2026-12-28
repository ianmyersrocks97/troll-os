"""Test the three native image-model connections, including an offline local ONNX run."""
import json

import pytest

from scaffold.capabilities import kept_images
from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import execute
from scaffold.capabilities.operations import get_tool
from scaffold.capabilities.test_table_reader import desk, keep, model, served, site  # noqa: F401
from scaffold.coordinator.operation_intent import resolve_request
from scaffold.coordinator.tool_requests import REQUESTS
from scaffold.creative.design import ActionError
from scaffold.scout import connected


def _plan(key, file, suffix=""):
    return resolve_request(REQUESTS[key][0] + suffix, {"input_files": [{"name": file, "b64": "WA=="}]})


@pytest.mark.parametrize("key", ["HIVE-666", "HIVE-667", "HIVE-716"])
def test_approved_only(key, served, tmp_path):
    tool = get_tool(key)
    with pytest.raises(ActionError, match=key):
        _plan(key, "photo.png")
    with pytest.raises(ActionError, match="permission"):
        _plan(key, "screenshot.png")
    with pytest.raises(Blocked, match="None is in use"):
        execute(tool, tool.example(tmp_path), tmp_path)


def test_run_table_detector_with_a_kept_model(served, tmp_path):
    key = "HIVE-716"
    keep(served, model(), key, "Locate tables on a page", "tables")
    tool = get_tool(key)
    data = tool.example(tmp_path)
    assert _plan(key, data["image"])["params"]["arguments"] == data
    assert _plan(key, "screenshot.png", " I have permission to use this image")["params"]["arguments"]["capture_consent"]
    [file] = execute(tool, data, tmp_path)["files"]
    out = json.loads((tmp_path / file).read_text("utf8"))
    assert len(out["tables"]) == 1 and out["tables"][0]["box"] == [0, 0, *out["size"]]


@pytest.mark.parametrize("n,answer", [(666, [.54, .46]), (667, [2, 4, 3])])
def test_visual_report(n, answer, tmp_path, monkeypatch):
    key = f"HIVE-{n}"
    monkeypatch.setattr(connected, "ask", lambda *a: (answer, {"repo": "local/test", "revision": "abc",
                                                              "check": kept_images._KIND[n], "need": key}))
    tool = get_tool(key)
    [file] = execute(tool, tool.example(tmp_path), tmp_path)["files"]
    body = json.loads((tmp_path / file).read_text("utf8"))
    if n == 666:
        assert body["choice"] is None
    else:
        assert body["near_to_far"] == ["middle", "right", "left"]


def test_bad_model_data():
    with pytest.raises(ValueError):
        kept_images._result(667, (400, 200), {}, [2, float("nan"), 3])
    with pytest.raises(Blocked):
        kept_images._result(716, (400, 200), {}, [{"score": .95, "box": [0, 0, 500, float("inf")]}])
