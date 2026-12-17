"""Sanitized failure diagnosis for one authorized disposable Orchard exchange.

Leave the sealed dispatcher and every acceptance predicate in place. Inspect only
the unwound dispatcher frames and never serialize any model text, input, URL,
exception message, credential, command line or worker paths.
"""
from hashlib import sha256
import json
from pathlib import Path
import sys

TRIAL = Path("D:/hive-work/genesis-cpu-v2-1217")
SCRIPT = TRIAL / "ops/g1_dispatch.py"
WORK = TRIAL.parent / "genesis-checks-1217"
LEASE = WORK / "idle-orchard-v2.json"
DIAGNOSTIC = WORK / "orchard-v2-comparison.json"
EXPECTED = "809e1c74e6ffb4d260d60cc50ec212543b67adb1"
LAUNCHER = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")


def comparison(scope):
    node = scope["node"]
    result = scope.get("result")
    reply = scope.get("reply")
    expected = result if type(result) is dict else {}
    actual = reply if type(reply) is dict else {}
    usage = actual.get("usage") if type(actual.get("usage")) is dict else {}
    def count(n):
        return n if type(n) is int and 0 <= n <= 65536 else None
    return dict(
        route={"nanbeige":"primary","incumbent":"alternate"}.get(scope.get("name"),"unknown"),
        error_absent=node.error is None, connection_ended=node.error == "connection ended",
        mode=scope.get("mode") if scope.get("mode") in ("disabled", "complete") else "unknown",
        catalogue_denials=count(getattr(node, "denied_catalogues", None)),
        catalogue_disconnects=count(getattr(node, "closed_catalogues", None)),
        pre_http_resets=count(getattr(node, "unstarted_resets", None)),
        transport_ok=getattr(node, "fault", None) is None,
        hits=count(node.hits), result_present=result is not None,
        finish_stop=actual.get("finish_reason") == "stop",
        text_equal=type(actual.get("text")) is str and
            sha256(actual["text"].encode()).hexdigest() == expected.get("answer_sha256"),
        usage_equal=usage == {"prompt_tokens":scope.get("count"),"completion_tokens":expected.get("output_tokens")},
        prompt=[count(scope.get("count")), count(usage.get("prompt_tokens"))],
        completion=[count(expected.get("output_tokens")), count(usage.get("completion_tokens"))])


def diagnosis(error):
    result = {"trial":"FAILED","receipt":False,"automatic_retry":False}
    tb = error.__traceback__
    while tb is not None:
        frame = tb.tb_frame
        if Path(frame.f_code.co_filename) == SCRIPT:
            locals_ = frame.f_locals
            if frame.f_code.co_name == "invoke" and "node" in locals_:
                result["check"] = comparison(locals_)
            elif frame.f_code.co_name == "controlled":
                routes = locals_.get("trace",{}).get("routes",[])
                result["completed_checks"] = [r["classification"] if r.get("classification") in
                    ("VERIFIED","WITHHELD") else "REFUSED" if r.get("status") == "REFUSED" else "unknown"
                    for r in routes[:3]]
        tb = tb.tb_next
    return result


def observe():
    if not (Path.cwd() == TRIAL.resolve(strict=True) == TRIAL and Path(sys.executable) == LAUNCHER
            and sys.flags.isolated and sys.dont_write_bytecode and __debug__
            and sys.argv[1:] == ["--verify-orchard-v2"] and LEASE.resolve(strict=True) == LEASE
            and not DIAGNOSTIC.exists()):
        raise SystemExit("Wrong diagnostic context")
    lease = json.loads(LEASE.read_bytes())
    if not (lease["review_base"] == EXPECTED and lease["restored"] is False
            and lease["observer_sha256"] == sha256(Path(__file__).read_bytes()).hexdigest()):
        raise SystemExit("Diagnostic lease mismatch")
    with DIAGNOSTIC.open("xb") as capture:
        sys.path.insert(0, str(TRIAL))
        from ops import g1_dispatch
        if Path(g1_dispatch.__file__) != SCRIPT or sha256((TRIAL/"ops/g1_trial_release.py").read_bytes()).hexdigest() != lease["anchor"]:
            raise SystemExit("Unexpected dispatcher identity")
        try:
            row = g1_dispatch.controlled("orchard","failover")
        except Exception as exc:
            record = diagnosis(exc)
            capture.write((json.dumps(record,sort_keys=True)+"\n").encode("ascii"))
            raise SystemExit("Controlled trial failed. See bounded comparison.") from None
        capture.write((json.dumps(dict(trial=row["status"],receipt=True,automatic_retry=False))+"\n").encode("ascii"))
        print("G1_RESULT "+json.dumps(row,sort_keys=True),flush=True)
        raise SystemExit(0 if row["status"] == "PASS" else 2)


if __name__ == "__main__":
    observe()
