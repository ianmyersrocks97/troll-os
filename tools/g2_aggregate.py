"""Validate an independently returned aggregate only. Never grants admission."""
from hashlib import sha256
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from g2_public import PINS, check_stop, require

PUBLIC = "5a0656f293cd5dd3337d3b845bf03dbd2334c3674a6151700f7856cc7b48bdc5"


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def count(number):
    return type(number) is int and 0 <= number <= 1000


def validate(raw, commitment):
    require(len(raw) <= 4096 and re.fullmatch("[0-9a-f]{64}", commitment)
            and commitment != PUBLIC)
    data = json.loads(raw.decode("ascii"), object_pairs_hook=unique)
    require(type(data) is dict and set(data) == {
        "schema", "case_count", "metrics", "hashes", "admission", "rehearsal", "result_sha256"})
    claimed = data.pop("result_sha256")
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    require(claimed == sha256(canonical).hexdigest())
    require(data["schema"] == "hexgenie.w25.private-score.v1"
            and data["admission"] is False and data["rehearsal"] is False)
    require(data["hashes"] == {**PINS, "corpus": commitment})
    n, m = data["case_count"], data["metrics"]
    require(count(n) and n >= 20)
    names = ("wins", "regressions", "tied", "unknown")
    require(type(m) is dict and set(m) == {*names, "baseline", "selected", "exact_delta"})
    w, r, t, u = (m[k] for k in names)
    require(all(count(m[k]) for k in names) and w + r + t + u == n)
    require(type(m["exact_delta"]) is int and m["exact_delta"] == w - r)
    a, b = m["baseline"], m["selected"]
    for arm in (a, b):
        require(type(arm) is dict and set(arm) == {"exact", "wrong", "unavailable", "calls"})
        require(all(map(count, arm.values())))
        require(arm["exact"] + arm["wrong"] + arm["unavailable"] == arm["calls"] == n)
    # Unknown pairs can still contribute to one arm's exact count. Require a
    # feasible common number of ties where both arms were exact.
    ua, ub = a["unavailable"], b["unavailable"]
    require(max(ua, ub) <= u <= ua + ub)
    left, right = a["exact"] - r, b["exact"] - w
    require(max(0, left - (u - ua), right - (u - ub)) <= min(t, left, right))
    return dict(integrity="PASS", admission=False, independent_custody="NOT_VERIFIED",
                case_count=n, result_sha256=claimed, metrics=m)


if __name__ == "__main__":
    try:
        check_stop()
        require(sys.flags.isolated and sys.dont_write_bytecode and len(sys.argv) == 2)
        summary = validate(sys.stdin.buffer.read(4097), sys.argv[1])
        check_stop()
        print(json.dumps(summary))
    except Exception:
        raise SystemExit("Aggregate refused")
