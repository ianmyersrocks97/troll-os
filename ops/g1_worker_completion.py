"""Bounded Notes classification in a disposable, CPU-only Windows worker.

The CLI performs a zero-tensor vocabulary test only. Real calls must originate
in the reviewed HIVE broker and consume a single-use, exact-request grant.
No paths, model parameters, grammar or executable names come from the wire.
"""
import base64
from contextlib import contextmanager
import ctypes as C
from datetime import date, datetime, timezone
from hashlib import sha256
import json
import msvcrt
import os
from pathlib import Path
import re
import secrets
import select
import shutil
import socket
import struct
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    # Keep transfer identity stable when the CLI is the test harness.
    sys.modules["ops.g1_worker_completion"] = sys.modules[__name__]

from ops import g1_worker as worker, g1_token_gate as gate, g1_journey as journey
from ops.g1_worker import require
from tools import g1_token_candidates as grammar

METADATA = Path("D:/hive-work/genesis-checks-1217/metadata")
ZERO = {"nanbeige": "1343400387f2e5600c54c6368cdf1a7ca35567c24af8496f9b25d3784ed0ac81",
        "incumbent": "f8922999b8129b99a137077661eaa1554e2c6be3f04ed5006e2d3fa9b4771279"}
MEMORY = {"nanbeige": 5 << 30, "incumbent": 15 << 30}
NETWORK = {10013: "WSAEACCES", 10061: "WSAECONNREFUSED", 10060: "WSAETIMEDOUT"}
# Include the complete response envelope in every candidate. Never open an
# analysis channel or decode untrusted tokens to search for a delimiter.
FRAMES = {
    "nanbeige": ("\n</think>\n\n", "<|im_end|>", (13, 166104, 13, 13), 166101),
    "incumbent": ("<|channel|>final<|message|>", "<|return|>", (200005, 17196, 200008), 200002),
}


def headroom(extra):
    memory = (C.c_uint64 * 8)()
    memory[0] = 64
    require(worker.bind(worker.kernel, "GlobalMemoryStatusEx", worker.W.BOOL, worker.P)(memory)
            and memory[2] > (8 << 30) + extra, "RAM floor")
    require(shutil.disk_usage("C:/").free > 50_000_000_000 and
            shutil.disk_usage("D:/").free > 64_464_000_000, "disk floor")


def _ids(ids):
    return struct.pack("<" + "i"*len(ids), *ids)


