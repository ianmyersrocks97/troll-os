"""Repeat the unmodified Windows CPU rehearsal, keeping the reason for each local page result.

Only the existing loopback GET is made. No retry, timeout change, peer lookup or body is logged.
"""
import argparse
import hashlib
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import soak_probe as probe


def run(root, windows, seconds):
    original = probe.host.local_html
    checks = []
    ps = probe.host.check_runtime()

    def measured(address):
        if address != "127.0.0.1":
            raise ValueError("Only the loopback page is in scope")
        start = time.monotonic()
        utc = probe.host.utc()
        result = original(address)
        elapsed = time.monotonic() - start
        if set(result) == {"error"} and str(result["error"]).isidentifier():
            fields = {"error": result["error"]}
        elif (set(result) == {"http", "html", "t3"} and type(result["http"]) is int
              and type(result["html"]) is bool and type(result["t3"]) is bool):
            fields = result.copy()
        else:
            raise ValueError("Unexpected check format")
        checks.append({"utc": utc, "elapsed_s": round(elapsed, 4), "result": fields,
                       "free_mib": ps.virtual_memory().available >> 20})
        return result

    probe.host.local_html = measured
    try:
        observed = probe.drive(root, windows, seconds)
    finally:
        probe.host.local_html = original
    observed["page_details"] = checks
    observed["observer_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    return observed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, choices=["smoke", "half-hour"])
    span = {"smoke": 12, "half-hour": 1800}[parser.parse_args().run]
    sys.argv[1:] = ["windows"]
    outcomes = []

    def exercise(root, windows):
        observation = run(root, windows, span)
        outcomes.append(observation["verified"])
        return observation

    probe.mix.main(exercise)
    if outcomes != [True]:
        raise SystemExit(1)
