"""What a model file says about itself, read without running it: GGUF (llama.cpp) and safetensors. Standard library only."""
from __future__ import annotations

import json
import math
import os
import struct

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

CTX = 4096                 # the router sends at most 2048 tokens in and takes 768 out
MIB = 1 << 20
MAX_HEADER = 256 * MIB     # a big vocabulary is a few MiB; more than this is not a model header
_SIZES = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
_STRING, _ARRAY = 8, 9


class BadModel(ValueError):
    """The file is not a whole model of a kind we know. The text is for the person."""


class _Reader:
    def __init__(self, f):
        self.f, self.size, self.seen = f, os.fstat(f.fileno()).st_size, 0

    def take(self, n):
        self.seen += n
        if n < 0 or self.seen > min(self.size, MAX_HEADER):
            raise BadModel("This model file is damaged or not complete.")
        data = self.f.read(n)
        if len(data) != n:
            raise BadModel("This model file is damaged or not complete.")
        return data

    def number(self, code):
        return struct.unpack("<" + code, self.take(struct.calcsize(code)))[0]

    def text(self):
        return self.take(self.number("Q")).decode("utf-8", "replace")

    def value(self, kind, keep):
        if kind == _STRING:
            return self.text() if keep else self.take(self.number("Q")) and None
        if kind == _ARRAY:
            inner, count = self.number("I"), self.number("Q")
            if inner in _SIZES:
                raw = self.take(struct.calcsize(_SIZES[inner]) * count)
                return list(struct.unpack(f"<{count}{_SIZES[inner]}", raw)) if keep and count <= 4096 else None
            if inner != _STRING:
                raise BadModel("This model file is damaged or not complete.")
            for _ in range(count):
                self.take(self.number("Q"))
            return None
        if kind not in _SIZES:
            raise BadModel("This model file is damaged or not complete.")
        return self.number(_SIZES[kind])


def _gguf(f):
    r = _Reader(f)
    r.take(4)
    version, tensors, count = r.number("I"), r.number("Q"), r.number("Q")
    if version not in (2, 3) or tensors > 1 << 20 or count > 1 << 16:
        raise BadModel("This model file is a GGUF version Troll OS does not know.")
    meta = {}
    for _ in range(count):
        key = r.text()
        meta[key] = r.value(r.number("I"), not key.startswith("tokenizer."))
    far = parameters = 0
    for _ in range(tensors):
        r.text()
        dims = r.number("I")
        if dims > 8:
            raise BadModel("This model file is damaged or not complete.")
        shape = struct.unpack(f"<{dims}Q", r.take(8 * dims))
        parameters += math.prod(shape) if shape else 0
        r.take(4)
        far = max(far, r.number("Q"))
    if tensors and r.seen + far >= r.size:   # the last piece starts after the end: a cut-off copy
        raise BadModel("This model file is damaged or not complete.")
    return meta, tensors, parameters


def _most(value):
    return max(value) if isinstance(value, list) and value else value or 0


def _about_gguf(f, size):
    meta, tensors, parameters = _gguf(f)
    arch = str(meta.get("general.architecture") or "")
    get = lambda name: meta.get(f"{arch}.{name}")  # noqa: E731
    pooling = get("pooling_type")
    if meta.get("general.type") == "mmproj" or arch == "clip":
        kind = "eyes"
    elif meta.get("general.type") not in (None, "model") or not tensors:
        kind = "other"
    elif (meta.get("split.count") or 1) > 1:
        raise BadModel("This is one part of a model that was cut into several files. Troll OS needs the model as one file.")
    elif pooling == 4:
        kind = "rerank"
    elif pooling in (1, 2, 3) or "bert" in arch:
        kind = "embed"
    else:
        kind = "chat"
    heads = _most(get("attention.head_count")) or 1
    head = get("attention.key_length") or _most(get("embedding_length")) // heads
    kv = 2 * 2 * _most(get("block_count")) * CTX * (_most(get("attention.head_count_kv")) or heads) * head
    experts = get("expert_count")
    return {"parameters": parameters, "experts": experts if type(experts) is int and experts > 0 else 0,
            "kind": kind, "format": "gguf", "title": str(meta.get("general.name") or "")[:120], "arch": arch[:40],
            # Weights, the conversation's memory at 16 bits, and 600 MiB of working space. After the first load the
            # service uses the size it measured instead.
            "need_mib": (size + kv) // MIB + 600}


def _about_safetensors(f, size):
    length = struct.unpack("<Q", f.read(8))[0]
    if not 2 <= length <= min(MAX_HEADER, size - 8):
        raise BadModel("This model file is damaged or not complete.")
    try:
        head = json.loads(f.read(length))
        end = max((v["data_offsets"][1] for k, v in head.items() if k != "__metadata__"), default=0)
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError):
        raise BadModel("This model file is damaged or not complete.") from None
    if not end or end + 8 + length != size:
        raise BadModel("This model file is damaged or not complete.")
    return {"kind": "other", "format": "safetensors", "title": "", "arch": "", "need_mib": size // MIB + 600}


def about(f):
    """{"kind": chat|embed|rerank|eyes|other, "format", "title", "arch", "need_mib"} of an open binary file. Raises BadModel."""
    size = os.fstat(f.fileno()).st_size
    f.seek(0)
    start = f.read(9)
    f.seek(0)
    try:
        if start[:4] == b"GGUF":
            return _about_gguf(f, size)
        if start[8:9] == b"{":
            return _about_safetensors(f, size)
    except (struct.error, TypeError, OverflowError, MemoryError):
        raise BadModel("This model file is damaged or not complete.") from None
    raise BadModel("This is not a GGUF or safetensors model file.")
