"""run_swarm against a fake Ruflo MCP process (a real child inside the sandbox job). No node, no model."""
from __future__ import annotations

import contextlib
import json
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scaffold.v4_forge import ruflo_adapter as ruflo  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="sandbox job objects are Win32")

FAKE = r'''
import json, os, sys, threading, time
mode, mem, lock = sys.argv[1], {}, threading.Lock()
def note(line):
    with lock:
        with open("fake.log", "a") as f: f.write(line + "\n")
json.dump(dict(os.environ), open("env.json", "w"))
def reply(i, data):
    with lock:
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": i, "result": {"content": [{"type": "text", "text": json.dumps(data)}]}}) + "\n")
        sys.stdout.flush()
def handle(m):
    if m["method"] == "initialize": return reply(m["id"], {})
    name, a = m["params"]["name"], m["params"]["arguments"]
    note(name)
    out = {"success": True}
    if name == "swarm_init": out = {"swarmId": "s1"}
    if name == "memory_store": mem[a["key"]] = a["value"]
    if name == "memory_retrieve": out = {"value": mem.get(a["key"])}
    if name == "agent_execute":
        if mode == "hang" and a["agentId"] != "lead": time.sleep(60)
        time.sleep(0.3)
        ok = not (mode == "w2fail" and a["agentId"] == "w2") and not (mode == "allfail" and a["agentId"] != "lead")
        out = {"success": ok, "error": None if ok else "boom", "output": "text from " + a["agentId"] + " :: " + a["prompt"],
               "model": "llama3" if mode == "wrongmodel" else "openai/gpt-oss-20b", "usage": {"inputTokens": 5, "outputTokens": 7}}
    reply(m["id"], out)
for line in sys.stdin:
    threading.Thread(target=handle, args=(json.loads(line),), daemon=True).start()
'''

GOAL, ROLES = "write a palindrome check", ["edge cases", "code", "tests"]


def _guard(model=ruflo.MODEL, reason=None):
    held = []

    @contextlib.contextmanager
    def cm():
        held.append("in")
        yield {"model": model, "reason": reason}
        held.append("out")

    cm.held = held
    return cm


def _adapter(tmp_path, mode="ok", loaded=True, **kw):
    script = tmp_path / "fake.py"
    script.write_text(FAKE, encoding="utf-8")
    kw.setdefault("allowed_tools", ruflo.SWARM_TOOLS)
    return ruflo.RufloAdapter(tmp_path / "st", command=[sys.executable, str(script), mode],
                              model_loaded=lambda m: loaded, **kw)


def _log(tmp_path) -> list[str]:
    p = tmp_path / "st" / "fake.log"
    return p.read_text().split() if p.exists() else []


def _closed(rec) -> bool:
    from scaffold.sandbox.runner import pid_alive

    return rec["process"]["closed"] and not pid_alive(rec["process"]["pid"])


def test_swarm_runs_workers_in_parallel_through_memory_and_shuts_down(tmp_path):
    guard = _guard()
    rec = _adapter(tmp_path).run_swarm(GOAL, ROLES, gpu_guard=guard, wall_s=60)
    assert rec["state"] == "done" and rec["reason"] == "", rec
    calls = rec["calls"]
    assert [c["phase"] for c in calls] == ["plan", "work", "work", "work", "merge"]
    work = calls[1:4]
    assert max(c["started_at"] for c in work) < min(c["finished_at"] for c in work)
    assert all(c["model"] == ruflo.MODEL and c["output_tokens"] == 7 and c["ok"] for c in calls)
    assert "text from w2" in rec["answer"]  # the merge prompt carried what staging memory returned
    log = _log(tmp_path)
    assert log.count("memory_store") == 3 and log.count("memory_retrieve") == 3 and log[-1] == "swarm_shutdown"
    assert log.count("agent_spawn") == 4 and _closed(rec) and guard.held == ["in", "out"]


