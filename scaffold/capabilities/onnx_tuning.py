"""HIVE-706..710: measure and tune small ONNX models with ONNX Runtime, on the CPU only.

The graphics card is never asked for. Every time reported here is measured in
this run, and none of it applies to GGUF or LM Studio models. HIVE-710 also needs
the onnx library.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import struct
import threading
import time

import numpy as np

from .core import Blocked, Tool
from .execution import cancelled, stopped
from .libraries import guarded
from .planning import amount, given
from .productivity_base import digest, entries, integer, load, report, require, source, target, write

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
MODEL_BYTES = 8 * 1024 * 1024
MAX_VALUES = 1_000_000
CPU = ["CPUExecutionProvider"]
LEVELS = {"none": "ORT_DISABLE_ALL", "basic": "ORT_ENABLE_BASIC", "extended": "ORT_ENABLE_EXTENDED", "all": "ORT_ENABLE_ALL"}


def _ort():
    """Loaded on first use: the coordinator must start without it."""
    import onnxruntime
    return onnxruntime


# A tiny model written by hand, so no extra library is needed. ----------------
def _field(number, value):
    def varint(n):
        out = bytearray()
        while True:
            out.append(n & 127 | (128 if n > 127 else 0))
            n >>= 7
            if not n:
                return bytes(out)

    if isinstance(value, int):
        return varint(number << 3) + varint(value)
    value = value.encode() if isinstance(value, str) else value
    return varint(number << 3 | 2) + varint(len(value)) + value


def tiny_model(features=64, hidden=1024):
    """x -> a large matrix multiply -> a large matrix multiply -> Relu."""
    def shape(name, *dims):
        sizes = b"".join(_field(1, _field(1 if type(d) is int else 2, d)) for d in dims)
        return _field(1, name) + _field(2, _field(1, _field(1, 1) + _field(2, sizes)))

    def node(name, op, inputs, output):
        return b"".join(_field(1, i) for i in inputs) + _field(2, output) + _field(3, name) + _field(4, op)

    def weights(name, rows, columns):
        values = np.random.default_rng(len(name)).normal(0, 1 / np.sqrt(rows), (rows, columns)).astype("<f4")
        return _field(1, rows) + _field(1, columns) + _field(2, 1) + _field(8, name) + _field(9, values.tobytes())

    graph = (_field(1, node("expand", "MatMul", ["x", "up"], "a")) + _field(1, node("shrink", "MatMul", ["a", "down"], "b"))
             + _field(1, node("clip", "Relu", ["b"], "y")) + _field(2, "tiny")
             + _field(5, weights("up", features, hidden)) + _field(5, weights("down", hidden, features))
             + _field(11, shape("x", "n", features)) + _field(12, shape("y", "n", features)))
    return _field(1, 8) + _field(7, graph) + _field(8, _field(2, 13))


def _model(root, name):
    return source(root, name, (".onnx",), MODEL_BYTES).read_bytes()


def _session(model, level="all", threads=1, **extra):
    options = _ort().SessionOptions()
    options.log_severity_level = 3
    options.graph_optimization_level = getattr(_ort().GraphOptimizationLevel, LEVELS[level])
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    for name, value in extra.items():
        setattr(options, name, value)
    try:
        return _ort().InferenceSession(model, options, providers=CPU)
    except Exception:  # noqa: BLE001 - ONNX Runtime has its own exception types
        raise ValueError("The model could not be loaded. Choose a complete, self-contained ONNX file.") from None


def _feeds(session, d, batch=1):
    """Supplied inputs, or repeatable random ones shaped like the model's inputs."""
    supplied = d.get("inputs")
    rng, feeds, total = np.random.default_rng(0), {}, 0
    kinds = {"tensor(float)": np.float32, "tensor(double)": np.float64,
             "tensor(int64)": np.int64, "tensor(int32)": np.int32}
    for meta in session.get_inputs():
        require(meta.type in kinds, "Only float and whole-number model inputs are supported.")
        if supplied is not None:
            feeds[meta.name] = np.asarray(supplied[meta.name], kinds[meta.type])
            total += feeds[meta.name].size
            continue
        shape = [size if type(size) is int and size > 0 else batch for size in meta.shape]
        total += int(np.prod(shape, dtype=float))
        require(total <= MAX_VALUES, "The model inputs are too large for this check.")
        feeds[meta.name] = (rng.random(shape).astype(kinds[meta.type]) if "float" in meta.type or "double" in meta.type
                            else np.zeros(shape, kinds[meta.type]))
    require(total <= MAX_VALUES, "The model inputs are too large for this check.")
    return feeds


