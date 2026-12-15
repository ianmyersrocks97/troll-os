"""W07. Inspect exactly two pinned GGUF directories offline. No model invocation."""
from collections import Counter
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import struct
import sys
import time

ROOT = Path(__file__).absolute().parents[1]
sys.path.append(str(ROOT / "ops"))
import check_s0_05_routes as routes

require = routes.require
PREFLIGHT = "ledger/overseer/packets/W07/a1/s9-model-identity.json"
PUBLIC = "ledger/overseer/packets/S0-05/a1/s9-public-route-evidence.json"
GATEWAY = "scaffold/config/litellm.config.yaml"
SWAP = "scaffold/config/llama-swap.yaml"
PINS = "pins.yaml"
ANCHOR = "340aa0d4029e2bad271ecbb21c9529d7b2242c0c159791dcff00394b09059842"
PATHS = {
    "nanbeige": "C:/hexGenieOS/models/Nanbeige4.3-3B-Q4_K_M.gguf",
    "incumbent": r"D:\LMStudio\models\lmstudio-community\gpt-oss-20b-GGUF\gpt-oss-20b-MXFP4.gguf",
}
STOPS = ("STOP", "ledger/overseer/STOP", "ledger/overseer/packets/W07-PROFILE/a1/STOP")
CHUNK, PREFIX = 2**20, 16 * 2**20


def guard(deadline):
    require(time.monotonic() < deadline, "timeout")
    for marker in STOPS:
        try:
            (ROOT / marker).lstat()
        except FileNotFoundError:
            continue
        raise ValueError("stop")


def identity(info):
    require(info.st_ino and not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            "redirect or unknown identity")
    return info.st_dev, info.st_ino


def regular(info):
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "file kind")
    return identity(info), info.st_size, info.st_mtime_ns


def snapshot(path):
    parents = []
    for directory in reversed(path.parents):
        info = directory.lstat()
        require(stat.S_ISDIR(info.st_mode), "ancestor")
        parents.append(identity(info))
    return parents, regular(path.lstat())


@contextmanager
def window(key, size=None):
    # Resolve only fixed names. Keep each original open through the comparison.
    if size is None:
        require(key in (PREFLIGHT, PUBLIC, PINS, GATEWAY, SWAP), "unknown control")
        path = ROOT / key
    else:
        require(key in PATHS and type(size) is int and 0 < size <= 16 * 2**30, "unknown artifact")
        path = Path(PATHS[key])
        require(path.is_absolute(), "absolute path required")
    before = snapshot(path)
    file = before[1]
    require(0 < file[1] <= 262144 if size is None else file[1] == size, "size")
    with path.open("rb", buffering=0) as stream:
        def stable():
            require(regular(os.fstat(stream.fileno())) == file and snapshot(path) == before,
                    "identity changed")
        stable()
        yield stream, file
        stable()


def stream_digest(stream, size, expected, deadline):
    digest, prefix = sha256(), bytearray()
    while size:
        guard(deadline)
        block = stream.read(min(CHUNK, size))
        require(0 < len(block) <= min(CHUNK, size), "short read")
        digest.update(block)
        if len(prefix) < PREFIX:
            prefix.extend(block[:PREFIX - len(prefix)])
        size -= len(block)
    guard(deadline)
    require(not stream.read(1) and digest.hexdigest() == expected, "artifact binding")
    return prefix


def bind(key, pin, historic, observed):
    require(pin["path"] == PATHS[key] and pin["filename"] == Path(PATHS[key]).name
            and pin["status"] == "ADMITTED" and type(pin["size_bytes"]) is int
            and 0 < pin["size_bytes"] <= 16 * 2**30
            and re.fullmatch("[0-9a-f]{64}", pin["sha256"])
            and re.fullmatch("[0-9a-f]{40}", pin["revision"]), "pin")
    subset = ("filename", "sha256", "revision", "license", "status", "size_bytes")
    require(routes.same(historic, {k: pin[k] for k in subset})
            and observed["sha256"] == pin["sha256"] and observed["revision"] == pin["revision"]
            and observed["filename"] == pin["filename"]
            and routes.same(observed["bytes"], pin["size_bytes"]), "identity disagreement")


