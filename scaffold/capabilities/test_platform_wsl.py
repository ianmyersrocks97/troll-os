"""Fail-closed checks for the D22 host lease. Only the explicit live proof can call WSL."""
import json
import os
import subprocess

import pytest

from . import platform_wsl as wsl
from .core import Blocked
from .execution import execute
from .platform_tools import TOOLS

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
CHECK = next(t for t in TOOLS if t.number == 232)


def _never(*args, **kwargs):
    pytest.fail("A rejected request must not open a WSL session.")


def test_request_scope_is_immutable_and_attaches_no_job_paths(tmp_path,monkeypatch):
    monkeypatch.setattr(wsl, "captured", _never)
    sample = CHECK.example(tmp_path)
    assert sample == {"user":"hexgenie","distro":"hexgenie","check":"filesystem-boundary"}
    assert sample is not wsl.REQUEST
    for update in ({"distro":"another"}, {"user":"root"}, {"user":"0"}, {"command":"uname"},
                   {"script":"check"}, {"argv":[]}, {"wsl":"wsl.exe"}, {"environment":{}},
                   {"cwd":"."}, {"launch":True}, {"check":"install"}, {"input_file":"file.txt"},
                   {"network":True}, {"host":"other"}, {"drive":"C"}, {"approved":True}):
        with pytest.raises((Blocked, ValueError)):
            CHECK.run({**sample, **update}, tmp_path)
    with pytest.raises(InterruptedError):
        execute(CHECK, sample, tmp_path, check=lambda:True)
    assert not list(tmp_path.iterdir())


def test_unadmitted_binary_never_launches(tmp_path,monkeypatch):
    monkeypatch.setattr(wsl, "captured", _never)
    monkeypatch.setattr(wsl, "_PIN", "0" * 64)
    with pytest.raises(Blocked,match="Windows"):
        CHECK.run(CHECK.example(tmp_path),tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("fault", ["timeout","os","stop","code","oversize","corrupt","root","same-mount","symlink",
                                  "unknown-os","unapproved-device","extra-fields","different-user","duplicate-key"])
def test_refuse_missing_or_untrusted_host_evidence(tmp_path,monkeypatch,fault):
    """Synthetic failures never count as a successful operating-system trial."""
    monkeypatch.setattr(wsl, "blocked_reason", lambda:None)
    monkeypatch.setenv("HIVE_PRIVATE_TEMPORARY_MARKER","must-not-cross-the-boundary")
    calls = []
    def reject(command,cwd,env,timeout,**kwargs):
        calls.append(command)
        assert command[:8] == (str(wsl._HOST),"--distribution","hexgenie","--user","hexgenie","--cd","/","--exec")
        assert command[8:] == ("/usr/bin/env","-i","LC_ALL=C.UTF-8","/usr/bin/python3","-ISB","-c",wsl._GUEST)
        assert cwd == wsl._HOST.parent and str(tmp_path) not in repr(command) + repr(env)
        assert set(env) == {"SystemRoot","WINDIR","PATH"} and not any("must-not-cross" in v for v in env.values())
        assert timeout == 150 and kwargs == {"max_mib":256,"max_processes":8}
        if fault == "timeout":
            raise subprocess.TimeoutExpired("probe",timeout)
        if fault == "os":
            raise OSError("rejected")
        if fault == "stop":
            raise InterruptedError("Stopped.")
        body = {"os":"ubuntu","version":"24.04","uid":1000,"kernel":"WSL2","separate_devices":True,
                "mounts":{"/":{"type":"ext4","mount_id":4},"/mnt/d":{"type":"9p","mount_id":5}}}
        if fault == "root":
            body["uid"] = 0
        elif fault == "different-user":
            body["uid"] = 1100
        elif fault == "same-mount":
            body["mounts"]["/mnt/d"]["mount_id"] = 4
        elif fault == "symlink":
            body["separate_devices"] = False
        elif fault == "unknown-os":
            body["os"] = "other"
        elif fault == "unapproved-device":
            body["mounts"]["/mnt/d"]["type"] = "tmpfs"
        elif fault == "extra-fields":
            body["hidden"] = "must-not-be-exported"
        payload = (json.dumps(body,separators=(",",":"))+"\n").encode()
        if fault == "duplicate-key":
            payload = b'{"uid":0,' + payload[1:]
        if fault == "oversize":
            payload = b" "*513
        if fault == "corrupt":
            payload = b"not-json"
        return subprocess.CompletedProcess(command,1 if fault=="code" else 0,payload,b"private message")
    monkeypatch.setattr(wsl,"captured",reject)
    with pytest.raises(InterruptedError if fault=="stop" else Blocked) as exc:
        CHECK.run(CHECK.example(tmp_path),tmp_path)
    assert len(calls) == 1 and not list(tmp_path.iterdir()) and "private" not in str(exc.value)


@pytest.mark.skipif(os.name!="nt", reason="The D22 lease is Windows-only.")
def test_real_d22_boundary_is_opened_once_and_never_for_verification(tmp_path,monkeypatch):
    if blocked := wsl.blocked_reason():
        pytest.skip(blocked)
    sample = CHECK.example(tmp_path)
    result = CHECK.run(sample,tmp_path)
    monkeypatch.setattr(wsl,"captured",_never)
    assert CHECK.verify(sample,result,tmp_path)
    path = tmp_path/"result.json"
    report = json.loads(path.read_bytes())
    assert report["session"] == sample and report["launcher_sha256"] == wsl._PIN
    snapshot = report["observed"]
    assert snapshot["uid"] == 1000 and snapshot["separate_devices"] is True and snapshot["kernel"] == "WSL2"
    assert snapshot["mounts"]["/"]["type"] == "ext4" and snapshot["mounts"]["/mnt/d"]["type"] in ("9p","drvfs")
    snapshot["uid"] = 0
    path.write_text(json.dumps(report),"utf-8")
    result["sha256"][path.name] = wsl.digest(path)
    assert not CHECK.verify(sample,result,tmp_path)
