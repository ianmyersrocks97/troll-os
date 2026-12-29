"""No downloads. Run small synthetic ONNX graphs through the signed keep and sealed process."""
import base64
import json
import wave

import numpy as np
import pytest
from PIL import Image

from scaffold.capabilities import kept_specialists as jobs
from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import execute
from scaffold.capabilities.operations import get_tool, unavailable
from scaffold.capabilities.test_table_reader import desk, keep, served, site  # noqa: F401
from scaffold.coordinator.operation_intent import resolve_request
from scaffold.coordinator.tool_requests import REQUESTS
from scaffold.creative.design import ActionError
from scaffold.scout import checks, connected, needs
from scaffold.scout.specialist_cases import output
from scaffold.scout.test_scout import labels, node, onnx, tokenizer, vocabulary


def fixture(n):
    if n in (663, 665):
        return {"model.onnx": onnx([node("Identity", ["x"], "logits")], {"x": [[9, -9]]},
                                   [("input_values", 1, 2)], [("logits", 2)]),
                "config.json": labels("English" if n == 663 else "Drum", "Unknown")}
    if n == 670:
        return {"model.onnx": onnx([node("Identity", ["x"], "logits"), node("Identity", ["b"], "pred_boxes")],
                                   {"x": [[[9.0]]], "b": [[[.5, .5, .5, .5]]]},
                                   [("pixel_values", 1, 4), ("input_ids", 7, 2)], [("logits", 3), ("pred_boxes", 3)]),
                "config.json": b'{"vision_config":{"image_size":64}}', "tokenizer.json": tokenizer(vocabulary())}
    content = "Hello" if n == 718 else "Month | Sales <0x0A> Jan | 2 <0x0A> Feb | 3"
    vocab = {"[UNK]": 0, "[CLS]": 1, "[SEP]": 2, content: 3}
    scores = [[0, 0, 9, 0], [0, 0, 0, 9], [0, 0, 9, 0], [0, 0, 9, 0]]
    return {"encoder_model.onnx": onnx([node("Identity", ["x"], "last_hidden_state")], {"x": [[[1.]]]},
                                       [("pixel_values", 1, 4) if n == 718 else ("flattened_patches", 1, 3)],
                                       [("last_hidden_state", 3)]),
            "decoder_model.onnx": onnx([node("Gather", ["w", "input_ids"], "logits")], {"w": scores},
                                       [("input_ids", 7, 2), ("encoder_hidden_states", 1, 3)], [("logits", 3)]),
            "config.json": b'{"decoder_start_token_id":1,"eos_token_id":2}', "tokenizer.json": tokenizer(vocab)}


def tone(path):
    with wave.open(str(path), "wb") as writer:
        writer.setparams((1, 2, 16000, 0, "NONE", "none"))
        writer.writeframes((1000 * np.sin(np.arange(24000) * .1)).astype("<i2").tobytes())


@pytest.mark.parametrize("n", jobs._KIND)
def test_real_child_with_small_graph_and_tamper(n, served, tmp_path):
    key = f"HIVE-{n}"
    tool = get_tool(key)
    if n in (663, 665):
        words = ("What language is this recording in" if n == 663 else "Mark sounds in this recording") + " with my consent"
        name = "clip.wav"
    else:
        words, (name,) = REQUESTS[key]
    inputs = tool.example(tmp_path)
    path = tmp_path / (inputs.get("audio") or inputs["image"])
    if "audio" in inputs:
        tone(path)
    body = {"input_files": [{"name": name, "b64": base64.b64encode(path.read_bytes()).decode()}]}
    with pytest.raises(ActionError, match=key):
        resolve_request(words, body)
    if n in (663, 665):
        with pytest.raises(ActionError, match="consent"):
            resolve_request(words.partition(" with my consent")[0], body)
        with pytest.raises(ValueError, match="consent"):
            jobs._input(n, {**inputs, "consent": False}, tmp_path)
    else:
        with pytest.raises(ActionError, match="permission"):
            resolve_request(words, {"input_files": [{**body["input_files"][0], "name": "screenshot.png"}]})
    keep(served, fixture(n), key, "Reader", jobs._KIND[n])
    assert resolve_request(words, body)["params"]["key"] == key and not unavailable(tool)
    [file] = execute(tool, inputs, tmp_path)["files"]
    answer = json.loads((tmp_path / file).read_text())
    if n == 663:
        assert answer["language"] == "English"
    if n == 665:
        assert answer["seconds"] == [{"start": 0, "end": 1, "candidate": "Drum"},
                                     {"start": 1, "end": 1.5, "candidate": "Drum"}]
    if n == 670:
        assert answer["matches"][0]["box"] == [100, 45, 300, 135]
    if n == 718:
        assert answer["draft"] == "Hello"
    if n == 719:
        assert answer["estimates"] == [["Month", "Sales"], ["Jan", "2"], ["Feb", "3"]]
    folder = served._place("models", served.in_use(key))
    next(folder.rglob("*.onnx")).write_bytes(b"corrupt")
    with pytest.raises(Blocked, match="changed"):
        execute(tool, inputs, tmp_path)


@pytest.mark.parametrize("check, bad", [
    ("language", "En\n"), ("sound", ["a", "b"]), ("prop", [{"box": [1, 2, 999, 4], "score": .8}]),
    ("handwriting", "x" * 257), ("chart", [["Day", "Count"], ["Wed", "1"], ["Thu", "2%"]]),
])
def test_reject_invalid_outputs(check, bad):
    with pytest.raises(ValueError):
        output(check, {"frames": 16000, "size": [32, 32]}, bad)


def test_samples_hide_labels_and_require_consent(tmp_path):
    assert {n.id for n in needs.missing() if n.check in checks.BUILT} == connected.CONNECTED
    tone(tmp_path / "one.wav")
    cases = tmp_path / "cases.json"
    rows = [{"audio": "one.wav", "answer": value} for value in ["A", "B", "A", "B", None]]
    cases.write_text(json.dumps(rows))
    assert checks.why_not("language", tmp_path)
    cases.write_text(json.dumps([dict(r, consent=True) for r in rows]))
    assert not checks.why_not("language", tmp_path)
    examples = checks.cases_for("language", tmp_path, tmp_path)
    assert all(not {"expect", "must", "answer"}.intersection(checks.asked(c)) for c in examples)
    assert examples[-1]["must"] and not checks.right("language", examples[-1], "English")


def test_prop_requires_absent_example_and_overlap(tmp_path):
    Image.new("RGB", (40, 40)).save(tmp_path / "a.png")
    cases = tmp_path / "cases.json"
    rows = [{"image": "a.png", "query": "mug", "answer": [0, 0, 10, 10]} for _ in range(5)]
    cases.write_text(json.dumps(rows))
    assert checks.why_not("prop", tmp_path)
    rows[0]["answer"] = None
    cases.write_text(json.dumps(rows))
    samples = checks.cases_for("prop", tmp_path, tmp_path)
    assert checks.right("prop", samples[0], [])
    assert not checks.right("prop", samples[0], [{"box": [0, 0, 10, 10], "score": .5}])
    assert checks.right("prop", samples[1], [{"box": [1, 1, 11, 11], "score": .5}])
    assert not checks.right("prop", samples[1], [{"box": [10, 10, 20, 20], "score": .9}])
