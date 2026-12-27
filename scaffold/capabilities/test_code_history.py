"""HIVE-671..675 against the checks written in the capability file of 26 Dec 2026.

Every repository here is built in pytest's own temporary folder.
"""
import base64
import io
import json
import os
import subprocess
import zipfile

import pytest

from scaffold.capabilities.code_history import GIT
from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import execute
from scaffold.capabilities.operations import get_tool
from scaffold.coordinator.test_intent_jobs import client, USER
from scaffold.coordinator.test_operation_intent import job

pytestmark = pytest.mark.skipif(not GIT.is_file(), reason="Git is not installed")


def git(folder, *args):
    env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="t",
               GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
    return subprocess.run([str(GIT), "-c", "core.autocrlf=false", *args], cwd=folder, env=env, check=True,
                          capture_output=True).stdout.decode().strip()


def project(root, name="project"):
    repo = root / name
    repo.mkdir(parents=True)
    git(repo, "init", "-b", "main")
    return repo


def commit(repo, message, **files):
    for leaf, body in files.items():
        (repo / leaf.replace("_", ".")).write_bytes(body.encode())
    git(repo, "add", "-A")
    git(repo, "commit", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def run(n, data, root):
    receipt = execute(get_tool(f"HIVE-{n}"), data, root)
    name = next(f for f in receipt["files"] if f.endswith(".json"))
    return json.loads((root / name).read_text(encoding="utf-8"))


def test_671_two_agents_one_filename_and_the_owner_keeps_their_edit(tmp_path):
    repo = project(tmp_path)
    base = commit(repo, "start", menu_py="start\n")
    (repo / "menu.py").write_text("owner's unsaved work\n", encoding="utf-8")
    (repo / "notes.txt").write_text("untracked\n", encoding="utf-8")
    hook = repo / ".git/hooks/post-checkout"
    hook.write_text("#!/bin/sh\necho ran > \"$(dirname \"$0\")/../../../hooked\"\n", encoding="ascii")
    hook.chmod(0o755)
    outs = []
    for order in ("agent-1", "agent-2"):
        outs.append(run(671, {"repo": "project", "order": order, "base": "main"}, tmp_path))
        (tmp_path / "code-checkout.json").unlink()
    trees = [tmp_path / o["checkout"] for o in outs]
    for i, tree in enumerate(trees):
        assert (tree / "menu.py").read_text() == "start\n" and outs[i]["base"] == base
        (tree / "menu.py").write_text(f"agent {i}\n", encoding="utf-8")
    assert [(t / "menu.py").read_text() for t in trees] == ["agent 0\n", "agent 1\n"]
    assert outs[0]["build"] != outs[1]["build"] and outs[0]["uncommitted_left_alone"] == 2
    assert (repo / "menu.py").read_text() == "owner's unsaved work\n" and git(repo, "rev-parse", "HEAD") == base
    assert not (tmp_path / "hooked").exists()
    with pytest.raises(ValueError, match="already exists"):
        run(671, {"repo": "project", "order": "agent-1"}, tmp_path)


def test_672_reordered_and_dropped_patches(tmp_path):
    repo = project(tmp_path)
    base = commit(repo, "base", a_txt="base\n")
    git(repo, "switch", "-c", "old")
    old = {w: commit(repo, f"add {w}", **{f"{w}_txt": f"the {w} change has its own words\n" * 3})
           for w in ("alpha", "bravo", "charlie", "delta")}
    git(repo, "switch", "-c", "new", base)
    for w in ("delta", "alpha", "charlie"):
        git(repo, "cherry-pick", old[w])
        git(repo, "commit", "--amend", "-m", f"add {w}", "--date=2001-01-01T00:00:00Z")
    out = run(672, {"repo": "project", "old": [base, "old"], "new": [base, "new"]}, tmp_path)
    assert [r["old"] for r in out["missing"]] == [old["bravo"]] and not out["added"] and out["reordered"]
    assert {p["old"] for p in out["paired"]} == {old[w] for w in ("alpha", "charlie", "delta")}
    assert all(p["old"] != p["new"] and not p["changed"] for p in out["paired"])


def regression(root, broken_from=5, unbuilt=()):
    repo = project(root)
    ids = [commit(repo, f"step {i}", total_py="def (\n" if i in unbuilt else f"X = {2 if i < broken_from else 3}\n",
                  n_txt=str(i)) for i in range(9)]
    return ids


CHECK = {"file": "total.py", "contains": "X = 2"}


def test_673_finds_the_seeded_failure(tmp_path):
    ids = regression(tmp_path)
    out = run(673, {"repo": "project", "check": CHECK}, tmp_path)
    assert out["first_failing"] == ids[5] and out["last_passing"] == ids[4] and not out["unresolved"]
    assert out["commits_checked"] < 9


def test_673_skipped_commits_report_ambiguity(tmp_path):
    ids = regression(tmp_path)
    results = {c[:12]: ("pass" if i < 4 else "skip" if i < 6 else "fail") for i, c in enumerate(ids)}
    out = run(673, {"repo": "project", "check": {"results": results}}, tmp_path)
    assert out["first_failing"] is None and out["unresolved"] == ids[4:7] and out["last_passing"] == ids[3]


def test_673_never_runs_project_code(tmp_path):
    repo = project(tmp_path)
    commit(repo, "ok", m_py="x = 1\n")
    commit(repo, "trap", m_py=f"open({str(tmp_path / 'ran')!r}, 'w')\n")
    last = commit(repo, "broken", m_py="def (\n")
    out = run(673, {"repo": "project", "check": {"file": "m.py", "parses": "python"}}, tmp_path)
    assert out["first_failing"] == last and not (tmp_path / "ran").exists()


def test_673_endpoints_must_disagree(tmp_path):
    regression(tmp_path, broken_from=99)
    with pytest.raises(Blocked, match="must pass on the working"):
        run(673, {"repo": "project", "check": CHECK}, tmp_path)


BLOCK = "def compute_the_grand_total(values):\n    return sum(value for value in values)\n"
OTHER = "".join(f"setting_number_{i} = 'unrelated configuration value {i}'\n" for i in range(4))


def test_674_moved_block_points_at_where_it_was_written(tmp_path):
    repo = project(tmp_path)
    wrote = commit(repo, "write total", m_py=BLOCK + OTHER)
    commit(repo, "move total down", m_py=OTHER + BLOCK)
    out = run(674, {"repo": "project", "file": "m.py", "start": 5, "end": 6}, tmp_path)
    assert [(r["commit"], r["subject"], r["original_line"]) for r in out["lines"]] == [
        (wrote, "write total", 1), (wrote, "write total", 2)]
    assert "not proof" in out["note"]


def test_675_receiver_verifies_and_missing_history_is_reported(tmp_path):
    repo = project(tmp_path)
    base = commit(repo, "one", a_txt="one\n")
    tip = commit(repo, "two", a_txt="two\n")
    (repo / "photo.raw").write_bytes(b"untracked asset")
    empty = project(tmp_path, "receiver")
    out = run(675, {"repo": "project", "refs": ["main"], "baseline": base, "receiver": "receiver"}, tmp_path)
    assert out["prerequisites"] == [base] == out["receiver_missing"]
    assert out["untracked_not_included"] == ["photo.raw"]
    bundle = tmp_path / "code-handoff.bundle"
    with pytest.raises(subprocess.CalledProcessError):
        git(empty, "bundle", "verify", str(bundle))
    git(empty, "fetch", str(repo), "main")
    git(empty, "reset", "--hard", base)
    git(empty, "bundle", "verify", str(bundle))
    assert git(empty, "bundle", "list-heads", str(bundle)) == f"{tip} refs/heads/main"


@pytest.mark.parametrize("config", [
    "[core]\n\tfsmonitor = evil\n", "[filter \"x\"]\n\tsmudge = evil\n", "[include]\n\tpath = ../x\n",
    "[core]\n\thooksPath = hooks\n", "[diff \"x\"]\n\ttextconv = evil\n", "[core] fsmonitor = evil\n",
    "[core]\n\tautocrlf = false \\\n",
])
def test_repository_settings_that_could_run_programs_are_refused(tmp_path, config):
    repo = project(tmp_path)
    commit(repo, "one", a_txt="one\n")
    with (repo / ".git/config").open("a", encoding="utf-8") as stream:
        stream.write(config)
    with pytest.raises(Blocked, match="custom Git settings"):
        run(674, {"repo": "project", "file": "a.txt", "start": 1, "end": 1}, tmp_path)


@pytest.mark.parametrize("name", ["..", "../project", "C:/", "/etc", "project/../..", "", None])
def test_only_a_repository_inside_the_job_is_opened(tmp_path, name):
    outside = project(tmp_path)
    commit(outside, "one", a_txt="one\n")
    root = tmp_path / "job"
    root.mkdir()
    with pytest.raises((ValueError, Blocked)):
        run(674, {"repo": name, "file": "a.txt", "start": 1, "end": 1}, root)
    assert not list(root.iterdir())


def test_borrowed_objects_are_refused(tmp_path):
    repo = project(tmp_path)
    commit(repo, "one", a_txt="one\n")
    (repo / ".git/objects/info/alternates").write_text("C:/elsewhere/objects\n", encoding="ascii")
    with pytest.raises(Blocked, match="outside the job folder"):
        run(674, {"repo": "project", "file": "a.txt", "start": 1, "end": 1}, tmp_path)


@pytest.mark.parametrize("n", range(671, 676))
@pytest.mark.parametrize("data", [{}, {"repo": "absent"}, {"bundle": "damaged.bundle"}, {"bundle": "absent.bundle"}],
                         ids=["empty", "no-repo", "damaged", "no-bundle"])
def test_wrong_or_empty_input_writes_no_result(tmp_path, n, data):
    (tmp_path / "damaged.bundle").write_bytes(b"# v2 git bundle\nnot a bundle")
    rest = {"order": "x", "old": ["a", "b"], "new": ["a", "c"], "check": CHECK, "file": "a", "start": 1, "end": 1,
            "refs": ["main"]}
    with pytest.raises((ValueError, OSError, Blocked)):
        execute(get_tool(f"HIVE-{n}"), dict(rest, **data) if data else {}, tmp_path)
    assert not list(tmp_path.glob("code-*"))


@pytest.mark.parametrize("n,key,wrong", [
    (671, "base", "0" * 40), (672, "missing", []), (673, "first_failing", "0" * 40), (674, "lines", []),
    (675, "refs", ["refs/heads/other"]),
])
def test_the_independent_check_rejects_a_wrong_answer(tmp_path, n, key, wrong):
    tool = get_tool(f"HIVE-{n}")
    data = tool.example(tmp_path)
    result = tool.run(data, tmp_path)
    assert tool.verify(data, result, tmp_path)
    path = tmp_path / result["files"][-1]
    out = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(dict(out, **{key: wrong})), encoding="utf-8")
    assert not tool.verify(data, result, tmp_path)


