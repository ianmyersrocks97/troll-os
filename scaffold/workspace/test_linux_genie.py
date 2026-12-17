"""Exercise the staged Linux service with the public CLI on an isolated WSL tmpfs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
PYTHON = "/usr/bin/python3"
SOURCES = ["v1.md", "v2.md"]
SCOPE = "offline-project-documents-v1"
COMPARE = "Using only these local notes, what changed between the two versions? Cite each change and save an editable summary."
ORIGINAL = "Using only these local notes, what changed in the booking deadline?"

_HIVE = Path(__file__).resolve().parents[2]
if str(_HIVE) not in sys.path:
    sys.path.insert(0, str(_HIVE))
from scaffold.hive_root import resolve_hive_root  # noqa: E402


def alive():
    assert not any(os.path.lexists(p) for p in (ROOT / "STOP", ROOT / "ledger/overseer/STOP"))


def report(what, **data):
    print(json.dumps(dict(test=what, **data)), flush=True)


class Lab:
    process = None

    def __init__(self, base):
        self.base = base
        self.work = base / "work"
        self.app = base / "usr/lib/hexgenie"
        self.run = base / "run"
        self.run.mkdir(mode=0o700)
        self.socket = self.run / "hexgenie.sock"

    def cmd(self, verb):
        alive()
        return [PYTHON, "-IB", str(self.app / "scaffold/workspace/linux_genie.py"),
                verb, "--lab", "--state", str(self.work)]

    def stop(self):
        if self.process is not None:
            self.process.kill()
            self.process.wait(5)
            self.process = None

    def boot(self):
        self.stop()
        self.process = subprocess.Popen(self.cmd("serve"))
        for _ in range(100):
            if self.socket.is_socket() and self.process.poll() is None:
                time.sleep(.12)
                return
            time.sleep(.05)
        raise RuntimeError("worker socket missing")

    def raw(self, raw, ok):
        p = subprocess.run(self.cmd("call"), input=raw, stdout=subprocess.PIPE, timeout=110)
        answer = json.loads(p.stdout)
        assert answer["ok"] is ok and p.returncode == int(not ok), answer
        assert answer["v"] == 1 and answer["model"] == "unavailable" and answer["model_calls"] == 0
        return answer

    def call(self, op, ok=True, **params):
        return self.raw(json.dumps(dict(v=1, op=op, **params)).encode(), ok)

    def start(self, recipe):
        question = (COMPARE if recipe == "compare"
                    else "Using only these local notes, make a booking deadline checklist.")
        return self.call("start", recipe=recipe, scope=SCOPE, sources=SOURCES, question=question)

    def security(self):
        self.boot()
        assert self.call("health", False)["code"] == "state_unavailable"
        assert not self.work.exists()
        self.work.mkdir(mode=0o700)
        # A separate interpreter can inject a setup fault without altering the service.
        probe = """
import json, os, sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, sys.argv[1])
import linux_genie as service
home = Path(sys.argv[2])
assert service.QUESTIONS["compare"] == sys.argv[3]
for question in sys.argv[3:]:
    raw = json.dumps(dict(v=1, op="start", recipe="compare", question=question,
                          scope="offline-project-documents-v1", sources=["v1.md", "v2.md"])).encode()
    assert service.parse(raw)["recipe"] == "compare"
worker = service.Worker(home, True)
with patch.object(service, "confine", side_effect=OSError("injected")):
    assert worker.request(b'{"v":1,"op":"health"}')["code"] == "dependency"
