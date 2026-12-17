"""Focused private development checks. No model or device launches."""
import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PIN = "D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe"


def run():
    rows = []
    for path in (
        "ops/guest_cpu/test_trials.py", "ops/pantheon_gateway/test_stage.py", "ops/pantheon_gateway/test_review.py",
        "ops/pantheon_gateway/test_profile.py", "ops/pantheon_index/test_compare.py",
        "ops/pantheon_intake/test_static_review.py", "os-image/tests/test_pantheon_stage.py",
        "scaffold/runner/test_pantheon_learning.py", "scaffold/runner/test_idle_replay.py",
        "scaffold/runner/test_pantheon_memory.py", "scaffold/runner/test_foundry_replay.py",
        "scaffold/runner/test_community_fixture.py", "scaffold/durable/test_pantheon_guide.py",
        "scaffold/durable/test_freefall.py", "scaffold/transport/test_virtual_relay.py",
        "scaffold/transport/test_w28_relay.py", "scaffold/workspace/test_poseidon.py",
        "scaffold/workspace/test_forge_desk.py", "scaffold/workspace/test_seat_sheet.py",
    ):
        if any((ROOT / p).exists() for p in ("STOP", "ledger/overseer/STOP", "profile/STOP", "profile/state/STOP")):
            raise RuntimeError("STOP")
        target = Path(path)
        py = sys.executable if "workspace/" in path else PIN
        args = [py, "-IB", "-m", "unittest", "discover", "-s", str(target.parent), "-p", target.name]
        if "workspace/" in path:
            args = [py, "-IB", path]
        proc = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=150,
                              env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        message = (proc.stdout+proc.stderr).decode(errors="replace")
        counts = re.findall(r"Ran (\d+) tests?", message)
        ok = proc.returncode == 0 and (bool(counts) or "PASS Tk" in message)
        print(path, "PASS" if ok else "FAIL", counts, flush=True)
        if not ok:
            print(message[-800:])
        rows.append(dict(command=args, exit=proc.returncode, ok=ok, log=message))
    out = ROOT / "artifacts/pantheon-checks.json"
    out.write_text(json.dumps(dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                                   tests=rows), indent=2), encoding="utf-8")
    return 0 if all(row["ok"] for row in rows) else 1


if __name__ == "__main__":
    sys.exit(run())
