"""Frozen public-development arithmetic suite for the networkless W14 guest.

This measures the direct worker. It cannot promote a model or grant a HIVE seat.
"""
import http.client
import json
import math
import time

CASES = ((1, 3), (4, 2), (3, 5), (2, 3), (0, 1), (1, 1), (4, 5), (2, 1), (3, 4), (0, 0))


def require(value):
    if not value:
        raise ValueError("trial protocol")


def percentile(values, fraction):
    return sorted(values)[math.ceil(len(values) * fraction) - 1]


def read_stream(response, start):
    """Bound the stream and use the first nonempty content, excluding role deltas."""
    first = usage = finish = None
    answer = ""
    for _ in range(100):
        line = response.readline(4097)
        require(line and len(line) <= 4096)
        if not line.strip():
            continue
        require(line.startswith(b"data: "))
        if line.strip() == b"data: [DONE]":
            break
        obj = json.loads(line[6:])
        if obj.get("usage"):
            require(usage is None)
            usage = obj["usage"]
        if obj["choices"]:
            choice, = obj["choices"]
            require(choice["index"] == 0 and finish is None)
            finish = choice.get("finish_reason")
            delta = choice["delta"].get("content") or ""
            require(type(delta) is str and len(answer + delta) <= 128)
            if delta and first is None:
                first = time.monotonic_ns()
            answer += delta
    else:
        raise ValueError("stream exceeded limit")
    require(first and usage and finish in ("stop", "length"))
    tokens = usage["completion_tokens"]
    inputs = usage["prompt_tokens"]
    require(type(tokens) is int and 0 < tokens <= 8 and type(inputs) is int and 0 < inputs <= 2048)
    return answer.strip(), (first - start) // 1000, (time.monotonic_ns() - start) // 1000, tokens, inputs


def run(port, key, state):
    latencies, durations = [], []
    mask = outputs = inputs = 0
    for i, (a, b) in enumerate(CASES):
        request = dict(model="a2-nanbeige", temperature=0, seed=1, max_tokens=8,
                       stream=True, stream_options=dict(include_usage=True),
                       chat_template_kwargs=dict(enable_thinking=False),
                       messages=[dict(role="system", content="Answer briefly."),
                                 dict(role="user", content=f"What is {a} + {b}? Reply with only the digit.")])
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            start = time.monotonic_ns()
            conn.request("POST", "/v1/chat/completions", json.dumps(request),
                         {"Content-Type": "application/json", "Authorization": "Bearer " + key})
            response = conn.getresponse()
            require(response.status == 200)
            answer, first, duration, count, prompt = read_stream(response, start)
        finally:
            conn.close()
        mask |= int(answer == str(a + b)) << i
        outputs += count
        inputs += prompt
        latencies.append(first)
        durations.append(duration)
        state["trial_count"] = i + 1
    state.update(trial_mask=mask, trial_pass=mask.bit_count(), trial_outputs=outputs,
                 trial_inputs=inputs, trial_us=sum(durations), first_p50_us=percentile(latencies, .5),
                 first_p95_us=percentile(latencies, .95), duration_p50_us=percentile(durations, .5),
                 duration_p95_us=percentile(durations, .95))