def controls(stack, deadline):
    def read(name, expected):
        stream, (_, size, _) = stack.enter_context(window(name))
        return bytes(stream_digest(stream, size, expected, deadline))

    pre = routes.parse(read(PREFLIGHT, ANCHOR))
    require(pre["runtime"] == "NOT_RUN", "unexpected execution")
    refs = pre["inputs"]
    public = read(PUBLIC, refs[PUBLIC])
    history = routes.historical(public)
    prior = routes.parse(public)
    require(prior["incumbent_thinking"] is None and routes.same(prior["second_route_config"], dict(
        line=18, configured_context=4096, configured_parallel=1, configured_reasoning="off",
        actual_process="not inspected")), "configuration disagreement")
    for name in (GATEWAY, SWAP, PINS):
        require(refs[name] == prior["inputs"][name], "input binding")
    # pins.yaml is JSON. Both configs are exact byte locks, never evaluated.
    read(GATEWAY, refs[GATEWAY])
    read(SWAP, refs[SWAP])
    pins = json.loads(read(PINS, refs[PINS]), object_pairs_hook=routes.unique)["models"]
    observed = pre["observed"][1]["evidence"]
    require(pins.keys() == observed.keys() == prior["pins_metadata"].keys() == PATHS.keys(),
            "both artifacts required")
    for key, pin in pins.items():
        bind(key, pin, prior["pins_metadata"][key], observed[key])
    require(len({p["sha256"] for p in pins.values()}) == 2, "no distinct alternate")
    return observed, history


# GGML type: (name, elements per block, bytes per block). Narrow subset only.
TYPES = {0: ("F32", 1, 4), 1: ("F16", 1, 2), 8: ("Q8_0", 32, 34),
         12: ("Q4_K", 256, 144), 13: ("Q5_K", 256, 176), 14: ("Q6_K", 256, 210),
         30: ("BF16", 1, 2), 39: ("MXFP4", 32, 17)}


