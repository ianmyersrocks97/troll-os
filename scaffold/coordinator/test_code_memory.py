"""Code maps use the existing confirmation, profile and output boundaries."""
import base64
import io
import json
from pathlib import Path
import stat
import zipfile

import pytest

from scaffold.coordinator import code_memory as cm
from scaffold.coordinator.operation_intent import resolve_request
from scaffold.coordinator.test_intent_jobs import client, USER, _wait
from scaffold.creative.design import ActionError, RequestHint


def upload(sources, mode=stat.S_IFREG):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        for name, content in sources.items():
            entry = zipfile.ZipInfo(name)
            entry.external_attr = mode << 16
            z.writestr(entry, content)
    return [{"name": "project.zip", "b64": base64.b64encode(stream.getvalue()).decode()}]


def project():
    return upload({"src/pay.py": "def charge(): return 394", "cart.js": "function sum() {}"})


def graph(files, stop):
    return {"symbols": {"1": ["buy", "main.py", 1, "Function"], "2": ["checkout", "pay.py", 2, "Function"],
                        "3": ["charge", "pay.py", 4, "Function"]}, "links": [[1, 2], [2, 3]],
            "partial": 0, "unresolved": 0, "files": {"pay.py": "hash"}}


@pytest.mark.parametrize("bad", ["../p.py", "src/../x.ts", "/root.js", ".git/hooks/file.py", "a\\b.py",
                                 "secret.py", "src/config.js", ".env", "a.txt", "C:/a.py", "node_modules/x.js"])
def test_unsafe_members(bad):
    with pytest.raises(ActionError):
        files = upload({bad.replace("\\", "/"): "ok"})
        if "\\" in bad:
            blob = base64.b64decode(files[0]["b64"]).replace(b"a/b.py", b"a\\b.py")
            files[0]["b64"] = base64.b64encode(blob).decode()
        cm.unpack(files)


@pytest.mark.parametrize("items", [
    {"x.py": "x", "X.py": "z"}, {"x.py": b"\xff"}, {"y.js": "a" * (512*1024 + 1)},
    {"src.py": "password = 'not for a code map'"}, {"x.rs": "nul\0"}, {}])
def test_reject_secret_collision_binary_or_size(items):
    with pytest.raises(ActionError):
        cm.unpack(upload(items))


def test_link():
    with pytest.raises(ActionError):
        cm.unpack(upload({"a.py": "other.py"}, stat.S_IFLNK))


@pytest.mark.parametrize("prompt,mode", [
    ("Hey Trollie, map this codebase real quick", "map"), ("remember my project", "map"),
    ("Could you please scan this repo?", "map"), ("Walk me through the codebase", "map"),
    ("Who calls checkout?", "callers"), ("What does checkout call?", "uses"),
    ("Where is checkout defined?", "find"), ("What's changed in this project?", "changes"),
    ("What breaks if I change charge?", "impact"), ("Forget my code map", "forget"),
    ("Show me how this codebase works", "map"), ("Map this code", "map"),
    ("Map this folder", "map"), ("Index my code", "map"), ("What changed in my code?", "changes"),
    ("Delete my code map", "forget"), ("What functions does checkout call?", "uses")])
def test_routing(monkeypatch, prompt, mode):
    monkeypatch.setattr(cm, "available", lambda: True)
    body = {"input_files": project()} if mode in ("map", "changes") else {}
    result = resolve_request(prompt, body, code_match=lambda name: name in ("charge", "checkout"))
    assert result["action"] == "code_memory" and result["params"]["mode"] == mode


def test_no_capture_or_background_scan(monkeypatch):
    monkeypatch.setattr(cm, "available", lambda: False)
    with pytest.raises(RequestHint):
        resolve_request("Map this codebase", {"input_files": project()})
    with pytest.raises(ActionError):
        resolve_request("Don't map this codebase", {"input_files": project()})
    assert cm.prepare("Read aloud: what calls checkout?", {}) is None
    assert cm.prepare("Find my photos", {}) is None
    assert cm.prepare("Forget this code map and erase the file", {}) is None
    assert resolve_request("Read aloud: Map this codebase", {})["params"]["key"] == "HIVE-334"


def test_profile_compare_and_swap():
    from types import SimpleNamespace
    store = {}
    ts = SimpleNamespace(store=SimpleNamespace(get=store.get, set=store.__setitem__), for_intents=lambda pid: None)
    cm.publish(ts, "one", {"previous": None}, {"version": "v1"})
    assert cm.snapshot(ts, "two") == {}
    with pytest.raises(ActionError):
        cm.publish(ts, "one", {"previous": None}, {})
    assert cm.snapshot(ts, "one") == {"version": "v1"}


