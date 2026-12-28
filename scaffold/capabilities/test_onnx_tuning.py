"""HIVE-706..709 on the CPU with a tiny model built here, and 710."""
import json
import os

import numpy as np
import pytest

from scaffold.adapters_factory import catalog_registry as registry
from scaffold.coordinator import operation_intent as routing
from scaffold.creative.design import ActionError

from . import onnx_tuning
from .execution import execute
from .operations import OPERATIONS, get_tool, unavailable
from .test_planning import BAD, solve, spoken, tamper_is_caught


@pytest.fixture
def model(tmp_path):
    (tmp_path / "m.onnx").write_bytes(onnx_tuning.tiny_model())
    return "m.onnx"


def job(tmp_path, name, model="m.onnx"):
    folder = tmp_path / name
    folder.mkdir()
    (folder / model).write_bytes((tmp_path / model).read_bytes())
    return folder


def test_only_the_cpu_is_ever_asked_for(tmp_path, model):
    assert onnx_tuning._session((tmp_path / model).read_bytes()).get_providers() == ["CPUExecutionProvider"]


def test_706_the_expensive_operator_shows_and_startup_is_apart(tmp_path, model):
    data = {"model": model, "batch": 256, "runs": 10}
    out = solve(706, tmp_path, data, "operators.json")
    assert out["slowest"][0]["operator"] == "MatMul" and out["slowest"][0]["calls"] == 10
    assert [x["node"] for x in out["slowest"]][-1] == "clip" and out["slowest"][-1]["share"] < .2
    assert out["startup_us"]["session_initialization"] > 0
    tamper_is_caught(706, tmp_path, data, "operators.json", lambda o: o.update(measured_us=1))


def test_707_equal_outputs_one_buffer_and_a_changed_shape(tmp_path, model):
    data = {"model": model, "batches": [2, 5], "calls": 6}
    out = solve(707, tmp_path, data, "buffers.json")
    for line, batch in zip(out["shapes"], (2, 5)):
        assert line["batch"] == batch and line["equal_outputs"]
        assert line["output_buffers_ordinary"] == 6 and line["output_buffers_bound"] == 1
    assert out["device_transfers"] is None
    assert np.load(tmp_path / "outputs-1.npz")["arr_0"].shape == (5, 64)
    with (tmp_path / "outputs-1.npz").open("wb") as stream:
        np.savez(stream, np.zeros((5, 64), np.float32))
    assert not get_tool("HIVE-707").verify(data, {}, tmp_path)


def test_708_reuses_on_the_same_target_and_invalidates_otherwise(tmp_path, model):
    first = solve(708, tmp_path, {"model": model}, "cache-record.json")
    assert first["equal_outputs"] and not first["reused"]
    record, optimized = tmp_path / "cache-record.json", tmp_path / first["file"]

    def again(name, edit=None, damage=False):
        folder = job(tmp_path, name)
        saved = json.loads(record.read_text("utf-8"))
        if edit:
            saved["assumed"].update(edit)
        (folder / "old.json").write_text(json.dumps(saved), "utf-8")
        (folder / first["file"]).write_bytes(b"junk" if damage else optimized.read_bytes())
        report = "cache-record.json" if edit or damage else "cache-check.json"
        return solve(708, folder, {"model": model, "cache": "old.json"}, report)

    assert again("same")["reused"]
    for name, field in (("chip", "processor"), ("provider", "provider"), ("runtime", "onnxruntime")):
        out = again(name, edit={field: "something else"})
        assert not out["reused"] and out["rebuilt_because"] == [field]
    assert again("damaged", damage=True)["rebuilt_because"] == ["optimized_file"]
    result = {"files": [first["file"], "cache-record.json"]}
    assert get_tool("HIVE-708").verify({"model": model}, result, tmp_path)
    optimized.write_bytes(onnx_tuning.tiny_model(hidden=8))  # a different model under the cached name
    assert not get_tool("HIVE-708").verify({"model": model}, result, tmp_path)


def test_709_compares_one_and_two_and_keeps_only_what_meets_the_target(tmp_path, model):
    data = {"model": model, "target_ms": 60_000, "calls": 12, "threads": [1, 2]}
    out = solve(709, tmp_path, data, "threads.json")
    expected = [t for t in (1, 2) if t <= (os.cpu_count() or 1)]
    assert [(r["threads"], r["active"]) for r in out["measured"]] == [(t, a) for t in expected for a in (1, 2)]
    assert [len(r["latency_ms"]) for r in out["measured"]] == [12 * r["active"] for r in out["measured"]]
    assert out["meet_target"] == expected and out["best"] in expected
    strict = job(tmp_path, "strict")
    out = solve(709, strict, {**data, "target_ms": 0.001, "batch": 64}, "threads.json")
    assert out["meet_target"] == [] and out["best"] is None
    tamper_is_caught(709, strict, {**data, "target_ms": 0.001}, "threads.json", lambda o: o.update(meet_target=[1]))


