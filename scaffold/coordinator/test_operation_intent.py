"""Real planning, approval, execution, download and privacy for the catalog path."""
import base64
import hashlib
import io
import json
import zipfile

from PIL import Image
import pytest

from scaffold.capabilities.core import Tool, confined
from scaffold.capabilities.execution import check_outputs, deliver, CheckFailed
from scaffold.capabilities.operations import OPERATIONS
from scaffold.coordinator.test_intent_jobs import USER, HIVE, client, _wait
from scaffold.coordinator.operation_intent import prepare
from scaffold.creative.design import ActionError


def attach(name="blue draft.png"):
    stream = io.BytesIO()
    Image.new("RGB", (100, 80), "#124678").save(stream, "PNG")
    return {"name": name, "b64": base64.b64encode(stream.getvalue()).decode("ascii")}


def job(c, text, *, hidden=(), **kwargs):
    url = "/api/comp/intent/" + ("compose" if kwargs else "plan")
    plan = c.post(url, headers=USER, json=dict(text=text, **kwargs))
    assert plan.status_code == 200, plan.text
    v = plan.json()
    assert v["model_calls"] == 0 and v["graph"]["intent"]["raw_dialogue"] == ""
    assert all(word not in plan.text for word in hidden)
    assert plan.headers["cache-control"] == "no-store, private"
    assert v["data_class"] == "P0"
    for saved in c.state_dir.rglob("plans/*.json"):
        assert all(word not in saved.read_text("utf-8") for word in hidden)
    approval = dict(proposal_id=v["t2_proposal"]["id"], input_modality="voice", plan_sha256=v["plan_sha256"])
    path = "/api/comp/intent/confirm"
    assert c.post(path, headers=USER, json=approval).status_code == 403
    approval["input_modality"] = "keyboard"
    receipt = c.post(path, headers=USER, json=approval)
    assert receipt.status_code == 200, receipt.text
    assert all(word not in receipt.text for word in hidden)
    task = _wait(c, receipt.json()["task_id"])["task"]
    assert task["state"] == "done", task
    assert "recipe" not in task
    file = c.get("/api/comp/intent/jobs/" + task["id"] + "/output", headers=USER)
    assert file.status_code == 200, file.text[:40]
    assert hashlib.sha256(file.content).hexdigest() == task["outputs"][0]["sha256"]
    return task, file.content


def test_installed_operations_are_real_functions():
    from scaffold.adapters_factory import catalog_registry as reg
    for key, tool in OPERATIONS.items():
        assert reg.resolve_callable(reg.CATALOG_BINDINGS[key]["callable_ref"]) is tool.run
    assert "HIVE-001" in OPERATIONS and "HIVE-242" in OPERATIONS
    assert len(set(map(id, (tool.run for tool in OPERATIONS.values())))) == len(OPERATIONS)


def test_actual_language_and_typed_args(client):
    _, result = job(client, "TEE, what is 17 times 23?", hidden=("17 times 23",))
    assert json.loads(result)["value"] == 391
    _, result = job(client, "Convert 32 Fahrenheit to Celsius")
    assert json.loads(result)["converted_value"] == pytest.approx(0)
    _, result = job(client, "HIVE-001", arguments={"expression": "1207 - 104"}, hidden=("1207 - 104",))
    assert json.loads(result)["value"] == 1103
    _, result = job(client, 'HIVE-001: {"expression":"4 * 9"}')
    assert json.loads(result)["value"] == 36


def test_example_requires_explicit_request(client):
    response = client.post("/api/comp/intent/plan", json={"text": "HIVE-001"}, headers=USER)
    assert response.status_code == 400 and not list(client.state_dir.rglob("plans/*.json"))
    task, result = job(client, "Run an example of HIVE-001")
    assert "example" in task["goal"] and json.loads(result)["value"] == pytest.approx(10)
    task, _ = job(client, "Try an example of resize a photo")
    assert "HIVE-242" in task["goal"]