def test_approved_queries_and_clear(client, monkeypatch):
    monkeypatch.setattr(cm, "available", lambda: True)
    calls = []
    def fake(files, stop):
        calls.append(sorted(files))
        return graph(files, stop)
    monkeypatch.setattr(cm, "index", fake)
    def plan(text, attach=False):
        body = {"text": text}
        if attach:
            body["input_files"] = project()
        resp = client.post("/api/comp/intent/" + ("compose" if attach else "plan"), headers=USER, json=body)
        assert resp.status_code == 200, resp.text
        return resp.json()
    def run(p):
        assert p.get("status") == "planned", p
        body = {"proposal_id": p["t2_proposal"]["id"], "input_modality": "keyboard",
                "plan_sha256": p["plan_sha256"]}
        resp = client.post("/api/comp/intent/confirm", headers=USER, json=body)
        assert resp.status_code == 200, resp.text
        tid = resp.json()["task_id"]
        task = _wait(client, tid)["task"]
        assert task["state"] == "done", task
        assert not task.get("recipe") and not task.get("circle_recipe")
        return client.get(f"/api/comp/intent/jobs/{tid}/output", headers=USER).text
    assert plan("What calls charge?")["status"] == "needs_input"
    draft = plan("Map this codebase", True)
    assert not calls and "pay.py" not in json.dumps(draft)
    assert "3 symbols" in run(draft)
    assert "Called by   checkout" in run(plan("What calls charge?"))
    assert "2 hops   buy" in run(plan("What breaks if I change charge?"))
    assert "pay.py:4" in run(plan("Where is charge defined?"))
    assert "cleared" in run(plan("Forget my code map"))
    assert plan("What calls charge?")["status"] == "needs_input"
    assert len(calls) == 1

@pytest.mark.parametrize("words", ["Who runs Google?", "Who uses Linux?", "What does NASA use?",
    "What breaks if I change the oil?", "Find my iPhone", "Where are my AirPods?", "Who runs YouTube?", "Who uses PayPal?",
    "What calls should I make today?", "What calls do I have today?", "What calls did I miss?",
    "What does my mom call?", "Where is the function room?", "Where is my class tomorrow?", "Find a class near me", "Find a payment method", "What calls for celebration?",
    "Find my zip code", "Find a cooking class", "Where is the dress code?",
    "Explain my project", "Explain this project", "What changed in this project?"])
def test_everyday_requests_are_left_alone(words):
    assert cm.prepare(words, {}, code_match=lambda t: t == "checkout") is None
    assert cm.prepare(words, {"input_files": [{"name": "note.docx"}]}) is None


def test_mixed_archive(monkeypatch):
    monkeypatch.setattr(cm, "available", lambda: True)
    files = upload({"__init__.py": "", "README.md": "hi", "package.json": "{}", "main.py": "def ok(): pass"})
    params = cm.prepare("Map this folder", {"input_files": files})["params"]
    assert params["count"] == 1 and "3 file(s) skipped" in cm.describe(params)
    with pytest.raises(ActionError):
        cm.unpack(upload({"../README.md": "", "main.py": "def ok(): pass"}))


def test_ignored_members_are_never_inflated():
    files = upload({"main.py": "def ok(): pass", "package-lock.json": "x" * 600000,
                    **{f"node_modules/n{i}.js": "y" for i in range(1300)}})
    assert cm.unpack(files, with_counts=True) == ({"main.py": b"def ok(): pass"}, 1301)


def test_spoken_symbol_followup_needs_a_real_match():
    words = "What does place order call?"
    assert cm.prepare(words, {}) is None
    plan = cm.prepare(words, {}, code_match=lambda name: cm._clean(name) == cm._clean("placeOrder"))
    assert plan["params"]["mode"] == "uses" and plan["params"]["term"] == "place order"


@pytest.mark.parametrize("prompt", [
    "Run a technology audit", "Audit this project for reusable code",
    "Scan my folder for tools", "What libraries does this project use?",
    "What tools can we reuse here?", "Check this repo for dependencies",
])
def test_technology_route(prompt, monkeypatch):
    files = upload({"src/test.py": "import networkx", "pyproject.toml": "networkx", "secret.py": "ignore",
                    "node_modules/x.js": "ignored", "package.json": 'token="nobody"'})
    monkeypatch.setattr(cm, "available", lambda: False)
    p = resolve_request(prompt, {"input_files": files})["params"]
    assert p["mode"] == "technology" and p["count"] == 2 and p["skipped"] == 3
    assert "100 reference operations" in cm.describe(p)
    assert list(cm.unpack(files)) == ["src/test.py"]
    with pytest.raises(RequestHint, match="Code folder"):
        resolve_request(prompt, {})