def _read_ids(raw):
    data = base64.b64decode(raw, validate=True)
    require(data and len(data) % 4 == 0 and base64.b64encode(data) == raw, "invalid ID block")
    return list(struct.unpack("<" + "i"*(len(data)//4), data))


def prepare(name, packet, expected_id, day):
    """Both tokenizers must independently agree on prompt and every output branch."""
    require(type(name) is str and name in ZERO and type(day) is date, "unknown route")
    text = gate.prompt(name, packet, expected_id, day).encode("utf-8")
    require(0 < len(text) <= 2048, "fixture text bound")
    path = METADATA / name / "tokenizer.json"
    require(path.resolve() == path and path.stat().st_size == gate.TOKENIZER[name][0],
            "tokenizer path or size")
    vocab = path.read_bytes()
    inputs = gate.reference_ids(name, packet, expected_id, day, vocab)
    import tokenizers
    tokenizer = tokenizers.Tokenizer.from_buffer(vocab)
    keys = grammar.keys(packet)
    candidates = {}
    records = bytearray()
    ids_blob = bytearray()
    prefix, stop, start_ids, eos = FRAMES[name]
    for raw in grammar.candidates(keys):
        framed = prefix + raw + stop
        raw_bytes = framed.encode("ascii")
        # A standalone Nanbeige continuation introduces a spurious leading metaspace.
        joined = tokenizer.encode(text.decode("utf-8") + framed, add_special_tokens=False).ids
        require(joined[:len(inputs)] == inputs, "answer rewrites prompt boundary")
        ids = joined[len(inputs):]
        gate.verify_output_ids(name, ids)
        require(0 < len(raw_bytes) <= 96 and len(ids) == len(start_ids)+5*len(keys)+2
                and tuple(ids[:len(start_ids)]) == start_ids and ids[-1] == eos
                and tokenizer.decode(ids, skip_special_tokens=False) == framed,
                "answer tokenizer or envelope mismatch")
        records.extend(bytes([len(raw_bytes)]) + raw_bytes)
        ids_blob.extend(bytes([len(ids)]) + _ids(ids))
        candidates[tuple(ids)] = raw
    require(len(candidates) == 3**len(keys), "candidate collision or omission")
    grammar.check_distinct(candidates)
    fingerprint = sha256(ids_blob).digest()
    packet_bytes = (struct.pack("<IBH", 0x31474748, 1 if name == "nanbeige" else 2, len(text)) + text +
                    struct.pack("<H", len(inputs)) + _ids(inputs) + bytes([len(candidates)]) +
                    records + fingerprint)
    require(len(packet_bytes) <= 4096, "fixture pipe bound")
    return packet_bytes, inputs, candidates, fingerprint, tokenizer


def parse_reply(name, mode, reply, prepared):
    _, expected, choices, fingerprint, tokenizer = prepared
    match = re.fullmatch(rb"G1 (VOCAB|IDS) ([A-Za-z0-9+/=]+) ([A-Za-z0-9+/=]+) "
                         rb"(-|[A-Za-z0-9+/=]+) (10013|10061|10060) (\-|[0-9,]+) ([0-9,]+) (0)\r?\n", reply)
    require(match is not None and mode in ("vocab", "complete") and
            match[1] == (b"VOCAB" if mode == "vocab" else b"IDS"), "invalid response mode")
    inputs = _read_ids(match[2])
    gate.check_ids(name, inputs, 2048)
    require(inputs == expected and match[3] == base64.b64encode(fingerprint),
            "native prompt or answer tokens differ")
    result = dict(input_ids=inputs, candidates_sha256=fingerprint.hex(), model=name,
                  classification_options=len(choices), tcp_loopback=NETWORK[int(match[5])],
                  constrained=True, gpu_offload=bool(int(match[8])))
    options = tuple(map(int, match[7].split(b",")))
    require(options == (0, 0, 0, 0, int(mode == "complete"), int(mode == "vocab")), "native options changed")
    result["configured"] = dict(zip(("gpu_layers", "offload_kv", "offload_ops", "load",
                                     "check_tensors", "vocab_only"), options))
    if mode == "vocab":
        require(match[4] == match[6] == b"-", "unexpected generation")
        return dict(result, status="VOCAB_ONLY", activation=False, model_loaded=False)
    observed = tuple(map(int, match[6].split(b",")))
    require(observed == (4096, 4096, 1, 1, 1, 0), "native runtime mismatch")
    result.update(zip(("context", "context_seq", "parallel", "threads", "batch_threads", "offload"), observed))
    output = _read_ids(match[4])
    gate.verify_output_ids(name, output)
    require(tuple(output) in choices, "unknown classification path")
    prefix, stop, _, _ = FRAMES[name]
    answer = choices[tuple(output)]
    require(tokenizer.decode(output, skip_special_tokens=False) == prefix + answer + stop,
            "invalid final decoding")
    return dict(result, status="CONSTRAINED_COMPLETION", output_ids=output, answer=answer, framed=True,
                model_loaded=True, output_limit=128)


@contextmanager
def locked_file(path, expected_size, digest):
    """Use a non-inheritable read-only handle. Disallow mutation/replacement until process exit."""
    require(path.resolve() == path, "indirect GGUF")
    create = worker.bind(worker.kernel, "CreateFileW", worker.P, worker.W.LPCWSTR,
                         worker.D, worker.D, worker.P, worker.D, worker.D, worker.P)
    handle = create(str(path), 0x80000000, 1, None, 3, 0x80, None)
    worker.checked(handle != worker.P(-1).value)
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        worker.box.close(handle)
        raise
    with os.fdopen(fd, "rb", buffering=0) as stream:
        require(os.fstat(fd).st_size == expected_size, "GGUF size changed")
        h = sha256()
        start = time.monotonic()
        while chunk := stream.read(8 << 20):
            worker.guard()
            require(time.monotonic() - start < 300, "GGUF verification timeout")
            h.update(chunk)
        require(h.hexdigest() == digest, "GGUF content changed")
        stream.seek(0)
        yield handle


class _Transfer:
    """Short-lived broker-owned envelope. Never deserialized from a client."""
    def __init__(self, name, mode, payload, handle):
        self.name, self.mode, self.payload, self.handle = name, mode, payload, handle
        self.used = False


def checked_transfer(transfer, mode):
    require(type(transfer) is _Transfer and not transfer.used and transfer.mode == mode
            and transfer.name in MEMORY and type(transfer.payload) is bytes
            and 0 < len(transfer.payload) <= 4096 and transfer.handle, "invalid worker transfer")
    transfer.used = True
    return transfer.payload, transfer.handle, MEMORY[transfer.name] if mode == "complete" else 768 << 20


def _run(name, packet, expected_id, day, *, mode):
    manifest, admission = worker.verify()
    require(mode in ("vocab", "complete"), "invalid mode")
    prepared = prepare(name, packet, expected_id, day)
    record = admission["models"][name]
    proof = {}
    if mode == "complete":
        from ops.g1_dispatch import check_grant, consume_grant
        scope = (name, packet, expected_id, day, mode, record["sha256"], prepared[3].hex())
        require(check_grant(*scope) is True, "broker grant denied")
    headroom(MEMORY[name] if mode == "complete" else 768 << 20)
    worker.RUNTIME.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=worker.RUNTIME, prefix="g1-worker-") as folder:
        work = Path(folder)
        worker.guard(work)
        if mode == "vocab":
            _, blob = grammar.probe.vocabulary_only(name, record)
            require(sha256(blob).hexdigest() == ZERO[name] and blob[8:16] == bytes(8), "vocabulary pin")
            path, size, digest = work / "vocab.gguf", len(blob), ZERO[name]
            with path.open("xb") as f:
                f.write(blob)
        else:
            path, size, digest = Path(record["path"]), record["size_bytes"], record["sha256"]
        env = worker.environment(work)
        outside = work / "outside"
        outside.write_bytes(secrets.token_bytes(32))
        before = worker.box.digest(outside)
        staged = worker.stage(work, manifest, env)
        with locked_file(path, size, digest) as handle, worker.profile(work, env) as sid, \
             socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(2)
            listener.settimeout(2)
            worker.box.positive(listener)
            transfer = _Transfer(name, mode, prepared[0], handle)
            if mode == "complete":
                worker.verify_stage(work, staged)
                headroom(MEMORY[name])
                worker.guard(work)
                proof = consume_grant(*scope, staged["worker.exe"])
                require(type(proof) is dict and proof.get("worker_sha256") == staged["worker.exe"],
                        "launch grant denied")
            details, reply = worker.launch(work, sid, env, staged, mode, listener.getsockname()[1],
                                           transfer=transfer)
            require(not select.select([listener], [], [], 0.1)[0], "worker reached loopback")
            worker.box.positive(listener)
            result = parse_reply(name, mode, reply, prepared)
            worker.verify_stage(work, staged)
            require(before == worker.box.digest(outside) and not os.path.lexists(work / "attempt"),
                    "outside modified")
    require(not os.path.lexists(work), "worker files remain")
    return dict(result, **details, **proof, artifact_sha256=digest, appcontainer=True, capabilities=0,
                process_limit=1, cpu_rate_percent=worker.CPU//100, worker_connections=0,
                child_launch="denied", input_write="denied", outside_read="denied",
                outside_write="denied", cleanup=True)


def complete(name, packet, trusted_request_id, day):
    """Called only by the active broker. Does not decide whether the labels are correct."""
    return _run(name, packet, trusted_request_id, day, mode="complete")


def probe(name, day=None):
    packet = journey.synthetic_request()
    return _run(name, packet, packet["request_id"], day or datetime.now(timezone.utc).date(), mode="vocab")


if __name__ == "__main__":
    for route in ZERO:
        observed = probe(route)
        ids = observed.pop("input_ids")
        print(json.dumps(dict(observed, input_count=len(ids),
                              input_sha256=sha256(journey.encode(ids)).hexdigest()), sort_keys=True),
              flush=True)