@pytest.mark.parametrize("number", [706, 707, 708, 709])
def test_damaged_and_empty_models_are_refused(tmp_path, model, number):
    (tmp_path / "bad.onnx").write_bytes((tmp_path / model).read_bytes()[:200])
    (tmp_path / "empty.onnx").write_bytes(b"")
    for data in ({"model": "bad.onnx", "target_ms": 5}, {"model": "empty.onnx", "target_ms": 5}, {}):
        with pytest.raises(BAD):
            execute(get_tool(f"HIVE-{number}"), data, tmp_path)


@pytest.mark.parametrize("number,words", [
    (706, "Find the slowest operators in this ONNX model"),
    (707, "Reuse output buffers for this model"),
    (708, "Cache an optimized copy of this model"),
    (709, "Find the best CPU threads for this model under 60000 ms"),
])
def test_plain_words_run_through_the_coordinator(tmp_path, model, number, words):
    assert unavailable(get_tool(f"HIVE-{number}")) is None
    entry = registry.get_catalog_entry(f"HIVE-{number}")
    assert entry["operation"] and entry["live_backed"] and not entry["review_flag"]
    spoken(tmp_path, number, words, [tmp_path / model])


def quantized(tmp_path):
    pytest.importorskip("onnx")
    tool = get_tool("HIVE-710")
    return tool.example(tmp_path)


def test_710_names_the_perturbed_layer_and_leaves_the_earlier_one_clean(tmp_path):
    data = quantized(tmp_path)
    out = solve(710, tmp_path, data, "quantization-error.json")
    first, second, last = out["layers_in_model_order"]
    assert first["tensor"] == "a" and first["relative_error"] == 0 and not first["large"]
    assert second["tensor"] == out["first_large"] == "b" and second["large"] and last["tensor"] == "y"
    assert out["unmapped"] == [] and out["inputs"].startswith("repeatable")
    tamper_is_caught(710, tmp_path, data, "quantization-error.json",
                     lambda o: o["layers_in_model_order"][1].update(relative_error=0.0, large=False))


def test_710_reads_a_real_dynamic_quantization_and_lists_what_it_cannot_match(tmp_path, model):
    pytest.importorskip("onnx")
    import onnx
    from onnxruntime.quantization import quantize_dynamic
    quantize_dynamic(tmp_path / model, tmp_path / "q.onnx")
    out = solve(710, tmp_path, {"float_model": model, "quantized_model": "q.onnx"}, "quantization-error.json")
    assert [x["tensor"] for x in out["layers_in_model_order"]][-1] == "y"
    assert 0 < out["layers_in_model_order"][-1]["relative_error"] < 0.2
    renamed = onnx.load_model(tmp_path / model)
    renamed.graph.node[0].output[0] = renamed.graph.node[1].input[0] = "other_name"
    (tmp_path / "renamed.onnx").write_bytes(renamed.SerializeToString())
    folder = job(tmp_path, "renamed")
    (folder / "renamed.onnx").write_bytes((tmp_path / "renamed.onnx").read_bytes())
    out = solve(710, folder, {"float_model": model, "quantized_model": "renamed.onnx"}, "quantization-error.json")
    assert out["unmapped"] == ["a"] and out["first_large"] is None


def test_710_refuses_outside_weights_damaged_and_empty_models(tmp_path, model):
    pytest.importorskip("onnx")
    import onnx
    outside = onnx.load_model(tmp_path / model)
    weights = outside.graph.initializer[0]
    weights.data_location = onnx.TensorProto.EXTERNAL
    weights.ClearField("raw_data")
    entry = weights.external_data.add()
    entry.key, entry.value = "location", "../secret.bin"
    (tmp_path / "outside.onnx").write_bytes(outside.SerializeToString())
    (tmp_path / "bad.onnx").write_bytes((tmp_path / model).read_bytes()[:200])
    (tmp_path / "empty.onnx").write_bytes(b"")
    with pytest.raises(ValueError, match="another file"):
        execute(get_tool("HIVE-710"), {"float_model": "outside.onnx", "quantized_model": model}, tmp_path)
    for data in ({"float_model": "bad.onnx", "quantized_model": model},
                 {"float_model": model, "quantized_model": "empty.onnx"}, {}):
        with pytest.raises(BAD):
            execute(get_tool("HIVE-710"), data, tmp_path)
    assert not (tmp_path / "quantization-error.json").exists()