def _run(session, feeds):
    stopped(cancelled)
    try:
        return session.run(None, feeds)
    except Exception:  # noqa: BLE001
        raise ValueError("The model rejected these inputs. Check their names and shapes.") from None


def _same(a, b):
    return len(a) == len(b) and all(x.shape == y.shape and np.allclose(x, y, rtol=1e-3, atol=1e-5)
                                    for x, y in zip(a, b))


# 706 ----------------------------------------------------------------------
def operator_timing(data, root):
    d = given(root, data)
    runs, warmup = integer(d.get("runs", 20), 1, 200), integer(d.get("warmup", 2), 0, 20)
    session = _session(_model(root, d["model"]), enable_profiling=True,
                       profile_file_prefix=str(root / "profile-raw"))
    try:
        feeds = _feeds(session, d, integer(d.get("batch", 1), 1, 1024))
        for _ in range(warmup + runs):
            _run(session, feeds)
    finally:
        raw = root / os.path.basename(session.end_profiling())
    events = json.loads(raw.read_text(encoding="utf-8"))
    raw.unlink()
    write(root, "trace.json", json.dumps(events))
    seen, nodes = {}, {}
    for event in events:
        if event.get("cat") != "Node" or not event["name"].endswith("_kernel_time"):
            continue
        name = event["name"].removesuffix("_kernel_time")
        seen[name] = seen.get(name, 0) + 1
        if seen[name] > warmup:  # each node runs once per call
            line = nodes.setdefault(name, {"node": name, "operator": event["args"]["op_name"], "us": 0, "calls": 0})
            line["us"] += event["dur"]
            line["calls"] += 1
    total = sum(n["us"] for n in nodes.values())
    if not total:
        raise Blocked("The model is too quick to time on this device. Use a larger input or more runs.")
    for line in nodes.values():
        line["share"] = line["us"] / total
    startup = {e["name"]: e["dur"] for e in events
               if e.get("cat") == "Session" and e["name"] not in ("model_run", "SequentialExecutor::Execute")}
    return {"files": ["trace.json", report(root, "operators", {
        "slowest": sorted(nodes.values(), key=lambda n: -n["us"]), "measured_us": total, "runs": runs,
        "warmup_runs_left_out": warmup, "startup_us": startup, "provider": "CPU"})]}


def _check_timing(data, result, root):
    d, out = given(root, data), load(root, "operators.json")
    events = json.loads((root / "trace.json").read_text(encoding="utf-8"))
    by_node = {}
    for event in events:
        if event.get("cat") == "Node" and event["name"].endswith("_kernel_time"):
            by_node.setdefault(event["name"][:-len("_kernel_time")], []).append(event["dur"])
    warmup, runs = d.get("warmup", 2), d.get("runs", 20)
    if any(len(times) != warmup + runs for times in by_node.values()):
        return False
    steady = {name: sum(times[warmup:]) for name, times in by_node.items()}
    lines = out["slowest"]
    return ({x["node"]: x["us"] for x in lines} == steady and out["measured_us"] == sum(steady.values()) > 0
            and [x["us"] for x in lines] == sorted(steady.values(), reverse=True)
            and abs(sum(x["share"] for x in lines) - 1) < 1e-9)