@pytest.fixture
def bundle(tmp_path):
    repo = project(tmp_path, "source")
    base = commit(repo, "write total", total_py="def total():\n    return 2\n")
    git(repo, "switch", "-c", "old")
    commit(repo, "add note", note_txt="a note\n")
    git(repo, "switch", "main")
    commit(repo, "change total", total_py="def total():\n    return 3\n")
    git(repo, "bundle", "create", str(tmp_path / "project.bundle"), "main", "old")
    raw = (tmp_path / "project.bundle").read_bytes()
    return base, {"name": "project.bundle", "b64": base64.b64encode(raw).decode()}


@pytest.mark.parametrize("words,n", [
    ("Make a separate checkout named fix-1 from main in this bundle", 671),
    ("Compare the patches from {base} to old with {base} to main in this bundle", 672),
    ('Find the commit where total.py stopped containing "return 2" in this bundle', 673),
    ("Who last changed lines 1 to 2 of total.py in this bundle?", 674),
    ("Prepare an offline handoff of main since {base} from this bundle", 675),
])
def test_plain_words_through_the_coordinator(client, bundle, words, n):
    base, attached = bundle
    task, data = job(client, words.format(base=base), input_files=[attached])
    assert f"HIVE-{n}" in task["goal"]
    if n == 675:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            out = json.loads(z.read("results/code-handoff.json"))
            assert z.read("results/code-handoff.bundle").startswith(b"# v2 git bundle")
        assert out["prerequisites"] == [base]
        return
    out = json.loads(data)
    assert {671: lambda: out["branch"] == "hive/fix-1",
            672: lambda: [r["subject"] for r in out["missing"]] == ["add note"],
            673: lambda: out["subject"] == "change total",
            674: lambda: [r["subject"] for r in out["lines"]] == ["write total", "change total"]}[n]()
