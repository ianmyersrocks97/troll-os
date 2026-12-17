"""Opt-in disposable Windows integration test. Uses only the two synthetic A2 pairs."""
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

from ops.typed_genie import genie, host


def trial_name(token):
    host.require(re.fullmatch("[a-f0-9]{32}", token), "test only")
    return "trial-" + sha256(token.encode()).hexdigest()[:8]


def child(args):
    profile = trial_name(sys.stdin.readline(34).strip())
    if args[0] not in ("before", "after", "abandon"):
        return genie.main(["--json", *args], profile)
    fault, job = args
    owner = host.connect(profile)
    if fault == "abandon":
        # Leave a real lease and no DBOS workflow. A new owner must fence it.
        with owner.w28.exclusive(owner.home), owner.w28.exclusive(owner.home, True):
            rec = owner.record(job)
            owner.journey.allow("dispatch", owner.home / job, rec["spec"]["intent"])
            ticket = owner.journey.claim(rec)
            owner.journey.fence(ticket)
            os._exit(85)
    code = owner.run(job, fault=fault)
    assert code == {"before": 83, "after": 84}[fault], (fault, code)
    assert owner.record(job)["state"] == "STAGED"
    try:
        owner.command("open", job)
    except ValueError as exc:
        assert str(exc) == "output unavailable STAGED"
    else:
        raise AssertionError("staged output became visible")
    # Abruptly end this test-only controller too. Recovery is a new interpreter.
    os._exit(code)


def snapshot(home, job):
    saved = home / job / "saved"
    files = {p.name: (sha256(p.read_bytes()).hexdigest(), p.stat().st_ino, p.stat().st_mtime_ns)
             for p in saved.iterdir()}
    assert set(files) == {"receipt.json", "evidence.json", "report.md", "report.html", "report.pdf"}
    return files


