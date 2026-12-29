"""Private Troll OS CPU path for the admitted Qwen3-Reranker-0.6B only.

EXTEND the existing reranking route with the image's tokenizers, NumPy and
ONNX Runtime. The fixed graph is a single matrix multiplication. No model
repository code, model search, network or general-purpose model loader.
"""
from __future__ import annotations

import hashlib
from importlib.util import find_spec
import json
import mmap
from pathlib import Path
import stat
import threading
import time

from scaffold.capabilities.core import Blocked

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
PACK = Path("/usr/share/hexgenie/models/Qwen3-Reranker-0.6B")
# pins.yaml / media_models, Qwen/Qwen3-Reranker-0.6B (Apache-2.0)
# e61197ed45024b0ed8a2d74b80b4d909f1255473. The owner approval and existing
# roster check are specific to this PC. Never bundle them in a public image.
FILES = {
    "approval.json": (1336, "92c1b74d12812f2eb6ee6f77443b992783cf3e2afc3009f185b6430e958474ac"),
    "receipt.json": (242, "afe827bfbdc90c65217ff243d6cc966ecca5cf76c31a87aed5bb4ec770f4e8e3"),
    "tokenizer.json": (11422654, "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4"),
    "model.safetensors": (1191588280, "27cd75a405b9c1b46b59abfd88aaa209e6fed2a1972cde9b70e7659537c5e65b"),
}
_BUSY = threading.Lock()
_MISSING = "Qwen 3 Reranker needs its approved local model, tokenizer, approval and load check on this PC."
_INVALID = "Qwen 3 Reranker files failed verification. No model was loaded."
DEPENDENCIES = ("numpy", "onnx", "onnxruntime", "tokenizers")
_RUNTIME = "Qwen 3 Reranker needs the local CPU runtime. Missing or unavailable: "


def _prompt(query, doc):
    # Same template as the isolated Windows rerank_worker.py (-I, standalone).
    return ('<|im_start|>system\nJudge whether the Document meets the requirements based on the Query and the Instruct provided. '
            'Note that the answer can only be "yes" or "no".<|im_end|>\n<|im_start|>user\n'
            '<Instruct>: Given a web search query, retrieve relevant passages that answer the query\n'
            f'<Query>: {query}\n<Document>: {doc}<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n')


def _trusted(info):
    if stat.S_ISREG(info.st_mode):
        return info.st_uid == info.st_gid == 0 and stat.S_IMODE(info.st_mode) == 0o444
    return info.st_uid == 0 and not info.st_mode & 0o022


def blocked_reason():
    """Cheap catalog check only. Verify every digest before decoding anything."""
    try:
        for path in (*PACK.parents, PACK):
            info = path.lstat()
            if not stat.S_ISDIR(info.st_mode) or not _trusted(info):
                return _MISSING
        for name, (size, _) in FILES.items():
            info = (PACK / name).lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_size != size or not _trusted(info):
                return _MISSING
    except OSError:
        return _MISSING
    missing = [name for name in DEPENDENCIES if find_spec(name) is None]
    if missing:
        return _RUNTIME + ", ".join(missing)
    return None


def _check(data, name, checkpoint):
    size, pin = FILES[name]
    digest = hashlib.sha256()
    if len(data) != size:
        raise Blocked(_INVALID)
    for i in range(0, size, 4 << 20):
        checkpoint()
        digest.update(data[i:i + (4 << 20)])
    if digest.hexdigest() != pin:
        raise Blocked(_INVALID)


def _matrix():
    # Debian's reference BLAS is slow for these projections. Use the same
    # bounded CPU provider as Model Scout, without saving an ONNX file.
    import onnx
    import onnxruntime as ort
    h = onnx.helper
    def tensor(name, shape):
        return h.make_tensor_value_info(name, onnx.TensorProto.FLOAT, shape)
    graph = h.make_graph([h.make_node("Gemm", ["x", "w"], ["z"], transB=1)], "projection",
                         [tensor("x", ["n", "k"]), tensor("w", ["m", "k"])], [tensor("z", ["n", "m"])])
    model = h.make_model(graph, ir_version=8, opset_imports=[h.make_opsetid("", 13)])
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    session = ort.InferenceSession(model.SerializeToString(), options, providers=["CPUExecutionProvider"])
    return lambda x, w: session.run(None, {"x": x, "w": w})[0]


