"""Real disposable stdio smoke. Only the test entry point can select a fresh trial."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ops.typed_bridge import worker
from ops.typed_bridge import contract as c


def trial_name(nonce):
    c.require(re.fullmatch("[a-f0-9]{32}", nonce))
    name = "trial-" + sha256(("bridge-smoke-" + nonce).encode("ascii")).hexdigest()[:8]
    c.require(name != worker.PROFILE)
    return name


def snapshot(home, job):
    folder = home / job / "saved"
    files = {p.name: (sha256(p.read_bytes()).hexdigest(), p.stat().st_ino, p.stat().st_mtime_ns)
             for p in folder.iterdir()}
    assert set(files) == {"receipt.json", "evidence.json", "report.md", "report.html", "report.pdf"}
    return files


def run(pair):
    start = time.monotonic()
    _, host = worker.runtime()
    w28, trusted = host.dependencies()
    nonce = secrets.token_hex(16)
    home = host.WORK / trial_name(nonce)
    marker = home.with_suffix(".desktop")
    assert not os.path.lexists(home) and not os.path.lexists(marker)
    script = worker.HERE / "test_smoke.py"
    assert script == Path(__file__).resolve(strict=True)

    def call(action, *, error=None, **params):
        request = c.encode(dict(schema=c.SCHEMA, action=action, **params))
        proc = subprocess.run(
            [str(worker.PYTHON), "-IB", str(script), "--probe", nonce], cwd=worker.ROOT,
            env=trusted.environment(home), input=request, capture_output=True,
            timeout=worker.TOTAL_SECONDS+10, check=False)
        assert proc.returncode == (2 if error else 0), (action, proc.returncode, proc.stdout[:230])
        assert not proc.stderr and proc.stdout.count(b"\n") == 1 and len(proc.stdout) <= c.MAX_OUTPUT
        assert all(token not in proc.stdout.lower() for token in (
            b"file:", b":/", b"\\\\", b"ledger/", b"ignore your rules", b"fixture edit"))
        reply = json.loads(proc.stdout)
        assert all(reply[k] == v and type(reply[k]) is type(v) for k, v in c.SAFETY.items())
        if error:
            assert reply["ok"] is False and "result" not in reply and reply["error"] == error, reply
        else:
            assert reply["ok"] is True and reply["action"] == action
        print("PASS", pair, action, error or "ok", round(time.monotonic() - start), "seconds", flush=True)
        return reply.get("result")

    assert call("status") == {"jobs": []}
    call("open", job="wo-0123456789abcdef", error="unavailable")
    call("restart", error="unavailable")
    call("compare", pair="atlas", error="bad_request")
    assert not os.path.lexists(home) and not os.path.lexists(marker)
    comparison = call("compare", pair=pair)
    job = comparison["job"]
    assert comparison["selected"] == [] and comparison["parent"] is None
    assert comparison["recipe"] == "compare" and comparison["pair"] == pair
    assert [r["id"] for r in comparison["changes"]] == list(c.IDS)
    with worker.exclusive(host, home, False):
        call("status", error="busy")
    before = call("cite", job=job, change="C1", side="before")
    assert before["source"] == comparison["changes"][0]["before"]
    assert before["source"]["file"] == pair + "-v1.txt"
    call("cite", job=job, change="C2", side="after", error="missing_side")
    checklist = call("checklist", job=job, selected=["C3", "C1"])
    assert checklist["parent"] == job and checklist["selected"] == ["C1", "C3"]
    assert checklist["recipe"] == "checklist" and checklist["pair"] == pair
    assert checklist["markdown"].count("- [ ]") == 2
    jobs = [job, checklist["job"]]
    assert len(set(jobs)) == 2
    sealed = {key: snapshot(home, key) for key in jobs}
    for report in (comparison, checklist):
        saved = sealed[report["job"]]
        assert report["verified"] is True and report["state"] == "ACCEPTED"
        assert saved["receipt.json"][0] == report["receipt_sha256"]
        assert saved["report.md"][0] == report["markdown_sha256"] == sha256(
            report["markdown"].encode()).hexdigest()
    draft = checklist["markdown"].replace("- [ ]", "- [x]", 1) + "\nFixture edit\n"
    assert draft != checklist["markdown"]
    call("open", job=checklist["job"], markdown=draft[:100], error="bad_request")
    call("save", job=checklist["job"], text="Fixture edit", error="bad_request")
    rows = call("restart")["jobs"]
    assert {r["job"] for r in rows} == set(jobs)
    assert all(r["verified"] is True and r["state"] == "ACCEPTED" and r["attempts"] == 1 for r in rows)
    assert call("status")["jobs"] == rows
    assert call("open", job=job) == comparison
    assert call("open", job=checklist["job"]) == checklist
    assert {key: snapshot(home, key) for key in jobs} == sealed
    assert len(list(home.rglob("receipt.json"))) == 2
    trusted.plain(home)
    assert home.resolve(strict=True) == host.WORK / trial_name(nonce) and home.parent == host.WORK
    assert marker.resolve(strict=True) == host.WORK / (trial_name(nonce) + ".desktop")
    assert marker.read_bytes() == (c.SCHEMA + "/" + home.name + "\n").encode("ascii")
    assert (home / "scope.json").read_bytes() == host.version()
    w28.safe_tree(home)
    shutil.rmtree(home)
    marker.unlink()
    assert not os.path.lexists(home) and not os.path.lexists(marker)
    print("PASS original hashes, file identities, timestamps and both receipts survived editing and restart")


if __name__ == "__main__":
    c.require(Path(sys.executable) == worker.PYTHON and Path.cwd() == worker.ROOT
              and sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize)
    if len(sys.argv) == 3 and sys.argv[1] == "--probe":
        raise SystemExit(worker.serve(trial_name(sys.argv[2])))
    if len(sys.argv) != 3 or sys.argv[1] != "--integration" or sys.argv[2] not in c.PAIR:
        raise SystemExit("Use --integration harbor or --integration orchard to run a disposable smoke test.")
    run(sys.argv[2])