def test_selected_image_resize_and_content_isolation(client):
    src = attach()
    task, data = job(client, "resize this photo to 40 by 32", input_files=[src],
                     hidden=(src["b64"], src["name"]))
    with Image.open(io.BytesIO(data)) as output:
        assert output.size == (40, 32) and output.getpixel((10, 10))[:3] == (18, 70, 120)
    assert "HIVE-242" in task["goal"]
    assert src["name"] not in json.dumps(client.get("/api/snapshot", headers=USER).json())


def test_invalid_files_and_authority(client):
    payload = dict(text="Resize photo to 40 by 32", input_files=[attach()])
    path = "/api/comp/intent/compose"
    assert client.post(path, headers=HIVE, json=payload).status_code == 403
    for bad in [[attach("../a.png")], [attach("c:evil")], [attach("con.png")],
                [attach("doc"), attach("DOC")], [dict(name="photo.jpg", b64="???")]]:
        assert client.post(path, headers=USER, json=dict(payload, input_files=bad)).status_code == 400
    for words in ("give me an example of HIVE-242", "do not resize this to 40 x 32", "summarize: hidden"):
        assert client.post(path, headers=USER, json=dict(payload, text=words)).status_code == 400
    assert not list(client.state_dir.rglob("plans/*.json"))
    assert client.post("/api/stop", headers=USER).is_success
    assert client.post(path, headers=USER, json=payload).status_code == 423


def test_unchanged_inputs_separate_artifacts_and_tamper(tmp_path):
    root = tmp_path / "job"
    root.mkdir()
    (root / "input.txt").write_bytes(b"private input")
    (root / "a.txt").write_bytes(b"first")
    (root / "b.txt").write_bytes(b"second")
    row = Tool(1, lambda *_: {}, lambda *_: {}, lambda *_: True)
    files = check_outputs(row, {}, {"files": ["a.txt", "b.txt"]}, root)
    receipt = dict(id=row.id, files=files)
    result = deliver(receipt, root, tmp_path)
    with zipfile.ZipFile(result, "r") as z:
        assert set(z.namelist()) == {"results/a.txt", "results/b.txt", "hive-result.json"}
        assert z.read("results/a.txt") == b"first"
    for name in ("../a.txt", "C:/log", "a.txt:stream", "CON", "a.txt/../a.txt"):
        with pytest.raises((ValueError, OSError)):
            confined(root, name)
    (root / "a.txt").write_bytes(b"edited")
    with pytest.raises(CheckFailed):
        deliver(dict(id=row.id, files={"a.txt": files["a.txt"]}), root, tmp_path)
    with pytest.raises(InterruptedError):
        check_outputs(row, {}, {"files": ["a.txt"]}, root, check=lambda: True)


def test_authority_is_never_inferred_from_example():
    for prompt in ("HIVE-007", "Run an example of HIVE-999", "Run an example of HIVE-010: {}"):
        with pytest.raises(ActionError):
            prepare(prompt, {})
    assert prepare("never calculate 4 times 7", {}) is None


def test_circle_slot_cannot_be_planned_without_a_current_grant_and_fresh_input(client):
    path = "/api/comp/intent/"
    slot = {"version": 1, "action": "circle_slot", "params": {"key": "HIVE-242", "options": {"size": [64, 80]}}}
    ticket = "f" * 32
    original = attach("my private file.png")
    args = {"recipe": slot, "circle_use_id": ticket, "input_files": [original]}
    for url, body in (
        ("plan", {"recipe": slot}), ("plan", {"recipe": slot, "circle_use_id": ticket}),
        ("compose", {"recipe": slot, "input_files": [original]}),
        ("compose", {**args, "text": "Resize this photo"}),
        ("compose", {**args, "arguments": {"image": original["name"]}}),
        ("compose", {**args, "input_files": []}),
        ("compose", {**args, "input_files": [attach("letter.pdf")]}),
        ("compose", {**args, "recipe": {**slot, "params": {"key": "HIVE-242",
                                                         "options": {"long_edge": 320, "path": "x"}}}}),
        ("compose", args),
    ):
        response = client.post(path + url, headers=USER, json=body)
        assert response.status_code == 400 and response.headers["cache-control"] == "no-store, private"
        assert original["name"] not in response.text and original["b64"] not in response.text
    assert not list(client.state_dir.rglob("plans/*.json"))
