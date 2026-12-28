"""No downloads. Exercise the same sealed ONNX paths with tiny local test models."""
import json

import pytest

from scaffold.capabilities import kept_text
from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import execute
from scaffold.capabilities.operations import get_tool, unavailable
from scaffold.capabilities.test_table_reader import desk, keep, punctuator, served, site  # noqa: F401
from scaffold.coordinator.operation_intent import resolve_request
from scaffold.coordinator.tool_requests import REQUESTS
from scaffold.creative.design import ActionError
from scaffold.scout import connected


@pytest.mark.parametrize("key", ["HIVE-664", "HIVE-668", "HIVE-669", "HIVE-720"])
def test_requires_user_kept_model(key, served, tmp_path):
    tool = get_tool(key)
    assert "None is in use" in unavailable(tool)
    with pytest.raises(ActionError, match=key):
        resolve_request(REQUESTS[key][0], {})
    with pytest.raises(Blocked, match="None is in use"):
        execute(tool, tool.example(tmp_path), tmp_path)


def test_use_and_recheck_the_kept_model(served, tmp_path):
    key = "HIVE-664"
    keep(served, punctuator(), key, "Transcript punctuation repair", "punctuation")
    tool = get_tool(key)
    plan = resolve_request(REQUESTS[key][0], {})["params"]
    assert plan["key"] == key and not unavailable(tool)
    result = execute(tool, plan["arguments"], tmp_path)
    [name] = result["files"]
    body = json.loads((tmp_path / name).read_text(encoding="utf8"))
    assert body["punctuated"] == "where did you put the keys?"
    assert body["input"]["text"] == "where did you put the keys"
    path = served._place("models", served.in_use(key))
    next(path.rglob("*.onnx")).write_bytes(b"changed")
    with pytest.raises(Blocked, match="changed"):
        execute(tool, plan["arguments"], tmp_path)


@pytest.mark.parametrize("n,answer", [(664, "changed words."), (668, [["PER", "Never Here"]]),
                                      (669, [1, 1, 1]), (720, [-1, 4])])
def test_reject_corrupt_outputs(n, answer):
    with pytest.raises(ValueError):
        kept_text._result(n, kept_text._example(n, None), answer)


@pytest.mark.parametrize("n,answer", [(668, [["PER", "Maria Lopez"], ["LOC", "Chicago"]]),
                                      (669, [0.48, 0.51, 0.01]), (720, [51, 55]), (720, None)])
def test_validate_saved_reports(n, answer, tmp_path, monkeypatch):
    key = f"HIVE-{n}"
    monkeypatch.setattr(connected, "ask", lambda *a: (answer, {"repo": "local/test", "revision": "abc",
                                                              "check": kept_text._KIND[n], "need": key}))
    tool = get_tool(key)
    [file] = execute(tool, tool.example(tmp_path), tmp_path)["files"]
    data = json.loads((tmp_path / file).read_text(encoding="utf8"))
    if n == 669:
        assert data["choice"] is None
    if n == 720:
        assert data["answer"] == ("7741" if answer else None)
