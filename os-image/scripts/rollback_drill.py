"""Offline W34 replay. Trusted argv: RUN V1 V2 UNSIGNED. Untrusted JSON on stdin."""
import json
import re
import sys

LIMIT = 16384
REPO = "ghcr.io/ianmyersrocks97/hexgenieos-image@"
ID = re.compile("[0-9a-f]{32}")
DIGEST = re.compile("sha256:[0-9a-f]{64}")
SCOPE = {"scope": "development-replay", "live_vm": "NOT_RUN",
         "signature_verification": "NOT_RUN", "release": "BLOCKED"}


class Mismatch(ValueError):
    """Only fixed local stage labels may reach stdout."""


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise Mismatch("duplicate-key")
    return result


def invalid_number(_):
    raise Mismatch("number")


def evaluate(args, raw):
    if len(args) != 4 or not ID.fullmatch(args[0]):
        raise Mismatch("expectations")
    run, v1, v2, unsigned = args
    if len(set(args[1:])) != 3 or not all(DIGEST.fullmatch(d) for d in args[1:]):
        raise Mismatch("expectations")
    if len(raw) > LIMIT:
        raise Mismatch("size")
    steps = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                       parse_float=invalid_number, parse_constant=invalid_number,
                       parse_int=lambda n: invalid_number(n) if n.startswith("-") else int(n))
    if type(steps) is not list or len(steps) != 7:
        raise Mismatch("sequence")
    events = iter(steps)
    boots = []

    def step(phase, *, fresh=False, **fields):
        event = next(events)
        if type(event) is not dict:
            raise Mismatch(phase)
        if fresh:
            boot = event.get("boot")
            if type(boot) is not str or not ID.fullmatch(boot) or boot in boots:
                raise Mismatch(phase)
            boots.append(boot)
        expected = dict(run=run, phase=phase, boot=boots[-1], transport="ok", **fields)
        # JSON representation distinguishes 0/1 from false/true, even deep in an event.
        if json.dumps(event, sort_keys=True) != json.dumps(expected, sort_keys=True):
            raise Mismatch(phase)

    def observe(phase, digest, release, *, fresh, failed=False):
        failures = ["hive-gateway.service not active", "gateway liveness"] if failed else []
        gateway = {"unit": "hive-gateway.service", "state": "active"}
        if failed:
            gateway.update(state="failed", failed_command="ExecStartPre=/bin/false", exit=1)
        step(phase, fresh=fresh,
             status={"exit": 0, "booted": digest, "staged": None},
             health_exit=int(failed),
             health={"booted_digest": digest, "release": release,
                     "healthy": not failed, "failures": failures},
             gateway=gateway)

    observe("baseline", v1, "v1", fresh=True)
    step("switch-unsigned", target=REPO + unsigned, remote_exit=1,
         policy={"action": "switch", "subject": REPO + unsigned,
                 "decision": "deny", "reason": "missing-signature"})
    observe("after-refusal", v1, "v1", fresh=False)
    step("switch-v2", target=REPO + v2, remote_exit=0, staged=v2)
    observe("drill", v2, "v2-drill", fresh=True, failed=True)
    step("rollback", target=REPO + v1, remote_exit=0, staged=v1)
    observe("restored", v1, "v1", fresh=True)
    return {"run": run, "sequence": [v1, v2, v1], "unsigned": unsigned, "boots": boots}


def main():
    try:
        raw = sys.stdin.buffer.read(LIMIT + 1) if len(sys.argv) == 5 else b""
        result = evaluate(sys.argv[1:], raw)
    except Mismatch as error:
        result = {"error": str(error)}
    except (ValueError, RecursionError, OSError, OverflowError):
        result = {"error": "input"}
    matched = "error" not in result
    output = json.dumps({**SCOPE, "matched": matched, **result}, sort_keys=True)
    sys.stdout.buffer.write(output.encode("ascii") + b"\n")
    return 0 if matched else 1


if __name__ == "__main__":
    sys.exit(main())