# 707 ----------------------------------------------------------------------
def buffer_reuse(data, root):
    d = given(root, data)
    calls = integer(d.get("calls", 10), 2, 100)
    batches = [integer(b, 1, 1024) for b in entries(d.get("batches", [1, 4]), 4)]
    require("inputs" not in d, "Buffer reuse makes its own repeatable inputs; choose batch sizes instead.")
    session = _session(_model(root, d["model"]))
    lines, files = [], []
    for number, batch in enumerate(batches):
        feeds = _feeds(session, d, batch)
        ordinary = [_run(session, feeds) for _ in range(calls)]  # all kept alive, so addresses cannot repeat
        names = [o.name for o in session.get_outputs()]
        buffers = [np.empty_like(value) for value in ordinary[0]]
        binding = session.io_binding()
        for name, value in feeds.items():
            binding.bind_cpu_input(name, value)
        for name, buffer in zip(names, buffers):
            binding.bind_output(name, "cpu", 0, buffer.dtype, buffer.shape, buffer.ctypes.data)
        written = set()
        for _ in range(calls):
            stopped(cancelled)
            session.run_with_iobinding(binding)
            written.add(tuple(value.data_ptr() for value in binding.get_outputs()))
        path = target(root, f"outputs-{number}.npz")
        with path.open("xb") as stream:
            np.savez(stream, *buffers)
        files.append(path.name)
        lines.append({"batch": batch, "calls": calls, "equal_outputs": _same(ordinary[-1], buffers),
                      "output_buffers_ordinary": len({tuple(v.ctypes.data for v in row) for row in ordinary}),
                      "output_buffers_bound": len(written)})
    return {"files": files + [report(root, "buffers", {
        "shapes": lines, "provider": "CPU", "device_transfers": None,
        "note": "On the CPU nothing moves to or from a device, so only host output buffers are counted."})]}


def _check_buffers(data, result, root):
    d, out = given(root, data), load(root, "buffers.json")
    plain = _session(_model(root, d["model"]), "none")
    for number, line in enumerate(out["shapes"]):
        with np.load(root / f"outputs-{number}.npz", allow_pickle=False) as saved:
            bound = [saved[name] for name in saved.files]
        if not (_same(bound, plain.run(None, _feeds(plain, d, line["batch"]))) and line["equal_outputs"]
                and line["output_buffers_bound"] == 1 and line["output_buffers_ordinary"] == line["calls"]):
            return False
    return [x["batch"] for x in out["shapes"]] == d.get("batches", [1, 4])


# 708 ----------------------------------------------------------------------
def cache_model(data, root):
    d = given(root, data)
    level = d.get("level", "all")
    require(level in ("basic", "extended", "all"), "Choose basic, extended or all optimizations.")
    model = _model(root, d["model"])
    assumed = {"model_sha256": hashlib.sha256(model).hexdigest(), "onnxruntime": _ort().__version__,
               "provider": CPU[0], "machine": platform.machine(), "processor": platform.processor(), "level": level}
    old = None
    if d.get("cache"):
        source(root, d["cache"], (".json",))
        old = load(root, d["cache"])
        require(type(old) is dict and type(old.get("assumed")) is dict and type(old.get("file")) is str,
                "That is not a cache record made by this tool.")
    changed = sorted(k for k in assumed if old and old["assumed"].get(k) != assumed[k])
    reused = False
    if old and not changed:
        try:
            reused = digest(source(root, old["file"], (".onnx",), MODEL_BYTES)) == old.get("sha256")
        except FileNotFoundError:
            pass
        if not reused:
            changed = ["optimized_file"]
    files = []
    if reused:
        name = old["file"]
    else:
        name = "optimized.onnx" if not (root / "optimized.onnx").exists() else "optimized-new.onnx"
        _session(model, level, optimized_model_filepath=str(target(root, name)))
        files.append(name)
    feeds_from = _session(model, "none")
    feeds = _feeds(feeds_from, d, integer(d.get("batch", 1), 1, 1024))
    equal = _same(_run(feeds_from, feeds), _run(_session(_model(root, name), "none"), feeds))
    require(equal, "The optimized model gave different results, so it was not kept.")
    path = source(root, name)
    files.append(report(root, "cache-record" if not reused else "cache-check", {
        "assumed": assumed, "file": name, "sha256": digest(path), "reused": reused,
        "rebuilt_because": changed, "equal_outputs": equal}))
    return {"files": files}