def test_environment_is_loopback_only_and_carries_no_inherited_keys(tmp_path, monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "NVIDIA_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.setenv(k, "sk-leak")
    monkeypatch.setenv("OLLAMA_BASE_URL", "https://ollama.com")
    monkeypatch.setenv("NODE_OPTIONS", "--inspect")
    rec = _adapter(tmp_path).run_swarm(GOAL, ["one"], gpu_guard=_guard(), wall_s=60)
    assert rec["state"] == "done", rec
    env = json.loads((tmp_path / "st" / "env.json").read_text())
    assert "sk-leak" not in env.values() and "ANTHROPIC_API_KEY" not in env
    assert env["OLLAMA_BASE_URL"] == "http://127.0.0.1:1234" and env["RUFLO_PROVIDER"] == "ollama"
    assert env["OLLAMA_DEFAULT_MODEL"] == ruflo.MODEL and env["OLLAMA_API_KEY"] == "local"
    assert "ruflo_netguard.cjs" in env["NODE_OPTIONS"] and "--inspect" not in env["NODE_OPTIONS"]
    st = str((tmp_path / "st").resolve())
    assert env["HOME"] == env["USERPROFILE"] == str(Path(st) / "home") and env["CLAUDE_FLOW_CWD"] == st
    assert env["RUFLO_MCP_ENFORCE_POLICY"] == "1" and env["CLAUDE_FLOW_DB_PATH"].startswith(st)


@pytest.mark.parametrize("url", ["https://ollama.com", "http://10.0.0.5:1234", "http://example.com:1234"])
def test_non_loopback_base_url_refused(tmp_path, url):
    with pytest.raises(PermissionError):
        ruflo.RufloAdapter(tmp_path / "st", base_url=url)
    assert not (tmp_path / "st").exists()


def test_allowlist_gates_before_anything_spawns(tmp_path):
    with pytest.raises(PermissionError, match="ruflo_tool_not_in_allowlist"):
        _adapter(tmp_path, allowed_tools=ruflo.SWARM_TOOLS - {"memory_store"}).run_swarm(GOAL, ROLES, gpu_guard=_guard())
    assert not (tmp_path / "st" / "env.json").exists()


def test_request_caps(tmp_path):
    a = _adapter(tmp_path)
    for goal, roles in [("", ROLES), ("g" * 1501, ROLES), (GOAL, []), (GOAL, ["a"] * 4), (GOAL, "code"), (GOAL, [1])]:
        with pytest.raises(ValueError):
            a.run_swarm(goal, roles, gpu_guard=_guard())


@pytest.mark.parametrize("guard, loaded", [(_guard(None, "swap_in_progress"), True), (_guard("qwen4"), True),
                                           (_guard(), False), (None, True)])
def test_busy_gpu_spawns_nothing(tmp_path, guard, loaded):
    rec = _adapter(tmp_path, loaded=loaded).run_swarm(GOAL, ROLES, gpu_guard=guard)
    assert rec["state"] == "busy" and rec["reason"] and not rec["calls"]
    assert not (tmp_path / "st" / "env.json").exists()


@pytest.mark.parametrize("mode, state, reason", [("w2fail", "done", "workers_failed: w2"),
                                                 ("allfail", "failed", "all_workers_failed"),
                                                 ("wrongmodel", "failed", "lead_plan_failed")])
def test_failures_are_reported_and_cleaned_up(tmp_path, mode, state, reason):
    rec = _adapter(tmp_path, mode).run_swarm(GOAL, ROLES, gpu_guard=_guard(), wall_s=60)
    assert (rec["state"], rec["reason"]) == (state, reason), rec
    assert _log(tmp_path)[-1] == "swarm_shutdown" and _closed(rec)


def test_wall_time_limit_shuts_down(tmp_path):
    t0 = time.monotonic()
    rec = _adapter(tmp_path, "hang").run_swarm(GOAL, ROLES, gpu_guard=_guard(), wall_s=6)
    assert rec["state"] == "timeout" and time.monotonic() - t0 < 20, rec
    assert _log(tmp_path)[-1] == "swarm_shutdown" and _closed(rec)


def test_cancel_shuts_down(tmp_path):
    cancel, rec = threading.Event(), {}

    def stop_when_working():
        for _ in range(600):
            if len(rec.get("calls", [])) >= 2:
                break
            time.sleep(0.05)
        cancel.set()

    threading.Thread(target=stop_when_working, daemon=True).start()
    _adapter(tmp_path, "hang").run_swarm(GOAL, ROLES, gpu_guard=_guard(), cancel=cancel, wall_s=60, record=rec)
    assert rec["state"] == "cancelled", rec
    assert _log(tmp_path)[-1] == "swarm_shutdown" and _closed(rec)


def _node(env, cwd, script, *args):
    import subprocess

    node = json.loads(ruflo.DEFAULT_PINS.read_text(encoding="utf-8"))["tools"]["ruflo"]["node"]["path"]
    if not Path(node).is_file():
        pytest.skip("pinned node not installed")
    out = subprocess.run([node, "--input-type=module", "-e", script, *args], cwd=cwd, env=env, capture_output=True,
                         text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_real_ruflo_keeps_staging_as_its_project_under_a_marked_parent(tmp_path):
    mod = ruflo.DEFAULT_INSTALL_DIR / "node_modules/@claude-flow/cli-core/dist/src/mcp-tools/types.js"
    if not mod.is_file():
        pytest.skip("pinned ruflo not installed")
    (tmp_path / "claude-flow.config.json").write_text("{}")  # the parent folder is a Ruflo project
    a = _adapter(tmp_path)
    js = ("const m=await import(process.argv[1]);const c=m.getProjectCwd();delete process.env.CLAUDE_FLOW_CWD;"
          "console.log(JSON.stringify([c,m.getProjectCwd()]))")
    assert _node(a.environment(), a.staging_dir, js, mod.as_uri()) == [str(a.staging_dir)] * 2


def test_real_ruflo_policy_denies_shell_network_and_file_tools(tmp_path):
    mod = ruflo.DEFAULT_INSTALL_DIR / "node_modules/@claude-flow/cli/dist/src/mcp-tools/policy-enforcer.js"
    if not mod.is_file():
        pytest.skip("pinned ruflo not installed")
    a = _adapter(tmp_path)
    js = ("const m=await import(process.argv[1]);const ok=t=>m.evaluateToolCall(m.loadMcpPolicy(),'s',t).allowed;"
          "console.log(JSON.stringify([m.isPolicyEnforcementEnabled(),...process.argv.slice(2).map(ok)]))")
    tools = ["terminal_execute", "http_fetch", "hooks_codemod", *sorted(ruflo.SWARM_TOOLS)]
    assert _node(a.environment(), a.staging_dir, js, mod.as_uri(), *tools) == [True] + [False] * 3 + [True] * 6


@pytest.mark.parametrize("breaks", [None, "package-lock.json", str(ruflo.CLI_ENTRY), "node.exe", "version", "pins"])
def test_install_is_launched_only_when_it_matches_the_pins(tmp_path, breaks):
    root, node = tmp_path / "inst", tmp_path / "inst" / "node.exe"
    for pkg in ("ruflo", "@claude-flow/cli"):
        (root / "node_modules" / pkg / "bin").mkdir(parents=True)
        (root / "node_modules" / pkg / "package.json").write_text(json.dumps({"version": ruflo.RUFLO_VERSION}))
    files = [root / "package-lock.json", root / ruflo.CLI_ENTRY, node]
    for f in files:
        f.write_text("good")
    good, pins = ruflo._sha256(b"good"), tmp_path / "pins.yaml"
    pins.write_text(json.dumps({"tools": {"ruflo": {"version": ruflo.RUFLO_VERSION, "lock": {"sha256_lf": good},
                                                    "entry_sha256": good, "node": {"path": str(node), "sha256": good}}}}))
    if breaks == "pins":
        pins.unlink()
    elif breaks == "version":
        (root / "node_modules/@claude-flow/cli/package.json").write_text('{"version": "3.88.2"}')
    elif breaks:
        (root / breaks).write_text("changed")
    argv = ruflo.RufloAdapter(tmp_path / "st", install_dir=root, pins_path=pins).command()
    assert argv == (None if breaks else [str(node), str((root / ruflo.CLI_ENTRY).resolve()), "mcp", "start"])


def test_run_routes_user_only_one_at_a_time_and_cancel(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from scaffold.coordinator.server import create_app

    def fake_run(self, goal, roles, *, cancel, record, **kw):
        record.update(calls=[])
        cancel.wait(30)
        raise RuntimeError("secret D:/path")

    monkeypatch.setattr(ruflo.RufloAdapter, "run_swarm", fake_run)
    client = TestClient(create_app(tmp_path / "state", token="u", hive_token="h", use_dbos=False))
    user, hive, body = {"X-HG-Token": "u"}, {"X-HG-Token": "h"}, {"goal": GOAL, "roles": ROLES}
    run = "/api/v4/ruflo/run"
    assert client.post(run, json=body).status_code in (401, 403)
    assert client.post(run, json=body, headers=hive).status_code == 403
    assert client.post(run, json=body, headers={**user, "Origin": "https://evil.example"}).status_code == 403
    assert client.post(run, json={"goal": "", "roles": ROLES}, headers=user).status_code == 400
    started = client.post(run, json=body, headers=user)
    assert started.status_code == 200, started.text
    one = f"/api/v4/ruflo/runs/{started.json()['run_id']}"
    assert client.post(run, json=body, headers=user).status_code == 409
    assert client.get(one, headers=hive).status_code == client.post(one + "/cancel", headers=hive).status_code == 403
    assert client.get(one, headers=user).json()["run"]["state"] == "running"
    assert client.post(one + "/cancel", headers=user).json()["cancel_requested"]
    for _ in range(200):
        rec = client.get(one, headers=user).json()["run"]
        if rec["state"] != "running":
            break
        time.sleep(0.05)
    assert rec["state"] == "failed" and rec["reason"] == "ruflo_internal_error: RuntimeError"


def test_missing_or_wrong_version_install_is_honest(tmp_path):
    a = ruflo.RufloAdapter(tmp_path / "st", allowed_tools=ruflo.SWARM_TOOLS, install_dir=tmp_path / "nowhere")
    assert a.run_swarm(GOAL, ROLES, gpu_guard=_guard())["reason"] == "ruflo_binary_not_installed"
    pkg = tmp_path / "nowhere" / "node_modules" / "ruflo"
    (pkg / "bin").mkdir(parents=True)
    (pkg / "bin" / "ruflo.js").write_text("")
    (pkg / "package.json").write_text('{"version": "3.88.2"}')
    assert a.command() is None


def test_netguard_refuses_non_loopback_in_node(tmp_path):
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    js = ("const net=require('net');const no=e=>console.log('REFUSED');"
          "net.connect(80,'203.0.113.1').on('error',no);net.connect({host:'ollama.com',port:443}).on('error',no);"
          "fetch('https://ollama.com/').then(()=>console.log('OPEN'),()=>{console.log('REFUSED');"
          "const s=net.createServer().listen(0,'127.0.0.1',()=>net.connect(s.address().port,'127.0.0.1',function(){"
          "console.log('LOOPBACK');this.end();s.close()}))});")
    out = subprocess.run([node, "--require", str(ruflo.NETGUARD), "-e", js], capture_output=True, text=True, timeout=60)
    assert out.stdout.split() == ["REFUSED", "REFUSED", "REFUSED", "LOOPBACK"], out.stderr
