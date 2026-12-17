"""Synthetic CPU reference, no vendor implementation, ingress, or live index."""
import gc
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import time

for name in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[name] = "1"

import numpy as np
import psutil

HERE = Path(__file__).resolve().parent
PIN = "1ec66b78b1ddde95ed31fbc17a723125ea80cf6ee6a2053d645a9986ef6ad515"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


raw = (HERE / "protocol.json").read_bytes().replace(b"\r\n", b"\n")
require(digest(raw) == PIN, "protocol drift")
P = json.loads(raw)
N, D, B, K = (P[key] for key in ("rows", "dimensions", "batch", "k"))


def guard():
    root = HERE.parents[1]
    if any(os.path.lexists(root / name) for name in ("STOP", "ledger/overseer/STOP")):
        raise InterruptedError("STOP")


def source(block, count=B):
    g = np.random.default_rng([P["seed"], block])
    v = g.standard_normal((count, D), dtype=np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def pack(x):
    require(x.dtype == np.float32 and x.ndim == 2 and x.shape[1] == D
            and np.isfinite(x).all(), "invalid vector")
    scale = np.max(np.abs(x), axis=1) / np.float32(7)
    require((scale > 0).all(), "zero vector")
    u = (np.rint(x / scale[:, None]).clip(-7, 7) + 7).astype(np.uint8)
    return u[:, 0::2] | (u[:, 1::2] << 4), scale


def unpack(codes, scale):
    vals = np.empty((len(codes), D), dtype=np.float32)
    vals[:, 0::2] = codes & 15
    vals[:, 1::2] = codes >> 4
    vals -= 7
    vals *= scale[:, None]
    return vals


def stable_ids():
    return np.arange(101, 101 + N*3, 3, dtype="<u8")


def build(packed, forgotten=()):
    ids = stable_ids()
    keep = ~np.isin(ids, tuple(forgotten))
    keys = ids[keep]
    vectors = np.empty((len(keys), D//2 if packed else D), dtype=np.uint8 if packed else "<f4")
    scales = np.empty(len(keys) if packed else 0, dtype="<f4")
    cursor = 0
    for start in range(0, N, B):
        guard()
        rows = source(start//B)[keep[start:start+B]]
        part = slice(cursor, cursor + len(rows))
        if packed:
            vectors[part], scales[part] = pack(rows)
        else:
            vectors[part] = rows
        cursor += len(rows)
    require(cursor == len(keys), "missing rows")
    return keys, vectors, scales


def rescore(ids, queries):
    """Regenerate only blocks containing contenders. Keep no secondary float index."""
    ranks = np.empty_like(ids, dtype=np.float32)
    offsets = (ids.astype(np.int64) - 101) // 3
    for block in np.unique(offsets // B):
        guard()
        q, c = np.where(offsets // B == block)
        x = source(int(block))[offsets[q, c] % B]
        ranks[q, c] = np.einsum("ij,ij->i", x, queries[q])
    return np.array([row[np.lexsort((row, -score))[:K]] for row, score in zip(ids, ranks)])


def search(index, probes):
    keys, vectors, scales = index
    packed = len(scales) != 0
    scores = np.empty((len(probes), len(keys)), dtype=np.float32)
    for start in range(0, len(keys), B):
        guard()
        part = slice(start, start+B)
        x = unpack(vectors[part], scales[part]) if packed else vectors[part]
        scores[:, part] = probes @ x.T
    depth = P["rerank"] if packed else K
    return np.array([keys[np.lexsort((keys, -s))[:depth]] for s in scores])


def archive(index):
    return b"HI03-Q4-v1:" + b"".join(v.tobytes() for v in index)


def reopen(data, witness, forgotten):
    require(digest(data) == witness and data.startswith(b"HI03-Q4-v1:"), "stale or altered archive")
    expected = stable_ids()
    expected = expected[~np.isin(expected, tuple(forgotten))]
    n = len(expected)
    require(len(data) == 11 + n*(8 + D//2 + 4), "size")
    keys = np.frombuffer(data, "<u8", n, 11)
    require(np.array_equal(keys, expected), "forgotten or unstable ID")
    v = np.frombuffer(data, np.uint8, n*D//2, 11+8*n).reshape(n, D//2)
    scales = np.frombuffer(data, "<f4", n, 11+n*(8+D//2))
    return keys, v, scales


def lifecycle(index, key):
    stale = archive(index)
    mask = index[0] != key
    remaining = tuple(a[mask] for a in index)
    current = archive(remaining)
    witness = digest(current)
    for blob, pin in ((stale, witness), (stale, digest(stale)), (current[:-1], witness)):
        try:
            reopen(blob, pin, [key])
        except ValueError:
            continue
        raise AssertionError("stale archive accepted")
    reopened = reopen(current, witness, [key])
    rebuilt = build(True, [key])
    require(archive(rebuilt) == archive(reopened) == current and key not in reopened[0], "rebuild drift")
    return dict(forgotten=int(key), before=N, after=len(reopened[0]), remaining_identical=True,
                stale_denied=True, reopened_sha256=witness, rebuilt_sha256=digest(archive(rebuilt)))


def run(packed):
    process = psutil.Process()
    queries = source(N//B + 1, P["queries"])
    gc.collect()
    before = process.memory_info().rss
    start = time.perf_counter_ns()
    index = build(packed)
    build_ns = time.perf_counter_ns() - start
    gc.collect()
    after = process.memory_info().rss
    start = time.perf_counter_ns()
    top = search(index, queries)
    search_ns = time.perf_counter_ns() - start
    memory = process.memory_info()
    result = dict(kind="int4" if packed else "float32", bytes=sum(x.nbytes for x in index),
                  rss_before=before, rss_after=after, rss_delta=after-before,
                  peak_through_search=getattr(memory, "peak_wset", None),
                  build_ns=build_ns, search_ns=search_ns, hits=top[:, :K].tolist(),
                  queries_sha256=digest(queries.tobytes()))
    if packed:
        start = time.perf_counter_ns()
        result["rescored"] = rescore(top, queries).tolist()
        result["rescore_ns"] = time.perf_counter_ns()-start
        result["lifecycle"] = lifecycle(index, top[0, 0])
    return result


def trial():
    guard()
    def child(mode):
        return json.loads(subprocess.check_output([sys.executable, "-IB", __file__, mode], timeout=60))
    baseline, compressed = child("float32"), child("int4")
    require(baseline["queries_sha256"] == compressed["queries_sha256"], "query mismatch")
    exact = baseline.pop("hits")
    def recall(rows):
        require(len(rows) == len(exact) == P["queries"], "incomplete")
        matches = [len(set(a).intersection(b)) for a,b in zip(exact, rows)]
        return dict(mean=sum(matches)/(K*len(matches)), matches=matches)
    direct, secondary = recall(compressed.pop("hits")), recall(compressed.pop("rescored"))
    reduction = 1 - compressed["bytes"]/baseline["bytes"]
    return dict(protocol_sha256=PIN, python=sys.version, numpy=np.__version__, psutil=psutil.__version__,
                code_sha256=digest(Path(__file__).read_bytes().replace(b"\r\n", b"\n")),
                scope=P["scope"], vendor_benchmark=False, real_data=False,
                baseline=baseline, compressed=compressed, direct_recall_at_10=direct,
                source_rescore_at_10=secondary, buffer_reduction=reduction,
                passed=direct["mean"] >= P["minimum_mean_recall"]
                       and reduction >= P["minimum_resident_buffer_reduction"])


if __name__ == "__main__":
    require(sys.argv[1:] in ([], ["float32"], ["int4"]), "invalid mode")
    print(json.dumps(trial() if len(sys.argv) == 1 else run(sys.argv[1] == "int4"), indent=2))
