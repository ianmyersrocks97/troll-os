"""Disposable pre-publication denials. No worker dispatch is expected here."""
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ops.typed_genie import genie, host
from ops.typed_genie.test_roundtrip import trial_name


def denied(expected, fn, *args):
    try:
        fn(*args)
    except ValueError as exc:
        assert str(exc) == expected, str(exc)
    else:
        raise AssertionError("unsafe transition")


def exercise(profile):
    owner = host.connect(profile, create=True)
    home = owner.home
    job = owner.command("ask", "harbor", genie.QUESTION)["job"]
    path = home / "inputs-harbor-compare/step-1.input.json"
    saved = path.read_bytes()
    path.write_bytes(saved + b" ")
    # The bound Pantheon task checks the original payload before Notes does.
    denied("Pantheon stopped or blocked", owner.run, job)
    assert owner.record(job)["attempt"] == 0
    path.write_bytes(saved)

    # Simulate ownership changing while an old result is still in flight.
    def claim():
        with owner.w28.exclusive(home), owner.w28.exclusive(home, True):
            rec = owner.record(job)
            owner.journey.allow("dispatch", home / job, rec["spec"]["intent"])
            return owner.journey.claim(rec)

    first = claim()
    second = claim()
    assert second["generation"] == first["generation"] + 1
    denied("stale lease or control", owner.journey.fence, first)
    denied("stale lease or control", owner.journey.permit, first, "publish", home / job / "saved")
    assert owner.journey.fence(second) == second
    assert owner.command("cancel", job)["state"] == "CANCELLED"
    denied("stale lease or control", owner.journey.fence, second)
    assert not (home / job / "saved").exists() and not list(home.rglob("receipt.json"))
    assert not list(home.rglob("*.input.json")) and not list(home.rglob("run-*.out"))
    # Leave a queued job. The parent will substitute a stale adapter fingerprint
    # in this disposable profile and require a fresh restart to refuse it.
    assert owner.command("ask", "orchard", genie.QUESTION)["duplicate"] is False


def run():
    w28, trusted = host.dependencies()
    token = secrets.token_hex(16)
    home = host.WORK / trial_name(token)
    assert not os.path.lexists(home)

    def invoke(script, args):
        return subprocess.run([str(host.PYTHON), "-IB", str(host.HERE / script), *args],
                              cwd=host.ROOT, env=trusted.environment(home), input=token + "\n",
                              capture_output=True, text=True, timeout=150, check=False)

    child = invoke("test_fencing.py", ["--child"])
    assert child.returncode == 0 and not child.stderr, child.stderr[-300:]
    trusted.plain(home)
    w28.safe_tree(home)
    scope = home / "scope.json"
    assert scope.read_bytes() == host.version()
    marker = json.loads(scope.read_bytes())
    marker["adapter"]["worker.py"] = "0" * 64
    scope.write_text(json.dumps(marker, sort_keys=True, separators=(",", ":")), encoding="ascii")
    restart = invoke("test_roundtrip.py", ["--probe", "restart"])
    assert restart.returncode == 2 and not restart.stderr
    reply = json.loads(restart.stdout)
    assert reply["ok"] is False and reply["error"] == "scope changed" and "result" not in reply
    assert not list(home.rglob("run-*.out")) and not list(home.rglob("receipt.json"))
    trusted.plain(home)
    assert home.resolve(strict=True) == host.WORK / trial_name(token) and home.parent == host.WORK
    w28.safe_tree(home)
    shutil.rmtree(home)
    assert not os.path.lexists(home)
    print("PASS changed input, stale lease, stale publication, cancellation and adapter drift")


if __name__ == "__main__":
    host.require(sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize
                 and Path(sys.executable) == host.PYTHON and Path.cwd() == host.ROOT, "launcher")
    if sys.argv[1:] == ["--child"]:
        exercise(trial_name(sys.stdin.readline(34).strip()))
    elif sys.argv[1:] == ["--integration"]:
        run()
    else:
        raise SystemExit("Pass --integration for disposable ownership checks.")