def test_audit_never_runs_sources_or_overwrites_saved_map(client, monkeypatch):
    monkeypatch.setattr(cm, "index", lambda *a: pytest.fail("not a code map"))
    post = "/api/comp/intent/"
    response = client.post(post + "compose", headers=USER, json={
        "text": "Run a technology audit", "input_files": upload({
            "test.py": "raise RuntimeError('never run me')", "package.json": '{"dependencies":{"networkx":"2"}}'})})
    assert response.status_code == 200, response.text
    plan = response.json()
    assert plan["status"] == "planned" and plan["requires_approval"]
    assert "never run me" not in response.text
    approved = client.post(post + "confirm", headers=USER, json={
        "proposal_id": plan["t2_proposal"]["id"], "input_modality": "keyboard", "plan_sha256": plan["plan_sha256"]})
    tid = approved.json()["task_id"]
    task = _wait(client, tid)["task"]
    assert task["state"] == "done", task
    assert task["outputs"][0]["name"] == "HIVE_Technology_Audit_501-600.md"
    report = client.get(post + "jobs/" + tid + "/output", headers=USER).text
    assert "HIVE-501" in report and "HIVE-600" in report and "never run me" not in report
    assert client.post(post + "plan", headers=USER, json={"text": "What calls checkout?"}).json()["status"] == "needs_input"


def test_scout_named_technology(tmp_path):
    files = upload({"pyproject.toml": "package = 'my-library'", "foo.py": "import my_library as private_name"})
    p = resolve_request("Scout this project for my library", {"input_files": files})["params"]
    assert p["mode"] == "technology" and p["term"] == "my library"
    p["previous"] = None
    state = {"prior": {}}
    text = cm.run(p, tmp_path, lambda: False, state).read_text()
    assert "foo.py:1" in text and "pyproject.toml:1" in text and "private_name" not in text
    assert "update" not in state
    assert cm.prepare("Search my project for a.*", {"input_files": files}) is None
    with pytest.raises(InterruptedError):
        cm.run(p, tmp_path, lambda: True, state)


def test_zip_audit_keeps_source_ahead_of_optional_manifests(monkeypatch):
    files = upload({"package-lock.json": "x" * (cm.scope.MAX_FILE + 1),
                    "package.json": "x" * 98, "main.py": "x = 42"})
    monkeypatch.setattr(cm.scope, "MAX_BYTES", 100)
    assert cm.unpack(files, technology=True, with_counts=True) == ({"main.py": b"x = 42"}, 2)
    with pytest.raises(RequestHint, match="technology audit"):
        cm.prepare("Map this folder", {"input_files": upload({"package.json": "{}"})})


def test_installed_audit_needs_confirmation_and_no_attached_project(client, monkeypatch):
    from scaffold.scout import technology
    calls = []
    original = technology.installed_report

    def counted(stop):
        calls.append(True)
        return original(stop)

    monkeypatch.setattr(technology, "installed_report", counted)
    post = "/api/comp/intent/"
    plan = client.post(post + "plan", headers=USER, json={"text": "Audit the tools on Troll OS"}).json()
    assert plan["status"] == "planned" and plan["requires_approval"] and not calls, plan
    approved = client.post(post + "confirm", headers=USER, json={
        "proposal_id": plan["t2_proposal"]["id"], "input_modality": "keyboard", "plan_sha256": plan["plan_sha256"]})
    tid = approved.json()["task_id"]
    task = _wait(client, tid)["task"]
    assert task["state"] == "done" and len(calls) == 1, task
    report = client.get(post + "jobs/" + tid + "/output", headers=USER).text
    assert "Verified 0" in report and "HIVE-621" in report and "HIVE-720" in report
    with pytest.raises(RequestHint, match="Remove attachments"):
        cm.prepare("Run a technology audit on Troll OS", {"input_files": upload({"main.py":"pass"})})


def test_only_explicit_audit_reads_selected_zip_metadata():
    raw = upload({"a/pkg.dist-info/METADATA": "Name: scipy\nVersion: 2.3.4", "b/receipts/pass.json": '{"ok":true}',
                  "a/main.py": "pass", "c/personal.json": "private", "b/receipts/key.json": "private",
                  "b/receipts/s.json": 'password="private"'})
    assert sorted(cm.unpack(raw, technology=True)) == ["a/main.py", "a/pkg.dist-info/METADATA", "b/receipts/pass.json"]
    assert list(cm.unpack(raw)) == ["a/main.py"]