def _check_cache(data, result, root):
    d, out = given(root, data), load(root, result["files"][-1])
    original, kept = _session(_model(root, d["model"]), "none"), _session(_model(root, out["file"]), "none")
    feeds = _feeds(original, d, d.get("batch", 1))
    return (out["assumed"]["model_sha256"] == hashlib.sha256(_model(root, d["model"])).hexdigest()
            and out["assumed"]["onnxruntime"] == _ort().__version__
            and out["sha256"] == hashlib.sha256(_model(root, out["file"])).hexdigest()
            and out["reused"] == (out["file"] not in result["files"])
            and _same(original.run(None, feeds), kept.run(None, feeds)))


# 709 ----------------------------------------------------------------------
def _together(model, d, threads, active, calls, warmup):
    sessions = [_session(model, threads=threads) for _ in range(active)]
    feeds = _feeds(sessions[0], d, integer(d.get("batch", 1), 1, 1024))
    _run(sessions[0], feeds)
    gate, times = threading.Barrier(active), [[] for _ in range(active)]
    asked, failed = threading.Event(), []

    def work(n):
        try:
            gate.wait(30)
            for call in range(warmup + calls):
                if asked.is_set():
                    return
                started = time.perf_counter()
                sessions[n].run(None, feeds)
                if call >= warmup:
                    times[n].append((time.perf_counter() - started) * 1000)
        except Exception as exc:  # noqa: BLE001
            failed.append(exc)

    workers = [threading.Thread(target=work, args=(n,), daemon=True) for n in range(active)]
    for worker in workers:
        worker.start()
    while any(worker.is_alive() for worker in workers):
        if cancelled():
            asked.set()
        time.sleep(.02)
    stopped(cancelled)
    require(not failed, "The model failed while running under load.")
    return [t for row in times for t in row]


def cpu_contention(data, root):
    d = given(root, data)
    goal = amount(d["target_ms"], 0.001, 600_000)
    cores = os.cpu_count() or 1
    choices = sorted({integer(t, 1, 64) for t in entries(d.get("threads", [1, 2, 4]), 6)})
    choices = [t for t in choices if t <= cores] or [1]
    calls, warmup = integer(d.get("calls", 30), 10, 100), integer(d.get("warmup", 3), 0, 20)
    model, rows = _model(root, d["model"]), []
    for threads in choices:
        for active in (1, 2):
            times = _together(model, d, threads, active, calls, warmup)
            rows.append({"threads": threads, "active": active, "latency_ms": times,
                         "p95_ms": float(np.percentile(times, 95))})
    kept = [t for t in choices if all(r["p95_ms"] <= goal for r in rows if r["threads"] == t)]
    best = min(kept, key=lambda t: next(r["p95_ms"] for r in rows if (r["threads"], r["active"]) == (t, 2)),
               default=None)
    return {"files": [report(root, "threads", {
        "target_ms": goal, "measured": rows, "meet_target": kept, "best": best, "logical_cpus": cores,
        "note": "Measured on the CPU just now; other work on this device changes these times."})]}


def _check_contention(data, result, root):
    d, out = given(root, data), load(root, "threads.json")
    calls, verdict = d.get("calls", 30), {}
    for row in out["measured"]:
        times = sorted(row["latency_ms"])
        place = (len(times) - 1) * .95
        low = int(place)
        p95 = times[low] + (times[min(low + 1, len(times) - 1)] - times[low]) * (place - low)
        if len(times) != calls * row["active"] or times[0] <= 0 or abs(p95 - row["p95_ms"]) > 1e-6:
            return False
        verdict[row["threads"]] = verdict.get(row["threads"], True) and p95 <= d["target_ms"]
    return (len(out["measured"]) == 2 * len(verdict) and out["meet_target"] == [t for t, ok in verdict.items() if ok]
            and (out["best"] in out["meet_target"] if out["meet_target"] else out["best"] is None))


# 710 ----------------------------------------------------------------------
# names a quantizer gives the float value that stands in for an original tensor
_STANDS_IN = ("", "_DequantizeLinear_Output", "_dequantized")


