"""Plain requests through the real approval path. Paired measurements in these tests are fixtures."""
import base64
import json

import pytest

from scaffold.capabilities.inference import _compare
from scaffold.capabilities.inference_language import parse
from scaffold.coordinator.operation_intent import prepare
from scaffold.coordinator.test_intent_jobs import USER, client
from scaffold.coordinator.test_operation_intent import job
from scaffold.creative.design import ActionError


@pytest.mark.parametrize("number,words,names", [
    (401, "Ask Nanbeige to explain how a rose grows", []),
    (401, "Ask the small local model: explain how a rose grows", []),
    (405, "Ask Qwen4 to describe a planet", []),
    (405, "Use my big local model: What is a model?", []),
    (407, "Answer this question about my image: what object is near the tree?", ["leaf.png"]),
    (408, "Transcribe my WAV with my consent", ["voice.wav"]),
    (409, "Find similar passages: an ice cube | warm water | a glacier", []),
    (410, "Rerank passages: an ice cube | warm water | a glacier", []),
    (411, "Suggest a tool: Make my picture into a 3D model", []),
    (412, "Check the local model endpoint", []),
    (413, "Time prefill and generation: What is a lily?", []),
    (414, "Compare my model quantization trials", ["results.json"]),
    (415, "Measure two context slots: A desert | An orchard", []),
    (416, "Compare expert placements in my JSON file", ["stats.json"]),
    (417, "Test the exclusive GPU schedule", []),
    (418, "Route this request: Read the words on a label", []),
    (419, "Run two model contexts: A gold ring | An old oak", []),
    (420, "Compare the big and small local models: How does a leaf grow?", []),
])
def test_local_requests(number, words, names):
    assert parse(words, names)[0] == number


@pytest.mark.parametrize("words,names", [
    ("Compare quantization trials", []),
    ("Compare expert placements", ["note.md"]),
    ("Compare quantization trials", ["one.json","two.json"]),
    ("Find similar passages: leaf | plane", []),
    ("Run two model contexts: apple | apple", []),
    ("Rerank passages: ab | | empty", []),
    ("Ask the big local model: ", []),
    ("Ask the small local model: " + "x"*1401, []),
])
def test_decline_bad_inputs(words,names):
    with pytest.raises(ActionError):
        parse(words,names)


def data(number):
    # Deliberately fictional A/B telemetry exercises parsing and aggregation only.
    label = "quantization" if number==414 else "placement"
    return {"measurements":[
        dict({"model":"synthetic-fixture","suite":"unit","runtime":"fake-v1","host":"sample",
              "seed":3,"task":"count","placement":"one","quantization":"test","correct":i==0,
              "tokens":2,"decode_ms":10+i*10,"ram_mib":3,"vram_mib":1,"architecture":"moe",
              "read_bytes":12,"cache_hits":4}, **{label: arm})
        for i,arm in enumerate(["fixture-a","fixture-b"])]}


@pytest.mark.parametrize("number,words", [(414,"Compare quantization trials"),(416,"Compare expert placements")])
def test_compare_supplied_file_through_private_jobs(client,number,words):
    selected = {"name":"observations.json","b64":base64.b64encode(json.dumps(data(number)).encode()).decode()}
    args = dict(input_files=[selected])
    assert prepare(f"HIVE-{number}:",args)["params"]["arguments"] == {"file":"observations.json"}
    assert client.post("/api/comp/intent/plan",headers=USER,
                       json={"text":f"Run an example of HIVE-{number}"}).status_code == 400
    assert not list(client.state_dir.rglob("plans/*.json"))
    task,content=job(client,"TEE, "+words, hidden=("observations.json","synthetic-fixture",selected["b64"]),**args)
    assert f"HIVE-{number}" in task["goal"]
    result=json.loads(content)
    assert result["basis"]=="supplied measurements" and result["matched"]==1
    assert result["means"]["fixture-a"]["tokens_s"]==200
    assert result["means"]["fixture-b"]["tokens_s"]==100
    assert result["means"]["fixture-b"]["correct"]==0
    assert ("cache_hits" in result["means"]["fixture-a"]) == (number==416)


@pytest.mark.parametrize("number", [414,416])
@pytest.mark.parametrize("field,wrong", [("model","other"), ("host","another"),("task","new"), ("seed",4),
                                           ("runtime","other"), ("decode_ms",0), ("correct","true")])
def test_mismatched_measurements_declined(tmp_path,number,field,wrong):
    raw=data(number)
    raw["measurements"][0][field]=wrong
    (tmp_path/"trials.json").write_text(json.dumps(raw),"utf-8")
    with pytest.raises(ValueError):
        _compare(number,{"file":"trials.json"},tmp_path)


def test_quoted_stop_and_office_follow_ons(client, monkeypatch):
    from scaffold.v4_runtime.router import DirectRouter
    monkeypatch.setattr(DirectRouter,"_post_once",lambda *a: pytest.fail("unexpected model call"))
    asks = ["Create a QR code for hello then remove the original", "Create a QR code for hello and rename it",
            "Read aloud: hello then remove it", 'Create a Word document: "hello" then remove it',
            'Create a Word document: "incomplete quote', 'Draw a rose then remove the file',
            'Make a checklist: "first" and "second" then remove my notes',
            'Create a Word document: greeting and copy it', 'Create a Word document: greeting plus move it',
            'Read aloud: hello $(run)', 'Create a QR code for hello instead of a hello card']
    for ask in asks:
        reply=client.post("/api/comp/intent/plan",headers=USER,json={"text":ask})
        assert reply.status_code==400, ask
    assert not list(client.state_dir.rglob("plans/*.json"))
    args={"input_files":[{"name":"spec.md","b64":base64.b64encode(b"# Value\nPrivate text.").decode()}]}
    for title in ('Never Stop', 'Do not cancel', 'Undo and rename', 'Stop: Don’t move'):
        reply=client.post("/api/comp/intent/compose",headers=USER,json={
            "text":f'TEE, Turn this Markdown file into a Word document titled "{title}"',**args})
        assert reply.status_code==200 and "HIVE-042" in reply.text, reply.text[:280]
        assert title not in reply.text