def directory(data, size, deadline):
    """Bounded GGUF v3 little-endian subset. Opaque strings are skipped in place."""
    require(0 < len(data) <= PREFIX and type(size) is int
            and len(data) <= size <= 16 * 2**30, "bounds")
    cursor = 0

    def advance(n):
        nonlocal cursor
        require(0 <= n <= len(data) - cursor, "truncated")
        cursor += n
        return cursor - n

    def read(fmt):
        return struct.unpack_from("<" + fmt, data, advance(struct.calcsize("<" + fmt)))[0]

    def name(limit):
        n = read("Q")
        require(0 < n <= limit, "identifier length")
        start = advance(n)
        value = bytes(data[start:cursor])
        require(re.fullmatch(rb"[a-zA-Z0-9_.-]+", value), "identifier")
        return value.decode("ascii")

    def skip(kind, count):
        widths = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 10: 8, 11: 8, 12: 8}
        if kind in widths:
            advance(count * widths[kind])
        elif kind in (7, 8):
            require(count <= (len(data) - cursor) // (8 if kind == 8 else 1), "array")
            for i in range(count):
                if i % 8192 == 0:
                    guard(deadline)
                if kind == 7:
                    require(read("B") <= 1, "boolean")
                else:
                    length = read("Q")
                    require(length <= 2**20, "string")
                    advance(length)
        else:
            raise ValueError("unknown or nested value")

    require(read("4s") == b"GGUF" and read("I") == 3, "header")
    tensors, fields = read("Q"), read("Q")
    require(1 <= tensors <= 512 and 1 <= fields <= 64, "counts")
    keys, values, architecture = set(), {}, None
    guard(deadline)
    for _ in range(fields):
        key, kind = name(128), read("I")
        require(key not in keys, "duplicate")
        keys.add(key)
        if key == "general.architecture":
            require(kind == 8, "architecture type")
            architecture = name(32)
        elif key in ("general.file_type", "general.alignment") or key.endswith(
                (".context_length", ".attention.head_count", ".attention.head_count_kv")):
            require(kind == 4, "integer type")
            values[key] = read("I")
        elif kind == 9:
            item, count = read("I"), read("Q")
            require(0 < count <= 524288, "array length")
            skip(item, count)
        else:
            skip(kind, 1)
    require(architecture and values.pop("general.alignment", 32) == 32, "architecture/alignment")
    file_type = values.pop("general.file_type", None)
    context = values.pop(f"{architecture}.context_length", 0)
    heads = values.pop(f"{architecture}.attention.head_count", 0)
    kv = values.pop(f"{architecture}.attention.head_count_kv", 0)
    require(file_type in (None, 15, 38), "file type")
    require(not values and 0 < context <= 2**20 and 0 < kv <= heads <= 1024
            and heads % kv == 0, "context or heads")

    guard(deadline)
    names, counts, spans = set(), Counter(), []
    for _ in range(tensors):
        label, dims = name(64), read("I")
        require(label not in names and 1 <= dims <= 4, "tensor directory")
        names.add(label)
        shape = [read("Q") for _ in range(dims)]
        kind, offset = read("I"), read("Q")
        require(kind in TYPES and offset % 32 == 0 and offset < size, "tensor type/offset")
        dtype, block, width = TYPES[kind]
        require(shape[0] <= 2**24 and shape[0] % block == 0, "block size")
        length = width
        shape[0] //= block
        for n in shape:
            require(0 < n <= min(2**24, size // length), "shape")
            length *= n
        spans.append((offset, (length + 31) & ~31))
        counts[dtype] += 1
    start = (cursor + 31) & ~31
    require(start <= len(data) and not any(data[cursor:start]), "alignment padding")
    end = 0
    for offset, length in sorted(spans):
        require(offset == end and length <= size - start - end, "layout")
        end += length
    require(start + end == size, "file extent")
    guard(deadline)
    return dict(architecture=architecture, declared_context=context, heads=heads, kv_heads=kv,
                file_type=file_type, tensor_types=dict(counts), tensors=tensors, fields=fields,
                directory_end=cursor)


# Exact expectations for these two digests. The parser must independently reproduce them.
EXPECTED = {
    "nanbeige": ("nanbeige", 524288, 48, 8, 15, {"F32": 45, "Q4_K": 88, "Q5_K": 12,
                                               "Q6_K": 52, "Q8_0": 4}),
    "incumbent": ("gpt-oss", 131072, 64, 8, 38, {"F32": 289, "Q8_0": 98, "MXFP4": 72}),
}


def profile(key, row, metadata):
    require(row["filename"] == Path(PATHS[key]).name and routes.same(row["version"], 3)
            and all(routes.same(row[k], metadata[k]) for k in ("tensors", "fields"))
            and sum(metadata["tensor_types"].values()) == row["tensors"], "inventory binding")
    fields = ("architecture", "declared_context", "heads", "kv_heads", "file_type", "tensor_types")
    facts = tuple(metadata[k] for k in fields)
    require(routes.same(facts, EXPECTED[key]), "incompatible profile")
    return dict(zip(fields, facts), sha256=row["sha256"], bytes=row["bytes"],
                pinned_revision=row["revision"], version=3, fields=row["fields"],
                tensors=row["tensors"], directory_end=metadata["directory_end"])


def inspect():
    require(os.name == "nt" and Path.cwd() == ROOT, "platform/root")
    deadline = time.monotonic() + 180
    guard(deadline)
    with ExitStack() as stack:
        records, history = controls(stack, deadline)
        files = {k: stack.enter_context(window(k, records[k]["bytes"]))
                 for k in PATHS}
        require(len({stamp[0] for _, stamp in files.values()}) == 2, "same artifact")
        profiles = {}
        for key, (stream, stamp) in files.items():
            row = records[key]
            data = stream_digest(stream, stamp[1], row["sha256"], deadline)
            require(sha256(data[:24]).hexdigest() == row["first24_sha256"], "header binding")
            metadata = directory(data, stamp[1], deadline)
            del data
            profiles[key] = profile(key, row, metadata)
    guard(deadline)
    # Fixed projection of the verified configs. Only the swap command sets a context here.
    return dict(
        profiles=profiles,
        configured=dict(
            gateway="LiteLLM", default_order=[routes.DEFAULT, routes.SECOND],
            incumbent=dict(aliases=[routes.DEFAULT, "incumbent"], model=routes.INC,
                           backend_id="openai/gpt-oss-20b", server="LM Studio",
                           saved_context_comment=8192, configured_context=None, thinking=None),
            nanbeige=dict(aliases=[routes.SECOND], model=routes.ALT, backend_id="nanbeige4.3-3b",
                          server="llama-swap 282 -> llama-server b12977",
                          configured_context=4096, slots=1, reasoning="off")),
        s0_05=history, s0_05_input_tokens=None, s0_05_output_tokens=None,
        s0_05_expected_reasoning_effort=routes.PARAMS["reasoning_effort"],
        current=dict(execution="NOT_RUN", process=None, served_by=None, context=None,
                     reasoning=None, health=None, eligibility=None, switching=None, recovery=None))


if __name__ == "__main__":
    if len(sys.argv) != 1:
        raise SystemExit("no arguments accepted")
    try:
        print(json.dumps(inspect(), sort_keys=True, indent=2))
    except Exception:
        raise SystemExit("profile check refused: both exact inputs and bindings required") from None