def _refuse_outside_data(message):
    """No tensor anywhere in the model may point at another file."""
    if message.DESCRIPTOR.name == "TensorProto" and (message.data_location == 1 or message.external_data):
        raise ValueError("The model keeps weights in another file. Choose a self-contained ONNX file.")
    for field, value in message.ListFields():
        if field.type == field.TYPE_MESSAGE:
            for item in ([value] if hasattr(value, "ListFields") else value):
                if hasattr(item, "ListFields"):
                    _refuse_outside_data(item)


def _opened(root, name):
    """The model, and every float tensor its steps produce made visible as an output."""
    import onnx
    try:
        model = onnx.load_model_from_string(_model(root, name))
        _refuse_outside_data(model)
        require(all(n.domain in ("", "ai.onnx") for n in model.graph.node) and not model.functions,
                "Models with vendor-only operators cannot be independently checked, so they are refused.")
        require(0 < len(model.graph.node) <= 2000, "The model needs 1 to 2000 steps.")
        graph = onnx.shape_inference.infer_shapes(model).graph
    except ValueError:
        raise
    except Exception:  # noqa: BLE001
        raise ValueError("The model could not be read. Choose a complete ONNX file.") from None
    known = {v.name: v for v in (*graph.value_info, *graph.output)}
    floats = (onnx.TensorProto.FLOAT, onnx.TensorProto.DOUBLE, onnx.TensorProto.FLOAT16)
    order = [o for n in model.graph.node for o in n.output
             if o in known and known[o].type.tensor_type.elem_type in floats]
    listed = {o.name for o in model.graph.output}
    model.graph.output.extend(known[o] for o in order if o not in listed)
    return model, order


def _relative_error(want, got):
    want, got = np.asarray(want, np.float64), np.asarray(got, np.float64)
    return float(np.linalg.norm(want - got) / (np.linalg.norm(want) + 1e-12))


@guarded(710, "models or inputs")
def quantization_error(data, root):
    d = given(root, data)
    limit = amount(d.get("threshold", 0.05), 1e-6, 10)
    sides = {}
    for side, field in (("float", "float_model"), ("quantized", "quantized_model")):
        model, order = _opened(root, d[field])
        sides[side] = (_session(model.SerializeToString(), "none"), order)
    (plain, order), (small, others) = sides["float"], sides["quantized"]
    feeds = _feeds(plain, d, integer(d.get("batch", 1), 1, 1024))
    require({i.name for i in small.get_inputs()} == set(feeds), "The two models take differently named inputs.")
    values = {}
    for side, session in (("float", plain), ("quantized", small)):
        values[side] = dict(zip([o.name for o in session.get_outputs()], _run(session, feeds)))
    layers, unmapped = [], []
    for name in order:
        stand_in = next((name + end for end in _STANDS_IN if name + end in others), None)
        if stand_in is None:
            unmapped.append(name)
            continue
        want, got = values["float"][name], values["quantized"][stand_in]
        if want.shape != got.shape:
            unmapped.append(name)
            continue
        error = _relative_error(want, got)
        require(np.isfinite(error), "A model produced values that are not numbers.")
        layers.append({"tensor": name, "compared_with": stand_in, "relative_error": error, "large": error > limit})
    require(layers, "No tensor of the two models could be matched by name.")
    return {"files": [report(root, "quantization-error", {
        "threshold": limit, "layers_in_model_order": layers,
        "first_large": next((x["tensor"] for x in layers if x["large"]), None),
        "worst": max(layers, key=lambda x: x["relative_error"])["tensor"], "unmapped": unmapped,
        "inputs": "supplied" if "inputs" in d else "repeatable random values, not your real data",
        "provider": "CPU",
        "note": "Error is the size of the difference divided by the size of the float tensor. An error carries "
                "into later layers, so look at the first large one. Integer arithmetic differs between "
                "processors by about 0.01."})]}