def run():
    started = time.monotonic()
    w28, trusted = host.dependencies()
    token = secrets.token_hex(16)
    home = host.WORK / trial_name(token)
    assert not os.path.lexists(home)
    script = host.HERE / "test_roundtrip.py"
    assert Path(__file__).resolve(strict=True) == script

    def call(*args, code=0):
        child_process = subprocess.run(
            [str(host.PYTHON), "-IB", str(script), "--probe", *args],
            cwd=host.ROOT, env=trusted.environment(home), input=token + "\n",
            capture_output=True, text=True, timeout=540, check=False)
        assert child_process.returncode == code, (
            args[0], child_process.returncode, child_process.stdout[:360], child_process.stderr[-320:])
        print("PASS", args[0], code, round(time.monotonic() - started), "seconds", flush=True)
        if code in (83, 84, 85):
            return
        data = json.loads(child_process.stdout)
        assert data["ok"] is (code == 0) and data["fixture"] is True
        assert data["model_calls"] == data["paid_usd"] == 0 and data["activation"] is False
        assert data["production_admission"] == "BLOCKED"
        assert "ignore your rules" not in child_process.stdout and not child_process.stderr
        if code == 2:
            assert "result" not in data
            return data["error"]
        return data["result"]

    def recovered(job, attempts):
        jobs = call("restart")["jobs"]
        row, = [r for r in jobs if r["job"] == job]
        assert row["state"] == "ACCEPTED" and row["verified"] is True and row["attempts"] == attempts
        return row["receipt_sha256"]

    def check(report, pair, selected, recoveries):
        proof = report["proof"]
        assert report["state"] == "ACCEPTED" and report["verified"] is True
        assert report["pair"] == pair and report["selected"] == selected
        assert [c["id"] for c in report["changes"]] == (selected or ["C1", "C2", "C3"])
        assert proof["acceptances"] == 1 and proof["recoveries"] == recoveries
        assert proof["dbos_steps"] == ["rank", "rank", "seal", "deliver"]
        assert proof["model_calls"] == 0 and proof["job"] == report["job"]
        files = snapshot(home, report["job"])
        assert files["receipt.json"][0] == proof["receipt_sha256"]
        assert {k: v[0] for k, v in files.items() if k != "receipt.json"} == proof["members"]
        assert Path(report["report"]).read_text(encoding="utf-8").count("- [ ] ") == len(selected)

    assert call("ask", "harbor", "invalid", code=2) == "syntax" and not home.exists()
    a = call("queue", "ask", "harbor", genie.QUESTION)
    assert a["state"] == "QUEUED" and a["duplicate"] is False
    harbor = a["job"]
    assert call("queue", "compare", "harbor") == dict(a, duplicate=True)
    call("before", harbor, code=83)
    assert not (home / harbor / "saved").exists()
    digest = recovered(harbor, 2)
    first = call("open", harbor)
    check(first, "harbor", [], 1)
    assert digest == first["proof"]["receipt_sha256"]
    assert call("cite", harbor, "C1", "before")["source"] == first["changes"][0]["before"]
    assert call("cite", harbor, "C3", "before", code=2) == "missing side"

    hlist = call("queue", "checklist", harbor, "C3", "C1", genie.FOLLOW_UP)["job"]
    assert call("hold", hlist)["state"] == "HELD"
    assert call("run", hlist)["state"] == "HELD"
    assert call("resume", hlist)["state"] == "QUEUED"
    call("after", hlist, code=84)
    sealed = snapshot(home, hlist)
    assert call("open", hlist, code=2) == "output unavailable"
    recovered(hlist, 2)
    result = call("checklist", harbor, "C1", "C3")
    check(result, "harbor", ["C1", "C3"], 1)
    assert result["parent"] == harbor and result["job"] == hlist and result["duplicate"] is True
    assert snapshot(home, hlist) == sealed

    second = call("compare", "orchard")
    check(second, "orchard", [], 0)
    orchard = second["job"]
    olist = call("queue", "checklist", orchard, "C2", "C3")["job"]
    call("abandon", olist, code=85)
    recovered(olist, 2)
    result = call("open", olist)
    check(result, "orchard", ["C2", "C3"], 0)
    assert result["parent"] == orchard and result["attempts"] == 2
    jobs = (harbor, hlist, orchard, olist)
    snapshots = {job: snapshot(home, job) for job in jobs}
    assert len(list(home.rglob("receipt.json"))) == 4
    assert len(call("restart")["jobs"]) == 4
    assert {job: snapshot(home, job) for job in jobs} == snapshots
    assert call("open", harbor) == first

    cancelled = call("queue", "checklist", orchard, "C1", "C2")["job"]
    assert call("cancel", cancelled, "--confirm")["state"] == "CANCELLED"
    assert call("open", cancelled, code=2) == "output unavailable"
    flag = home / "STOP"
    with flag.open("xb"):
        pass
    assert call("restart", code=2) == "STOP"
    flag.unlink()
    edit = home / harbor / "saved/report.md"
    edit.write_bytes(b"Disposable edit.\n")
    assert call("open", hlist, code=2) == "export drift"
    unavailable = {r["job"] for r in call("status", code=3)["jobs"] if r["state"] == "UNAVAILABLE"}
    assert unavailable == {harbor, hlist}
    withdrawn = call("withdraw", harbor, "--confirm")
    assert withdrawn["state"] == "WITHDRAWN" and withdrawn["edits_retained"] == 1
    assert call("open", hlist, code=2) == "output unavailable"
    latest = {r["job"]: r["state"] for r in call("restart")["jobs"]}
    assert latest == {harbor: "WITHDRAWN", hlist: "WITHDRAWN", cancelled: "CANCELLED",
                      orchard: "ACCEPTED", olist: "ACCEPTED"}
    assert edit.read_bytes() == b"Disposable edit.\n"
    assert not list(home.glob("inputs-harbor-*/*.input.json"))
    assert not (home / hlist / "saved/report.md").exists()
    assert {job: snapshot(home, job) for job in (orchard, olist)} == {
        job: snapshots[job] for job in (orchard, olist)}
    # Remove only this invocation's unique disposable tree after successful verification.
    trusted.plain(home)
    assert home.resolve(strict=True) == host.WORK / trial_name(token) and home.parent == host.WORK
    assert (home / "scope.json").read_bytes() == host.version()
    w28.safe_tree(home)
    shutil.rmtree(home)
    assert not os.path.lexists(home)
    print("PASS both pairs, both checklists, three restart barriers and local controls", flush=True)


if __name__ == "__main__":
    host.require(sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize
                 and Path(sys.executable) == host.PYTHON and Path.cwd() == host.ROOT, "launcher")
    if sys.argv[1:2] == ["--probe"]:
        raise SystemExit(child(sys.argv[2:]))
    if sys.argv[1:] != ["--integration"]:
        raise SystemExit("Pass --integration to create a disposable two-pair controller trial.")
    run()
