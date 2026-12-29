"""Private model service tests for approved HIVE inference requests.

The keeper is the only source of model choices. No paths, program flags,
endpoints or model IDs come from the request. Use the normal job lock and
startup path, then release the model even on STOP or a client disconnect.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import functools
import http.client
import json
import math
from pathlib import Path
import re
import select
import time

from .creator_tools import PAIRS
from .service import ANSWER_SECONDS, RAM_LEFT_MIB, _Http, gone, models

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

NANBEIGE = "13e6af49c47760a4f05cb438ca6d0828ff351f937e9f3fd78ae87a54b23c67d8"
GEMMA_26 = PAIRS["gemma-4-26b-a4b-it-qat"][0]
SMALL = {401, 413, 415, 419}
CLASSES = {402: (7, 8), 403: (12, 14), 404: (20, 35)}
TESTS = SMALL | CLASSES.keys() | {409, 412, 417, 420}
NEED = {**dict.fromkeys(SMALL, "Open Models and add the approved Nanbeige4.3-3B-Q4_K_M.gguf file."),
        420: "Open Models and add both Gemma 4 26B Q4_0 and Nanbeige4.3 3B Q4_K_M for an independent comparison.",
        402: "Open Models and add a 7–8 billion parameter GGUF chat model.",
        403: "Open Models and add a 12–14 billion parameter GGUF chat model.",
        404: "This needs a dense 20–35 billion parameter GGUF chat model and a dedicated graphics card.",
        409: "Open Models and add Nomic Embed Text v1.5 in GGUF format.",
        412: "Open Models and add a GGUF chat model to test the local service.",
        417: "This test needs a working graphics card visible to the local model service."}


class Unavailable(Exception):
    pass


@functools.lru_cache(maxsize=64)
def _header(file, signature):
    # Old records predate the parameter count. Only read the existing GGUF
    # header, never edit keeper state or guess the size class from disk usage.
    from .gguf import about
    with file.open("rb") as stream:
        info = about(stream)
    return {key: info[key] for key in ("parameters", "experts")}


def trial_models(folder):
    for row in models(folder):
        if (row.get("state") == "kept" and row.get("format") == "gguf" and row.get("kind") == "chat"
                and ("parameters" not in row or "experts" not in row)):
            try:
                file = Path(row["file"])
                st = file.stat()
                row = {**row, **_header(file, (st.st_dev, st.st_ino, st.st_ctime_ns, st.st_size))}
            except (KeyError, OSError, ValueError):
                pass  # unavailable for size tests, still available to existing chat jobs
        yield row


def matches(n, row):
    if row.get("state") != "kept" or row.get("format") != "gguf":
        return False
    if n == 409:
        title = re.sub("[^a-z0-9]", "", row.get("title", "").lower())
        return row.get("kind") == "embed" and title in ("nomicembedtextv15", "nomicaiembedtextv15", "nomicainomicembedtextv15")
    if row.get("kind") != "chat":
        return False
    if n == 420:
        return row["sha256"] == GEMMA_26
    if n in SMALL:
        return row["sha256"] == NANBEIGE
    if n in CLASSES:
        low, high = CLASSES[n]
        return (low * 10**9 <= row.get("parameters", 0) <= high * 10**9
                and (n != 404 or row.get("experts") == 0 and "moe" not in row.get("arch", "").lower()))
    return n == 412


def offered(service):
    # The catalog must not run a model or a GPU probe on every page load.
    rows = list(trial_models(service.folder))
    card = any(Path("/dev/dri").glob("renderD*")) or Path("/dev/nvidia0").exists()
    return sorted(n for n in TESTS if (n not in (404, 417) or card)
                  and (n == 417 or any(matches(n, r) for r in rows))
                  and (n != 420 or any(matches(401, r) for r in rows)))


def _request(service, check, path, body):
    line = _Http(str(service.run / "engine.sock"), ANSWER_SECONDS)
    try:
        check()
        line.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
        until = time.monotonic() + ANSWER_SECONDS
        while not select.select([line.sock], [], [], .2)[0]:
            check()
            if time.monotonic() > until:
                raise Unavailable("The local model took too long to answer.")
        reply = line.getresponse()
        if reply.status != 200:
            raise Unavailable("The local model refused the request. Try a shorter passage.")
        data = json.loads(reply.read(1 << 20))
        check()
        return data
    finally:
        line.close()


def _rss(service):
    proc = service.proc
    if proc is not None and proc.poll() is None:
        status = Path(f"/proc/{proc.pid}/status").read_text()
        match = re.search(r"^VmRSS:\s+(\d+) kB$", status, re.M)
        if match and int(match[1]):
            return int(match[1]) * 1024
    raise Unavailable("I couldn't measure how much memory the model used.")


def _embed(request, texts):
    rows = []
    for i, passage in enumerate(texts):
        value = ("search_query: " if i == 0 else "search_document: ") + passage
        vector = request("/v1/embeddings", {"input": value})["data"][0]["embedding"]
        if not (64 <= len(vector) <= 8192 and all(math.isfinite(v) for v in vector)
                and math.hypot(*vector) > 0 and (not rows or len(vector) == len(rows[0]))):
            raise Unavailable("The embedding model did not return usable vectors.")
        rows.append(vector)
    a = rows[0]
    scores = [sum(x*y for x, y in zip(a, b)) / (math.hypot(*a) * math.hypot(*b)) for b in rows[1:]]
    return {"model": "nomic-embed-text-v1.5", "dimensions": len(a), "vectors": rows,
            "ranking": sorted(range(len(scores)), key=scores.__getitem__, reverse=True)}


def _answer(request, prompt, budget=96):
    reply = request("/v1/chat/completions", {"messages": [{"role": "user", "content": prompt}],
                                           "max_tokens": budget, "temperature": 0})
    usage, timings = reply["usage"], reply.get("timings", {})
    content = reply["choices"][0]["message"]["content"]
    if not isinstance(content, str) or not content.strip():
        raise Unavailable("The local model returned no answer.")
    return {"content": content, "prompt_tokens": usage["prompt_tokens"], "completion_tokens": usage["completion_tokens"],
            "prompt_ms": timings.get("prompt_ms"), "decode_ms": timings.get("predicted_ms")}


def _gpu(service, check, jobs):
    events = []
    for name in jobs:
        check()
        start = time.perf_counter_ns()
        room, why, card = service._may_use_card()
        if not room:
            raise Unavailable(why or NEED[417])
        if service.job.acquire(blocking=False):
            service.job.release()
            raise Unavailable("The model service did not prevent a second job.")
        events.append({"name": name, "free_mib": card["free_mib"], "start": start, "finish": time.perf_counter_ns(),
                       "conflict_refused": True})
    return {"schedule": events, "policy": "exclusive model service", "reserve_mib": 2048}


def _exercise(service, caller, ends, check, n, texts):
    if n == 417:
        return _gpu(service, check, texts)
    slots = 2 if n in (415, 419) else 1
    eligible = [r for r in trial_models(service.folder) if matches(n, r)]
    if not eligible:
        raise Unavailable(NEED[n])
    row = min(eligible, key=lambda r: r["need_mib"])
    where, device = "processor", None
    auto_fit = False
    if n == 404:
        room, why, before = service._may_use_card()
        if room <= 0:
            raise Unavailable(why or NEED[n])
        auto_fit = room < row["need_mib"]
        if auto_fit and row["need_mib"] > service.ram() - RAM_LEFT_MIB:
            raise Unavailable("Close a large app to make room for sharing this model between the processor and graphics card.")
        where, device = "card", before["device"]
    elif row["need_mib"] > service.ram() - RAM_LEFT_MIB:
        raise Unavailable("There isn't enough free memory for this model. Close a large app and try again.")
    check()
    started = time.monotonic()
    if not service._start({**row, "_trial_slots": slots, "_trial_auto_fit": auto_fit}, where, device, ends, caller):
        raise Unavailable("The approved model could not start for this test.")
    startup = time.monotonic() - started
    check()
    service.tell()

    def request(path, body):
        return _request(service, check, path, body)

    if n == 409:
        return {**_embed(request, texts), "sha256": row["sha256"]}
    result = {"model": "nanbeige4.3-3b" if n in SMALL else row["id"], "sha256": row["sha256"],
              "startup_s": startup, "temporary": True, "transport": "unix"}
    if slots == 2:
        warm = _answer(request, "State only the number 5.", budget=8)
        initial = _rss(service)
        began = time.monotonic()
        with ThreadPoolExecutor(max_workers=2) as pool:
            answers = list(pool.map(lambda prompt: _answer(request, prompt), texts))
        result.update(answers=answers, memory_before={"rss_bytes": initial}, warmup_tokens=warm["completion_tokens"],
                      total_tokens=sum(a["completion_tokens"] for a in answers), elapsed_s=time.monotonic()-began)
    else:
        answer = result["answer"] = _answer(request, texts[0])
        if n == 413:
            if not all(isinstance(answer[k], (int, float)) and answer[k] > 0 for k in ("prompt_ms", "decode_ms")):
                raise Unavailable("The local model did not report both prompt and decoding times.")
            result.update(prefill_ms=answer["prompt_ms"], decode_ms=answer["decode_ms"])
        if n in CLASSES:
            result.update(parameters=row["parameters"], experts=row["experts"])
        if n == 404:
            after = service.card(service.program)
            if not after or after["device"] != device or after["free_mib"] < 2048 or before["free_mib"] - after["free_mib"] < 256:
                raise Unavailable("I couldn't measure a graphics memory increase with the 2 GiB reserve intact.")
            result.update(card_free_before_mib=before["free_mib"], card_free_after_mib=after["free_mib"])
    result["residency"] = {"servers": 1, "slots": slots, "rss_bytes": _rss(service), "context_total": 4096,
                           "gpu_layers": "auto" if auto_fit else "all" if device else 0}
    return result


def run(service, body, caller):
    n, texts = body.get("number"), body.get("texts")
    if type(n) is not int or n not in TESTS or not isinstance(texts, list):
        raise ValueError
    low, high = {409: (3, 9), 417: (2, 4), 415: (2, 2), 419: (2, 2)}.get(n, (1, 1))
    if not low <= len(texts) <= high or not all(isinstance(t, str) and t.strip() and len(t) <= 1400 for t in texts):
        raise ValueError
    ends = service.ends

    def check():
        service._check(ends)
        if gone(caller):
            raise ConnectionError

    if not service.job.acquire(blocking=False):
        raise Unavailable("The local model is busy. Try again when it finishes.")
    try:
        check()
        if service.proc is not None and service.proc.poll() is None:
            raise Unavailable("A model is already running. Say “unload the model” before starting this temporary test.")
        service._kill()
        try:
            if n == 420 and n not in offered(service):
                raise Unavailable(NEED[n])
            answer = _exercise(service, caller, ends, check, n, texts)
            if n == 420:
                # No transcript or instructions flow from one model to the other.
                # Release the larger model before the independent second answer.
                service._kill()
                check()
                second = _exercise(service, caller, ends, check, 401, texts)
                answer["specialist"] = second
                answer["same_text"] = answer["answer"]["content"].strip() == second["answer"]["content"].strip()
            check()
            return answer
        except (OSError, http.client.HTTPException, KeyError, IndexError, ValueError, TypeError, ArithmeticError):
            check()
            raise Unavailable("The local model didn't return a complete test result.") from None
        finally:
            service._kill()
            service.used = time.monotonic()
            service.tell()
    finally:
        service.job.release()
