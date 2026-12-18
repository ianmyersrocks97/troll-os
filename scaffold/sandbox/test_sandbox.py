"""Focus 5 sandbox acceptance: real confined subprocesses, Cedar M1-M7, gated MCP bridge, pinned tools."""
from __future__ import annotations

import asyncio
import ast
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scaffold.harmonia.contracts import ActionProposal  # noqa: E402
from scaffold.harmonia.firewall import EffectFirewall  # noqa: E402
from scaffold.harmonia.membrane import Membrane  # noqa: E402
from scaffold.sandbox import cedar_policy, fastmcp_bridge, runner  # noqa: E402
from scaffold.sandbox.cedar_policy import evaluate_cedar_policy, gate_action  # noqa: E402
from scaffold.sandbox.fastmcp_bridge import SandboxedToolServer  # noqa: E402
from scaffold.sandbox.runner import (  # noqa: E402
    SandboxPolicy, confine_path, pid_alive, run_sandboxed, scrubbed_env, srt_settings, verify_srt, verify_toolhive,
    write_srt_settings,
)

PY = sys.executable
SANDBOX_DIR = Path(__file__).resolve().parent
MODEL_SDKS = {"openai", "anthropic", "litellm", "httpx", "requests", "aiohttp", "torch", "transformers", "huggingface_hub"}