def _check_quantization(data, result, root):
    """Run both models again with the ONNX reference evaluator, a separate implementation.

    ONNX Runtime's integer kernels can saturate on some processors, so the two
    may differ by about a hundredth; a wrong report differs by far more.
    """
    from onnx.reference import ReferenceEvaluator
    d, out = given(root, data), load(root, "quantization-error.json")
    seen = []
    for field in ("float_model", "quantized_model"):
        model, order = _opened(root, d[field])
        feeds = _feeds(_session(model.SerializeToString(), "none"), d, d.get("batch", 1))
        # ponytail: the evaluator lacks the old quantize steps; a model needing other old meanings fails closed
        if any(n.op_type in ("QuantizeLinear", "DequantizeLinear") for n in model.graph.node):
            for opset in model.opset_import:
                if opset.domain in ("", "ai.onnx"):
                    opset.version = max(opset.version, 19)
        names = [o.name for o in model.graph.output]
        try:
            seen.append((order, dict(zip(names, ReferenceEvaluator(model).run(None, feeds)))))
        except Exception:  # noqa: BLE001 - a result that cannot be rechecked is not proven
            return False
    (order, plain), (_, small) = seen
    for line in out["layers_in_model_order"]:
        error = _relative_error(plain[line["tensor"]], small[line["compared_with"]])
        if abs(error - line["relative_error"]) > 0.02 + 0.05 * error or line["large"] != (
                line["relative_error"] > out["threshold"]):
            return False
    mapped = [x["tensor"] for x in out["layers_in_model_order"]]
    return (sorted(mapped + out["unmapped"]) == sorted(order)
            and out["first_large"] == next((x["tensor"] for x in out["layers_in_model_order"] if x["large"]), None))


def _quantization_example(root):
    """The tiny model, and a copy whose second weight table is rounded very coarsely."""
    import onnx
    from onnx import numpy_helper
    model = onnx.load_model_from_string(tiny_model(hidden=32))
    weights = next(w for w in model.graph.initializer if w.name == "down")
    values = numpy_helper.to_array(weights)
    step = float(np.abs(values).max()) / 2
    weights.CopyFrom(numpy_helper.from_array(np.round(values / step).astype(np.int8), "down_q"))
    model.graph.initializer.extend([numpy_helper.from_array(np.float32(step), "down_step"),
                                    numpy_helper.from_array(np.int8(0), "down_zero")])
    model.graph.node.insert(0, onnx.helper.make_node("DequantizeLinear", ["down_q", "down_step", "down_zero"],
                                                     ["down"]))
    return {"float_model": write(root, "float.onnx", tiny_model(hidden=32)),
            "quantized_model": write(root, "quantized.onnx", model.SerializeToString()), "batch": 4}


# ----------------------------------------------------------------------
def _sample(**settings):
    return lambda root: {"model": write(root, "tiny.onnx", tiny_model()), **settings}


TOOLS = (
    Tool(706, operator_timing, _sample(batch=64), _check_timing, scope="bounded",
         limits="CPU only, self-contained ONNX files up to 8 MiB. Times do not apply to a graphics card.",
         aliases=("find the slowest operators in this model", "profile this onnx model")),
    Tool(707, buffer_reuse, _sample(), _check_buffers, scope="bounded",
         limits="CPU only: counts reused output buffers. Savings in device transfers are not measured.",
         aliases=("reuse output buffers for this model", "bind model buffers")),
    Tool(708, cache_model, _sample(), _check_cache, scope="bounded",
         limits="CPU only. The cache belongs to this model, ONNX Runtime version and processor.",
         aliases=("cache an optimized copy of this model", "preoptimize this onnx model")),
    Tool(709, cpu_contention, _sample(target_ms=1000, calls=10, threads=[1, 2]), _check_contention, scope="bounded",
         limits="CPU only, one and two copies of one model. Voice and other apps are not in the test.",
         aliases=("find the best cpu threads for this model", "test cpu contention for this model")),
    Tool(710, quantization_error, _quantization_example, _check_quantization, scope="bounded",
         limits="CPU only, two self-contained ONNX files up to 8 MiB with standard operators. Tensors are "
         "matched by name; the rest are listed as unmapped.",
         aliases=("quantization error localization",)),
)