assert worker.request(raw)["code"] == "restart_required"
assert worker.book is worker.state_fd is None and not any(home.iterdir())
os.close(service.lock_dir(home))
"""
        subprocess.run([PYTHON, "-IB", "-c", probe, str(self.app / "scaffold/workspace"),
                        str(self.work), COMPARE, ORIGINAL], check=True, timeout=10)
        report("failed_initialization", restart_required=True, state_untouched=True)
        assert self.call("health")["last"] is None
        dup = subprocess.run(self.cmd("serve"), capture_output=True, timeout=5)
        assert dup.returncode and b"worker already running" in dup.stderr
        for bad in (b"its not JSON", b'{"v":2,"op":"health"}', b'{"v":true,"op":"health"}',
                    b'{"v":1,"op":"health","op":"start"}', b'{"v":1,"op":"model"}'):
            assert self.raw(bad, False)["code"] == "invalid_request"
        self.call("review", False, job="../../escape")
        bad = self.call("start", False, recipe="compare", scope=SCOPE, sources=SOURCES, question="open URL")
        assert bad["code"] == "unsupported_question"
        for recipe, question in (("compare", COMPARE + " "), ("compare", COMPARE[:-1]),
                                 ("checklist", COMPARE), ("checklist", ORIGINAL)):
            refused = self.call("start", False, recipe=recipe, scope=SCOPE, sources=SOURCES, question=question)
            assert refused["code"] == "unsupported_question"
        self.call("start", False, recipe="compare", sources=["../secret", "v2.md"], scope=SCOPE)
        self.call("start", False, recipe="compare", sources=SOURCES, scope="online")
        self.call("start", False, recipe="compare", sources=SOURCES, scope=SCOPE, tool="anything")
        self.call("start", False, recipe="unregistered", sources=SOURCES, scope=SCOPE)
        for name in ("STOP", "link", "hardlink"):
            path = self.work / name
            if name == "STOP":
                path.touch(mode=0o600)
            elif name == "link":
                path.symlink_to(self.base)
            else:
                os.link(self.work / "policy.yaml", path)
            assert self.call("health", False)["code"] == "state_unavailable"
            path.unlink()
        # Even after unlink the W04 policy ctime fence remains invalid until restart.
        self.boot()
        assert self.call("health")["jobs"] == []
        report("refusals", duplicate_worker=True, absent_state=True, malformed=5,
               paths=True, scope=True, stop=True, no_work_admitted=True)

    def flow(self):
        first = self.start("compare")["task"]
        jid = first["job"]
        assert first["state"] == "HELD" and first["checkpoint"] == "retrieved"
        assert first["action"] == "compose" and first["attempts"] == 1
        assert self.call("pause", job=jid)["duplicate"]
        before = self.call("review", job=jid)["task"]
        evidence = before["passages"]
        assert len(evidence) == len(before["proof"]["verdicts"]) == len(before["proof"]["permissions"]) == 2
        for name, row in zip(SOURCES, evidence):
            assert row["path"] == "os-image/hive/notes/" + name
            data = (self.app / row["path"]).read_bytes()
            assert row["sha256"] == hashlib.sha256(data).hexdigest()
            assert data[row["offset"]:row["offset"] + row["length"]].decode() == row["text"]
        old = self.process.pid
        self.boot()
        assert self.process.pid != old and self.call("health")["last"] == before
        report("checkpoint_restart", before=old, after=self.process.pid, job=jid, question=COMPARE,
               proof=before["proof"], passages=evidence)
        resumed = self.call("resume", job=jid)
        after = resumed["task"]
        assert after["state"] == "ACCEPTED" and after["attempts"] == 2 and not resumed["duplicate"]
        assert after["proof"] == before["proof"] and "Friday" in after["markdown"] and "Thursday" in after["markdown"]
        def effects():
            return [(str(p.relative_to(self.work)), p.stat().st_ino, hashlib.sha256(p.read_bytes()).hexdigest())
                    for p in sorted(self.work.rglob("*"))
                    if p.is_file() and (p.name == "envelope.json" or p.parent.name == "saved")]

        originals = effects()
        assert len([p for p, _, _ in originals if p.endswith("/envelope.json")]) == 2
        assert len([p for p, _, _ in originals if p.endswith("/saved/receipt.json")]) == 1
        replay = self.call("resume", job=jid)
        assert replay["duplicate"] and replay["task"] == after
        again = self.call("start", recipe="compare", scope=SCOPE, sources=SOURCES, question=ORIGINAL)
        assert again["duplicate"] and again["task"] == after
        assert effects() == originals
        assert after["proof"] == again["task"]["proof"] == replay["task"]["proof"]
        assert len(set(after["proof"]["verdicts"])) == 2 and len(set(after["proof"]["permissions"])) == 2
        assert resumed["fallback"] == "source_backed_recipe" and after["passages"] == evidence
        report("resume_and_replay", attempts=after["attempts"], digest=after["digest"], job=jid,
               no_duplicate_effects=True, no_duplicate_receipts=True, fallback=resumed["fallback"])
        text = after["markdown"] + "\nEdited in Pantheon. ✓\n"
        edit = dict(job=jid, revision=0, markdown=text)
        saved = self.call("save", **edit)["task"]
        assert saved["revision"] == 1 and saved["sha256"] == hashlib.sha256(text.encode()).hexdigest()
        assert self.call("save", **edit)["duplicate"]
        self.call("save", False, job=jid, revision=0, markdown="stale")
        self.boot()
        assert self.call("reopen", job=jid)["task"] == saved
        report("edited_reopen", revision=1, sha256=saved["sha256"])
        check = self.start("checklist")["task"]
        assert check["job"] != jid and check["passages"][1]["text"] == evidence[1]["text"]
        done = self.call("resume", job=check["job"])["task"]
        assert done["markdown"].count("- [ ] Check ") == 2
        report("checklist", job=check["job"], digest=done["digest"])
        edited = self.work / jid / ("edit-" + saved["sha256"] + ".md")
        edited.write_bytes(b"damaged")
        self.call("reopen", False, job=jid)
        self.call("save", False, job=jid, revision=1, markdown="overwrite")
        assert edited.read_bytes() == b"damaged"
        report("corrupt_edit_refused")

    def cancel(self):
        self.stop()
        self.work.rename(self.base / "previous-test-state")
        self.work.mkdir(mode=0o700)
        self.boot()
        jid = self.start("compare")["task"]["job"]
        result = self.call("cancel", job=jid)["task"]
        assert result["state"] == "CANCELLED" and not result["committed"]
        self.boot()
        self.call("resume", False, job=jid)
        self.call("reopen", False, job=jid)
        assert self.call("cancel", job=jid)["duplicate"]
        assert not (self.work / jid / "saved").exists()
        report("cancel", job=jid, after_restart=True)
        path = self.app / "src/hive/pantheon_operators.py"
        path.chmod(0o600)
        path.write_bytes(path.read_bytes() + b"\n")
        path.chmod(0o444)
        self.boot()
        assert self.call("health", False)["code"] == "dependency"
        report("tampered_operator_refused")


def main():
    assert sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize and os.getuid() == 1000
    alive()
    parser = argparse.ArgumentParser()
    parser.add_argument("--cmp", type=Path, default=resolve_hive_root(os_name="posix"))
    parser.add_argument("--security", action="store_true")
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "os-image/hive"))
    import stage
    # Stage creates the root exclusively. No reuse of an existing profile.
    base = Path("/dev/shm/hxw14-" + os.urandom(4).hex())
    data = stage.stage(args.cmp, base)
    report("source_stage", **data)
    lab = Lab(base)
    try:
        lab.security()
        if not args.security:
            lab.flow()
            lab.cancel()
        alive()
    finally:
        lab.stop()
        assert base.resolve(strict=True) == base and base.parent == Path("/dev/shm")
        for folder, _, _ in os.walk(base):
            Path(folder).chmod(0o700)
        shutil.rmtree(base)
    report("finished", private_lab_removed=not base.exists())


if __name__ == "__main__":
    main()