def _scores(weights, tokenizer, settings, checkpoint):
    """Qwen3 grouped causal attention and tied yes/no output, in float32."""
    import numpy as np
    from tokenizers import Tokenizer
    tok = Tokenizer.from_str(tokenizer.decode("utf-8"))
    tok.no_padding()
    tok.no_truncation()
    query = settings["query"]
    rows = [tok.encode(_prompt(query, doc), add_special_tokens=False).ids for doc in settings["documents"]]
    if max(map(len, rows)) > 512 or sum(map(len, rows)) > 2048:
        raise Blocked("Shorten the passages. The local reranker accepts 512 tokens per pair and 2,048 in total.")
    end = 8 + int.from_bytes(weights[:8], "little")
    header = json.loads(weights[8:end])

    def weight(name, ids=None):
        # The entire file was pinned before reading the fixed BF16 layout.
        info = header["model." + name + ".weight"]
        raw = np.ndarray(info["shape"], "<u2", buffer=weights, offset=end + info["data_offsets"][0])
        if ids is not None:
            raw = raw[ids]
        return (raw.astype("<u4") << 16).view("<f4")

    def norm(x, scale):
        return x * (1.0 / np.sqrt((x * x).mean(axis=-1, keepdims=True) + 1e-6)) * scale

    project = _matrix()
    labels = weight("embed_tokens", [tok.token_to_id("no"), tok.token_to_id("yes")])
    # Walk the weights once per layer, keeping each passage's attention separate.
    # Repeated passes over 1.2 GB can evict earlier layers on a small USB machine.
    states = [weight("embed_tokens", ids) for ids in rows]
    for layer in range(28):
        prefix = f"layers.{layer}."
        projections = {}
        for x in states:
            n = len(x)
            phases = np.outer(np.arange(n, dtype="f"), 1e6 ** (-np.arange(64, dtype="f") / 64))
            cos, sin = np.cos(phases)[:, None, :], np.sin(phases)[:, None, :]
            future = np.triu_indices(n, 1)
            checkpoint()
            def linear(y, name):
                if name not in projections:
                    projections[name] = weight(prefix + name + "_proj")
                return project(y, projections[name])
            def rotary(y, name):
                z = linear(y, "self_attn." + name).reshape(n, -1, 128)
                z = norm(z, weight(prefix + "self_attn." + name + "_norm"))
                a, b = z[..., :64], z[..., 64:]
                return np.concatenate((a*cos - b*sin, b*cos + a*sin), axis=-1)
            y = norm(x, weight(prefix + "input_layernorm"))
            q = rotary(y, "q")
            k = np.repeat(rotary(y, "k"), 2, axis=1)
            v = np.repeat(linear(y, "self_attn.v").reshape(n, 8, 128), 2, axis=1)
            logits = (q.transpose(1, 0, 2) @ k.transpose(1, 2, 0)) * (128 ** -0.5)
            logits[:, future[0], future[1]] = -np.inf
            attention = np.exp(logits - logits.max(axis=-1, keepdims=True))
            attention /= attention.sum(axis=-1, keepdims=True)
            context = (attention @ v.transpose(1, 0, 2)).transpose(1, 0, 2).reshape(n, -1)
            x += linear(context, "self_attn.o")
            y = norm(x, weight(prefix + "post_attention_layernorm"))
            gate = linear(y, "mlp.gate")
            gate *= np.exp(-np.logaddexp(0, -gate))
            x += linear(gate * linear(y, "mlp.up"), "mlp.down")
    scores = []
    for x in states:
        no, yes = labels @ norm(x[-1], weight("norm"))
        scores.append(float(np.exp(-np.logaddexp(0, no - yes))))
    return scores


def rank(settings, stop, limit):
    if (type(settings) is not dict or set(settings) != {"query", "documents"} or type(settings["documents"]) is not list
            or not 2 <= len(settings["documents"]) <= 16
            or any(type(t) is not str or not t.strip() or len(t) > 1000 or any(ord(c) < 32 and c not in "\n\t" for c in t)
                   for t in [settings["query"], *settings["documents"]])):
        raise ValueError("Supply a question and two to sixteen short passages.")
    deadline = time.monotonic() + min(limit, 420)
    def checkpoint():
        if stop():
            raise InterruptedError
        if time.monotonic() >= deadline:
            raise Blocked("The reranker timed out. Try fewer or shorter passages.")

    if not _BUSY.acquire(blocking=False):
        raise Blocked("Another local reranking job is running.")
    try:
        checkpoint()
        if why := blocked_reason():
            raise Blocked(why)
        for name in ("approval.json", "receipt.json"):
            data = (PACK / name).read_bytes()
            _check(data, name, checkpoint)
        tokenizer = (PACK / "tokenizer.json").read_bytes()
        _check(tokenizer, "tokenizer.json", checkpoint)
        with (PACK / "model.safetensors").open("rb") as stream, mmap.mmap(
                stream.fileno(), 0, access=mmap.ACCESS_READ) as model:
            _check(model, "model.safetensors", checkpoint)
            try:
                scores = _scores(model, tokenizer, settings, checkpoint)
            except InterruptedError:
                raise
            except (ImportError, OSError) as exc:
                raise Blocked(_RUNTIME + ", ".join(DEPENDENCIES)) from exc
        checkpoint()
        ranking = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
        result = {"scores": scores, "ranking": ranking}
        if scores[ranking[0]] < .5 or scores[ranking[0]] - scores[ranking[1]] < .1:
            result["warning"] = ("No clear match. These are relative scores only. "
                                 "Check the passages or include more detail before relying on the order.")
        return json.dumps(result, allow_nan=False).encode()
    finally:
        _BUSY.release()