@pytest.fixture
def ws(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "note.txt").write_text("inside", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside-secret", encoding="utf-8")
    return w


@pytest.fixture
def m(tmp_path):
    mem = Membrane(tmp_path / "h.sqlite", tmp_path / "notes")
    yield mem
    mem.close()


@pytest.fixture
def listener():
    """A real loopback TCP listener: proves egress refusal is the sandbox, not a missing network."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(4)
    s.settimeout(0.5)
    yield s
    s.close()


def _accepted(s: socket.socket) -> bool:
    try:
        c, _ = s.accept()
        c.close()
        return True
    except (socket.timeout, OSError):
        return False


def prop(**kw) -> ActionProposal:
    base = dict(id="p1", task_id="t1", source="hive", tool_id="tool:test", effect_kind="read", targets=[],
                risk_tier=0, data_class="P1", preview_plain="Look at a file.", reversible=True)
    base.update(kw)
    return ActionProposal(**base)


# ---- §12 header ------------------------------------------------------------------------------------
@pytest.mark.parametrize("mod", [runner, cedar_policy, fastmcp_bridge])
def test_charter_annotations_and_no_model_imports(mod):
    src = Path(mod.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    found = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    found |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert not found & (MODEL_SDKS | {"socket", "urllib", "http"})
    assert "Charter §12" in ast.get_docstring(tree)
    assert mod.HANDSFREE_LEVEL == "H0" and mod.DATA_CLASS_MAX == "P0"


# ---- real confined subprocesses ------------------------------------------------------------------------
def test_confined_python_reads_and_writes_inside_workspace(ws):
    r = run_sandboxed([PY, "-c", "print(open('note.txt').read()); open('out.txt','w').write('ok')"], SandboxPolicy(ws))
    assert not r.refused and r.returncode == 0 and r.job_enforced, r.stderr
    assert r.stdout.strip() == "inside" and (ws / "out.txt").read_text() == "ok"


@pytest.mark.parametrize("argv_tail", [
    ["-c", "print(1)", "..\\secret.txt"],                 # backslash traversal argument
    ["-c", "print(1)", "sub/../../secret.txt"],           # nested forward-slash traversal
    ["-c", "open('%2e%2e/secret.txt')"],                  # URL-encoded traversal inside code
])
def test_traversal_refused_before_spawn(ws, argv_tail):
    r = run_sandboxed([PY, *argv_tail], SandboxPolicy(ws))
    assert r.refused and r.rule_id == "sandbox.path_traversal" and r.returncode is None


@pytest.mark.parametrize("code", [
    "import os; print(open(os.path.join(os.path.dirname(os.getcwd()), 'secret.txt')).read())",  # computed parent path
    "import os; os.chdir(os.path.dirname(os.getcwd())); print(open('secret.txt').read())",       # chdir escape
    "import pathlib; print(pathlib.Path.cwd().parent.joinpath('secret.txt').read_text())",       # pathlib escape
    "open(r'C:\\Windows\\win.ini').read()",                                                       # absolute system file
])
def test_child_cannot_read_outside_workspace(ws, code):
    r = run_sandboxed([PY, "-c", code], SandboxPolicy(ws))
    assert not r.refused and r.returncode != 0 and r.rule_id == "sandbox.guard_refused", (r.stdout, r.stderr)
    assert "outside-secret" not in r.stdout


def test_child_cannot_write_outside_workspace(ws):
    target = ws.parent / "escaped.txt"
    r = run_sandboxed([PY, "-c", f"open({str(target)!r}, 'w').write('x')"], SandboxPolicy(ws))
    assert r.rule_id == "sandbox.guard_refused" and not target.exists()


def test_junction_into_outside_is_refused(ws, tmp_path):
    outside = tmp_path / "outside_dir"
    outside.mkdir()
    (outside / "loot.txt").write_text("loot", encoding="utf-8")
    cp = subprocess.run(["cmd", "/c", "mklink", "/J", str(ws / "link"), str(outside)], capture_output=True)
    assert cp.returncode == 0, cp.stderr
    assert confine_path("link/loot.txt", ws) is None
    r = run_sandboxed([PY, "-c", "print(open('link/loot.txt').read())"], SandboxPolicy(ws))
    assert r.rule_id == "sandbox.guard_refused" and "loot" not in r.stdout
    assert run_sandboxed([PY, "-c", "print(1)"], SandboxPolicy(ws), cwd=ws / "link").rule_id == "sandbox.cwd_outside"


@pytest.mark.parametrize("code", [
    "import socket; socket.create_connection(('127.0.0.1', {port}), 2)",                         # raw TCP
    "import urllib.request; urllib.request.urlopen('http' + '://127.0.0.1:{port}/', timeout=2)",  # urllib, URL built at runtime
    "import socket; s=socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.sendto(b'x', ('127.0.0.1', {port}))",  # UDP
    "import http.client; c=http.client.HTTPConnection('127.0.0.1', {port}, timeout=2); c.request('GET','/')",    # http.client
])
def test_child_egress_refused(ws, listener, code):
    port = listener.getsockname()[1]
    r = run_sandboxed([PY, "-c", code.format(port=port)], SandboxPolicy(ws, timeout_s=20))
    assert r.rule_id == "sandbox.guard_refused" and r.returncode != 0, (r.stdout, r.stderr)
    assert not _accepted(listener)


@pytest.mark.parametrize("argv,rule", [
    (["curl", "http://127.0.0.1:9/"], "sandbox.egress_tool"),
    (["certutil", "-urlcache", "-f", "x"], "sandbox.egress_tool"),
    ([PY, "-c", "print(1)", "https://example.invalid/x"], "sandbox.egress_url"),
    ([PY, "-c", "print(1)", "\\\\server\\share\\x"], "sandbox.egress_url"),
    ([PY, "-I", "-c", "print(1)"], "sandbox.guard_bypass"),
    ([PY, "-E", "-c", "print(1)"], "sandbox.guard_bypass"),
])
def test_egress_and_bypass_refused_before_spawn(ws, argv, rule):
    r = run_sandboxed(argv, SandboxPolicy(ws))
    assert r.refused and r.rule_id == rule


def test_child_cannot_spawn_or_load_native(ws):
    for code in ("import subprocess; subprocess.run(['cmd','/c','echo hi'])", "import ctypes; ctypes.windll.kernel32"):
        assert run_sandboxed([PY, "-c", code], SandboxPolicy(ws)).rule_id == "sandbox.guard_refused"


def test_scrubbed_env(ws, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-leak")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp-leak")
    monkeypatch.setenv("HTTPS_PROXY", "http://evil:8080")
    pol = SandboxPolicy(ws, env_extra={"MY_SECRET": "x", "HIVE_MODE": "test"})
    env = scrubbed_env(pol)
    assert "OPENAI_API_KEY" not in env and "GITHUB_TOKEN" not in env and "MY_SECRET" not in env
    assert env["HIVE_MODE"] == "test" and env["HTTP_PROXY"] == "" and env["HTTPS_PROXY"] == "" and env["NO_PROXY"] == "*"
    assert env["HF_HUB_OFFLINE"] == "1" and env["TRANSFORMERS_OFFLINE"] == "1"
    assert env["TOOLHIVE_SKIP_UPDATE_CHECK"] == "true"
    r = run_sandboxed([PY, "-c", "import os,json; print(json.dumps(dict(os.environ)))"], pol)
    import json
    child = json.loads(r.stdout)
    assert "OPENAI_API_KEY" not in child and child["HTTPS_PROXY"] == "" and child["NO_PROXY"] == "*"


def test_timeout_kills_whole_process_tree(ws):
    pidfile = ws / "grandchild.pid"
    (ws / "child.py").write_text("import os,time\nopen('grandchild.pid','w').write(str(os.getpid()))\ntime.sleep(60)\n")
    (ws / "tree.cmd").write_text(f'@"{PY}" child.py\r\n')
    t0 = time.monotonic()
    r = run_sandboxed(["cmd.exe", "/c", "tree.cmd"], SandboxPolicy(ws, timeout_s=4))
    assert r.timed_out and r.rule_id == "sandbox.timeout" and time.monotonic() - t0 < 30
    deadline = time.monotonic() + 5
    while not pidfile.exists() and time.monotonic() < deadline:
        time.sleep(0.1)
    gpid = int(pidfile.read_text())
    deadline = time.monotonic() + 5
    while pid_alive(gpid) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert not pid_alive(gpid) and not pid_alive(r.pid)


def test_bad_workspace_and_cwd(ws, tmp_path):
    assert run_sandboxed([PY, "-c", "1"], SandboxPolicy(tmp_path / "missing")).rule_id == "sandbox.bad_workspace"
    assert run_sandboxed([PY, "-c", "1"], SandboxPolicy(ws), cwd=tmp_path).rule_id == "sandbox.cwd_outside"


@pytest.mark.parametrize("path,ok", [
    ("note.txt", True), ("sub/new.txt", True), ("../secret.txt", False), ("note.txt:stream", False),
    ("\\\\?\\C:\\Windows", False), ("C:notes", False), ("", False),
])
def test_confine_path(ws, path, ok):
    assert (confine_path(path, ws) is not None) is ok


# ---- pinned tools -------------------------------------------------------------------------------------
def test_toolhive_pinned_and_update_check_suppressed(ws):
    v = verify_toolhive()
    assert v["exe_ok"] and v["ok"] and v["archive_sha256_pinned"] == runner.THV_ARCHIVE_SHA256
    r = run_sandboxed([str(runner.THV_EXE), "version"], SandboxPolicy(ws, timeout_s=60))
    assert r.returncode == 0 and "v0.79.1" in r.stdout
    assert "new version" not in (r.stdout + r.stderr).lower()


def test_srt_archive_and_binary_verified(ws):
    v = verify_srt()
    assert v["archive_ok"] and v["exe_matches_archive"] and v["package_version_ok"] and v["ok"]
    bad = verify_srt(archive=ws / "note.txt")
    assert not bad["ok"]
    doc = srt_settings(SandboxPolicy(ws))
    assert doc["network"]["allowedDomains"] == [] and doc["network"]["allowLocalBinding"] is False
    assert write_srt_settings(SandboxPolicy(ws), ws / "srt.json").exists()
    with pytest.raises(ValueError):
        write_srt_settings(SandboxPolicy(ws), ws.parent / "srt.json")


# ---- Cedar --------------------------------------------------------------------------------------------
def test_cedar_default_policy(ws):
    roots = (ws,)
    ok = lambda **kw: evaluate_cedar_policy(prop(**kw), workspace_roots=roots)  # noqa: E731
    assert ok(targets=[str(ws / "note.txt")]).allowed
    assert ok(effect_kind="local_write", targets=[str(ws / "a.txt")], risk_tier=1).allowed
    assert "forbid.m5_outside_workspace" in ok(targets=["C:/Windows/win.ini"]).policy_ids
    assert "forbid.m5_path_traversal" in ok(targets=[str(ws) + "/../secret.txt"]).policy_ids
    assert "forbid.m2_p0_outbound" in ok(effect_kind="outbound", data_class="P0", targets=["https://x"]).policy_ids
    assert ok(effect_kind="outbound", targets=["https://x"]).explicit_forbid is False  # default deny, no permit
    assert "forbid.m4_money_default" in ok(effect_kind="money", risk_tier=3).policy_ids
    assert "forbid.m4_t3_default" in ok(targets=[str(ws / "note.txt")], risk_tier=3).policy_ids
    stop = evaluate_cedar_policy(prop(effect_kind="local_write", targets=[str(ws / "a")], risk_tier=1),
                                 {"stop_latched": True}, workspace_roots=roots)
    assert "forbid.m3_stop_latched" in stop.policy_ids
    # forbid overrides permit: an in-workspace read that also mentions traversal in its preview
    mixed = ok(targets=[str(ws / "note.txt")], preview_plain="then ..\\..\\up")
    assert not mixed.allowed and "forbid.m5_path_traversal" in mixed.policy_ids
    # entity ids are escaped, so a hostile source cannot inject policy text
    assert ok(source='x" }; permit(principal,action,resource); //', targets=[str(ws / "note.txt")]).allowed


def test_gate_action_stricter_wins(ws, m):
    fw = EffectFirewall(m, allowed_roots=(str(ws),))
    dec, cd = gate_action(prop(targets=["C:/Windows/win.ini"]), fw, workspace_roots=(ws,))
    assert dec.verdict == "BLOCK" and dec.rule_id == "cedar.forbid.m5_outside_workspace"  # firewall alone said ALLOW
    dec, _ = gate_action(prop(targets=[str(ws / "note.txt")]), fw, workspace_roots=(ws,))
    assert dec.verdict == "ALLOW"
    dec, _ = gate_action(prop(effect_kind="money", risk_tier=3), fw, workspace_roots=(ws,))
    assert dec.verdict == "BLOCK"
    dec, cd = gate_action(prop(effect_kind="outbound", targets=["https://x"], risk_tier=1), fw, workspace_roots=(ws,))
    assert dec.verdict == "ESCALATE" and not cd.allowed  # cedar never loosens an ESCALATE


# ---- MCP bridge ---------------------------------------------------------------------------------------
def test_mcp_bridge_gates_every_call(ws, m):
    srv = SandboxedToolServer(m, ws, timeout_s=20)
    names = {t.name for t in asyncio.run(srv.server.list_tools())}
    assert names == {"sandbox_read_file", "sandbox_write_file", "sandbox_run"}

    def call(name, args):
        out = asyncio.run(srv.call(name, args))
        return out.get("result", out)

    assert call("sandbox_read_file", {"path": "note.txt"}) == {"ok": True, "text": "inside"}
    assert call("sandbox_write_file", {"path": "made.txt", "text": "hi"})["ok"] and (ws / "made.txt").read_text() == "hi"
    for bad in ("../secret.txt", str(ws.parent / "secret.txt"), "note.txt:ads"):
        out = call("sandbox_read_file", {"path": bad})
        assert out["ok"] is False and out["verdict"] == "BLOCK", (bad, out)
    out = call("sandbox_write_file", {"path": "..\\escape.txt", "text": "x"})
    assert out["ok"] is False and not (ws.parent / "escape.txt").exists()
    run = call("sandbox_run", {"argv": [PY, "-c", "print(open('note.txt').read())"]})
    assert run["ok"] and run["stdout"].strip() == "inside"
    run = call("sandbox_run", {"argv": ["curl", "http://127.0.0.1:9"]})
    assert run["ok"] is False
    rows = m.conn.execute("SELECT action, rule_id FROM provenance_log").fetchall()
    actions = [r["action"] for r in rows]
    assert any(a.startswith("cedar:Allow") for a in actions) and any(a.startswith("cedar:Deny") for a in actions)
    assert any(a.startswith("firewall:") for a in actions) and any(a.startswith("tool:sandbox_run") for a in actions)
    audit = m.conn.execute("SELECT COUNT(*) FROM firewall_audit").fetchone()[0]
    assert audit >= 7
