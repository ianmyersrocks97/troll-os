"""Two fixed W28 fixtures. Only numeric dates and counters may leave the guest."""
import datetime
import json
import re
import time

PINS = ("ac7cdcadde87479889917191fc96b1db6646e20a55086f09a19346d8d605e963",
        "68fa8c7d791acac2908fae5d5e96a7945c7c3234730f3409a2bf43b9a95acb25")


def validate(row, data, delta):
    if data.get("model") not in ("local-second", "a2-nanbeige", "openai/a2-nanbeige") or data.get("_served_by") not in ("a2-nanbeige", "openai/a2-nanbeige"):
        raise ValueError("identity")
    choice, = data["choices"]
    text = choice["message"]["content"].strip()
    if (choice.get("finish_reason") != "stop" or choice["message"].get("tool_calls")
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text)
            or row["sources"][1]["text"] != "Booking deadline is " + text + "."):
        raise ValueError("unexpected answer")
    date = datetime.date.fromisoformat(text)
    n, m = data["usage"]["prompt_tokens"], data["usage"]["completion_tokens"]
    if type(n) is not int or type(m) is not int or not (0 < n <= 192 and 0 < m == delta <= 16):
        raise ValueError("usage")
    return dict(date=int(date.strftime("%Y%m%d")), inputs=n, outputs=m)


def run(root, request, generated, state, api, token):
    rows = json.loads((root / "notes.json").read_bytes())
    for i, (row, pin) in enumerate(zip(rows, PINS, strict=True)):
        decision = row["decision"]
        if (decision["kind"] != "MODEL_ROUTE" or decision["outcome"] != "local-second"
                or decision["inputs_sha256"] != pin):
            raise PermissionError
        initial = generated(token)
        start = time.monotonic()
        status, data = request(api, note=row)
        ms = int((time.monotonic() - start)*1000)
        if status != 200:
            raise ValueError("route")
        result = validate(row, data, generated(token)-initial)
        state.update({f"note{i}_{k}": v for k,v in dict(result, ms=ms).items()})
