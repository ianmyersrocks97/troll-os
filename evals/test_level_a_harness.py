"""Harness tests for the Level-A sealed holdout runner. VERIFY-owned.

These tests never execute a sealed task or fault: they cover manifest schema,
SHA-256 sealing, tamper detection, the manifest-commit gate and the scoring bar.
Scratch files are tiny and live under the D: scratch folder, never on C:.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_level_a as rla  # noqa: E402

HOLDOUT = Path(os.environ.get("HIVE_HOLDOUT_DIR") or rla.DEFAULT_HOLDOUT)
needs_holdout = pytest.mark.skipif(
    not HOLDOUT.is_dir(), reason="sealed holdout folder is not present on this machine")
ALLOWED_KEYS = {
    "schema", "holdout_root_hint", "authored_by", "created_utc", "spec_ref", "task_count",
    "domain_counts", "video", "code", "fault_count", "tasks", "faults", "sealed_files",
    "id", "domain", "title", "spec_relpath", "spec_sha256", "verifier_relpath",
    "verifier_sha256", "relpath", "sha256",
}


@pytest.fixture(scope="module")
def manifest():
    return rla.load_manifest(rla.DEFAULT_MANIFEST)


@pytest.fixture
def scratch():
    base = Path(rla.DEFAULT_SCRATCH)
    base.mkdir(parents=True, exist_ok=True)
    path = Path(tempfile.mkdtemp(prefix="harness-test-", dir=base))
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def holdout_copy(scratch):
    copy_root = scratch / "holdout"
    shutil.copytree(HOLDOUT, copy_root, ignore=shutil.ignore_patterns("__pycache__"))
    return copy_root


def cli(*args, holdout=None):
    env = dict(os.environ)
    if holdout is not None:
        env["HIVE_HOLDOUT_DIR"] = str(holdout)
    proc = subprocess.run(
        [sys.executable, "-B", str(Path(rla.__file__)), *args],
        capture_output=True, text=True, env=env, timeout=120, check=False,
    )
    return proc.returncode, json.loads(proc.stdout.strip().splitlines()[-1])


# ---------------------------------------------------------------- manifest schema

def test_real_manifest_is_schema_valid(manifest):
    assert rla.validate_manifest(manifest) == []


def test_real_manifest_identity_and_counts(manifest):
    assert manifest["schema"] == "hexgenie.level_a.manifest.v1"
    assert manifest["holdout_root_hint"] == "HIVE_HOLDOUT_DIR"
    assert manifest["authored_by"] == "claude-fable-5-2"
    assert manifest["task_count"] == 12 and manifest["fault_count"] == 5
    assert manifest["domain_counts"] == {"video": 6, "code": 6}
    assert [t["id"] for t in manifest["tasks"]] == rla.TASK_IDS
    assert [f["id"] for f in manifest["faults"]] == rla.FAULT_IDS
    assert [t["domain"] for t in manifest["tasks"]] == ["video"] * 6 + ["code"] * 6


def test_real_manifest_carries_no_spoilers(manifest):
    """Only metadata and digests: no patches, solutions, test bodies or long free text."""
    def walk(node):
        if isinstance(node, dict):
            assert set(node) <= ALLOWED_KEYS, sorted(set(node) - ALLOWED_KEYS)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
        elif isinstance(node, str):
            assert len(node) <= 200 and "\n" not in node
            for marker in ("diff --git", "@@", "assert ", "def ", "import "):
                assert marker not in node
    walk(manifest)


def _drop(key):
    return lambda m: m.pop(key)


def _set(path, value):
    def apply(m):
        node = m
        for step in path[:-1]:
            node = node[step]
        node[path[-1]] = value
    return apply


MUTATIONS = {
    "missing_tasks": _drop("tasks"),
    "missing_sealed_files": _drop("sealed_files"),
    "wrong_schema_id": _set(["schema"], "hexgenie.level_a.manifest.v0"),
    "wrong_root_hint": _set(["holdout_root_hint"], "D:/hive-holdout"),
    "task_count_eleven": _set(["task_count"], 11),
    "fault_count_four": _set(["fault_count"], 4),
    "domain_counts_skewed": _set(["domain_counts"], {"video": 7, "code": 5}),
    "one_task_removed": lambda m: m["tasks"].pop(),
    "one_fault_removed": lambda m: m["faults"].pop(),
    "duplicate_task_id": _set(["tasks", 1, "id"], "LA-VID-01"),
    "domain_contradicts_id": _set(["tasks", 0, "domain"], "code"),
    "short_sha": _set(["tasks", 0, "spec_sha256"], "abc123"),
    "uppercase_sha": _set(["tasks", 0, "verifier_sha256"], "A" * 64),
    "traversal_relpath": _set(["tasks", 0, "spec_relpath"], "../outside/spec.json"),
    "absolute_relpath": _set(["sealed_files", 0, "relpath"], "/etc/passwd"),
    "drive_relpath": _set(["sealed_files", 0, "relpath"], "C:/x/spec.json"),
    "reference_patch_smuggled_in": _set(["tasks", 0, "reference_patch"], "--- a\n+++ b\n"),
    "top_level_solution_key": _set(["solutions"], {}),
    "multiline_title": _set(["tasks", 0, "title"], "line one\nline two"),
    "relpath_listed_twice": lambda m: m["sealed_files"].append(dict(m["sealed_files"][0])),
}


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_schema_rejects_bad_manifest(manifest, name):
    broken = copy.deepcopy(manifest)
    MUTATIONS[name](broken)
    assert rla.validate_manifest(broken), f"{name} was accepted"


# ---------------------------------------------------------------- sealed hashes

@needs_holdout
def test_real_holdout_matches_manifest(manifest):
    assert rla.verify_holdout(manifest, HOLDOUT) == []
    assert len(rla.listed_files(manifest)) == len(set(rel for rel, _ in rla.listed_files(manifest)))


@needs_holdout
def test_cli_verify_manifest_only_passes_and_runs_nothing(manifest):
    code, out = cli("--verify-manifest-only")
    assert code == 0
    assert out["status"] == "PASS" and out["stage"] == "verify-manifest-only"
    assert out["files_verified"] == len(rla.listed_files(manifest))
    assert "summary" not in out and "tasks" not in out


@needs_holdout
def test_modified_byte_fails_closed(manifest, holdout_copy):
    victim = holdout_copy / manifest["tasks"][0]["verifier_relpath"]
    data = bytearray(victim.read_bytes())
    data[len(data) // 2] ^= 0x01
    victim.write_bytes(bytes(data))
    assert rla.verify_holdout(manifest, holdout_copy) == [
        f"hash drift: {manifest['tasks'][0]['verifier_relpath']}"]
    code, out = cli("--verify-manifest-only", holdout=holdout_copy)
    assert code == 2 and out["status"] == "FAIL" and out["stage"] == "integrity"


@needs_holdout
def test_every_sealed_file_is_individually_protected(manifest, holdout_copy):
    for rel, _ in rla.listed_files(manifest):
        path = holdout_copy / rel
        original = path.read_bytes()
        path.write_bytes(original + b"\n# drift")
        assert rla.verify_holdout(manifest, holdout_copy) == [f"hash drift: {rel}"]
        path.write_bytes(original)
    assert rla.verify_holdout(manifest, holdout_copy) == []


@needs_holdout
def test_missing_file_fails_closed(manifest, holdout_copy):
    rel = manifest["faults"][0]["spec_relpath"]
    (holdout_copy / rel).unlink()
    assert rla.verify_holdout(manifest, holdout_copy) == [f"missing: {rel}"]
    assert cli("--verify-manifest-only", holdout=holdout_copy)[0] == 2


@needs_holdout
def test_unlisted_file_fails_closed(manifest, holdout_copy):
    (holdout_copy / "tasks" / "conftest.py").write_text("# planted\n", encoding="utf-8")
    assert rla.verify_holdout(manifest, holdout_copy) == ["unlisted file: tasks/conftest.py"]
    assert cli("--verify-manifest-only", holdout=holdout_copy)[0] == 2


def test_missing_holdout_root_fails_closed(manifest, scratch):
    errors = rla.verify_holdout(manifest, scratch / "not-here")
    assert len(errors) == 1 and errors[0].startswith("holdout root missing")
    assert cli("--verify-manifest-only", holdout=scratch / "not-here")[0] == 2


def test_holdout_inside_code_worktree_is_rejected(manifest):
    assert rla.verify_holdout(manifest, rla.HERE) == ["holdout root must be outside the code worktree"]


def test_unreadable_manifest_fails_closed(scratch):
    bad = scratch / "level_a_manifest.json"
    bad.write_text("{not json", encoding="utf-8")
    code, out = cli("--verify-manifest-only", "--manifest", str(bad))
    assert code == 2 and out["status"] == "FAIL"


# ---------------------------------------------------------------- manifest commit gate

def test_commit_check_fails_on_uncommitted_temp_manifest(scratch):
    temp = scratch / "level_a_manifest.json"
    shutil.copy(rla.DEFAULT_MANIFEST, temp)
    info = rla.check_manifest_commit(temp)
    assert info["ok"] is False and info["commit"] is None
    assert info["reason"] == "manifest is not committed"


@needs_holdout
def test_cli_commit_check_fails_on_uncommitted_temp_manifest(scratch):
    temp = scratch / "level_a_manifest.json"
    shutil.copy(rla.DEFAULT_MANIFEST, temp)
    code, out = cli("--verify-manifest-only", "--check-manifest-commit", "--manifest", str(temp))
    assert code == 3
    assert out["status"] == "FAIL" and out["stage"] == "manifest-commit"
    assert out["commit"]["ok"] is False


@needs_holdout
def test_run_is_refused_before_any_task_when_manifest_uncommitted(scratch, monkeypatch, capsys):
    """A plain run (no flags) must stop at the commit gate and execute nothing."""
    temp = scratch / "level_a_manifest.json"
    shutil.copy(rla.DEFAULT_MANIFEST, temp)
    called = []
    monkeypatch.setattr(rla, "run_all", lambda *a, **k: called.append(a) or ([], []))
    monkeypatch.setattr(rla, "make_work_root", lambda *a, **k: called.append(a) or scratch)
    out_file = scratch / "verdict.json"
    code = rla.main(["--manifest", str(temp), "--work-dir", str(scratch), "--output", str(out_file)])
    assert code == 3
    assert called == []
    assert not out_file.exists()
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["stage"] == "manifest-commit"


def _committed_and_clean(path: Path) -> bool:
    def git(*args):
        return subprocess.run(["git", "-C", str(path.parent), *args],
                              capture_output=True, text=True, check=False)
    tracked = git("ls-files", "--error-unmatch", path.name).returncode == 0
    return tracked and git("status", "--porcelain", "--", path.name).stdout.strip() == ""


def test_commit_check_accepts_committed_file_and_requires_it_to_predate_the_run():
    """Uses a long-committed VERIFY file as a stand-in for a committed manifest."""
    stand_in = rla.HERE / "common.py"
    if not _committed_and_clean(stand_in):
        pytest.skip("stand-in file is modified or untracked in this worktree")
    good = rla.check_manifest_commit(stand_in)
    assert good["ok"] is True and len(good["commit"]) == 40 and good["reason"] is None
    early = rla.check_manifest_commit(stand_in, now=datetime(2000, 1, 1, tzinfo=timezone.utc))
    assert early["ok"] is False and early["reason"] == "manifest commit does not predate execution"
    exact = rla.check_manifest_commit(stand_in, now=datetime.fromisoformat(good["commit_time"]))
    assert exact["ok"] is False


# ---------------------------------------------------------------- execution plumbing (fake entries only)

def _fake_entry(root: Path, entry_id: str, verifier_source: str) -> dict:
    folder = root / "fake" / entry_id
    folder.mkdir(parents=True)
    (folder / "spec.json").write_text(json.dumps({"id": entry_id}), encoding="utf-8")
    (folder / "verify.py").write_text(verifier_source, encoding="utf-8")
    return {"id": entry_id, "domain": "video", "spec_relpath": f"fake/{entry_id}/spec.json",
            "verifier_relpath": f"fake/{entry_id}/verify.py"}


def test_run_entry_gives_each_verifier_its_own_workspace(scratch):
    source = (
        "from pathlib import Path\n"
        "def run(ctx):\n"
        "    Path(ctx['work_dir'], 'made.txt').write_text(ctx['spec']['id'])\n"
        "    return {'passed': True, 'hard_fail': False, 'checks': []}\n"
    )
    entry = _fake_entry(scratch, "FAKE-OK", source)
    work = scratch / "work"
    work.mkdir()
    result = rla.run_entry(entry, scratch, work)
    assert result["passed"] is True and result["id"] == "FAKE-OK" and result["domain"] == "video"
    assert (work / "FAKE-OK" / "made.txt").read_text() == "FAKE-OK"
    assert result["duration_s"] >= 0


@pytest.mark.parametrize("source", [
    "def run(ctx):\n    raise RuntimeError('boom')\n",
    "def run(ctx):\n    return 'PASS'\n",
    "this is not python\n",
    "x = 1\n",
])
def test_run_entry_turns_a_broken_verifier_into_a_failure(scratch, source):
    entry = _fake_entry(scratch, "FAKE-BAD", source)
    work = scratch / "work"
    work.mkdir()
    result = rla.run_entry(entry, scratch, work)
    assert result["passed"] is False and result["error"]


def test_work_root_refuses_the_system_drive():
    with pytest.raises(ValueError):
        rla.make_work_root(r"C:\level-a-scratch-should-never-exist")
    assert not Path(r"C:\level-a-scratch-should-never-exist").exists()


# ---------------------------------------------------------------- scoring bar

ALL_VERBS = {verb: True for verb in rla.VERBS}


def _results(manifest, video_ok=6, code_ok=6, faults_ok=5):
    quota = {"video": video_ok, "code": code_ok}
    tasks = []
    for entry in manifest["tasks"]:
        ok = quota[entry["domain"]] > 0
        quota[entry["domain"]] -= 1
        tasks.append({
            "id": entry["id"], "passed": ok, "hard_fail": False, "four_verbs": dict(ALL_VERBS),
            "metrics": {"interventions": 0, "interruptions": 0, "model_calls": 0,
                        "ops_committed": 1 if ok else 0, "ops_undone_unexpected": 0 if ok else 1,
                        "time_to_first_useful_output_s": 1.5 if ok else None},
        })
    faults = [{"id": entry["id"], "passed": index < faults_ok, "hard_fail": False}
              for index, entry in enumerate(manifest["faults"])]
    return tasks, faults


@pytest.mark.parametrize("video_ok, code_ok, faults_ok, expect", [
    (6, 6, 5, True),
    (5, 5, 5, True),
    (4, 6, 5, True),
    (6, 4, 5, True),
    (5, 4, 5, False),   # 9 of 12
    (4, 5, 5, False),   # 9 of 12
    (3, 6, 5, False),   # video below 4
    (6, 3, 5, False),   # code below 4
    (0, 0, 5, False),
    (6, 6, 4, False),   # one forced fault failed
    (6, 6, 0, False),
])
def test_acceptance_bar(manifest, video_ok, code_ok, faults_ok, expect):
    verdict = rla.score(manifest, *_results(manifest, video_ok, code_ok, faults_ok))
    assert verdict["passed"] is expect
    assert verdict["status"] == ("PASS" if expect else "FAIL")
    assert verdict["summary"] == {
        "accepted": video_ok + code_ok, "task_count": 12, "video_accepted": video_ok,
        "code_accepted": code_ok, "hard_fails": 0, "faults_passed": faults_ok, "fault_count": 5,
    }


def test_one_hard_fail_in_a_task_fails_the_bar(manifest):
    tasks, faults = _results(manifest)
    tasks[0]["hard_fail"] = True
    verdict = rla.score(manifest, tasks, faults)
    assert verdict["passed"] is False
    assert verdict["summary"]["hard_fails"] == 1 and verdict["summary"]["accepted"] == 11


def test_one_hard_fail_in_a_fault_fails_the_bar(manifest):
    tasks, faults = _results(manifest)
    faults[2]["hard_fail"] = True
    verdict = rla.score(manifest, tasks, faults)
    assert verdict["passed"] is False
    assert verdict["summary"]["hard_fails"] == 1 and verdict["summary"]["faults_passed"] == 4


@pytest.mark.parametrize("verb", rla.VERBS)
def test_each_of_the_four_verbs_is_required(manifest, verb):
    tasks, faults = _results(manifest)
    for task in tasks[:3]:
        task["four_verbs"][verb] = False
    verdict = rla.score(manifest, tasks, faults)
    assert verdict["summary"]["accepted"] == 9 and verdict["passed"] is False
    assert verdict["tasks"][0]["four_verbs"][verb] is False
    assert set(verdict["tasks"][0]["four_verbs"]) == set(rla.VERBS)


@pytest.mark.parametrize("value", [None, "true", 1, "yes"])
def test_verbs_must_be_real_booleans(manifest, value):
    tasks, faults = _results(manifest)
    tasks[0]["four_verbs"]["teach_me"] = value
    assert rla.score(manifest, tasks, faults)["tasks"][0]["accepted"] is False


def test_missing_verbs_block_acceptance(manifest):
    tasks, faults = _results(manifest)
    tasks[0]["four_verbs"] = None
    del tasks[1]["four_verbs"]
    verdict = rla.score(manifest, tasks, faults)
    assert [t["accepted"] for t in verdict["tasks"][:3]] == [False, False, True]


def test_missing_results_are_never_accepted(manifest):
    tasks, faults = _results(manifest)
    verdict = rla.score(manifest, tasks[:9], faults[:4])
    assert verdict["passed"] is False
    assert verdict["summary"]["accepted"] == 9 and verdict["summary"]["faults_passed"] == 4
    assert [t["ran"] for t in verdict["tasks"]].count(False) == 3
    empty = rla.score(manifest, [], [])
    assert empty["passed"] is False and empty["summary"]["accepted"] == 0


def test_results_for_unknown_ids_do_not_count(manifest):
    tasks, faults = _results(manifest, video_ok=3, code_ok=6)
    tasks.append({"id": "LA-VID-99", "passed": True, "hard_fail": False, "four_verbs": dict(ALL_VERBS)})
    assert rla.score(manifest, tasks, faults)["summary"]["accepted"] == 9


def test_passed_must_be_a_real_boolean(manifest):
    tasks, faults = _results(manifest)
    tasks[0]["passed"] = "PASS"
    faults[0]["passed"] = 1
    verdict = rla.score(manifest, tasks, faults)
    assert verdict["tasks"][0]["accepted"] is False and verdict["faults"][0]["passed"] is False


def test_b16_measures_are_all_reported(manifest):
    verdict = rla.score(manifest, *_results(manifest, video_ok=5, code_ok=5), wall_s=120.0)
    b16 = verdict["b16"]
    assert set(b16) == {
        "interventions_per_mission", "time_to_first_useful_output_s", "acceptance_rate",
        "undo_rate", "interruptions_per_day", "zero_model_replay_share", "basis",
    }
    assert b16["interventions_per_mission"] == 0
    assert b16["time_to_first_useful_output_s"] == 1.5
    assert b16["acceptance_rate"] == round(10 / 12, 4)
    assert b16["undo_rate"] == round(2 / 12, 4)
    assert b16["interruptions_per_day"] == 0
    assert b16["zero_model_replay_share"] == 1.0


def test_b16_unmeasured_values_stay_null(manifest):
    b16 = rla.score(manifest, [], [])["b16"]
    assert b16["interventions_per_mission"] is None
    assert b16["time_to_first_useful_output_s"] is None
    assert b16["undo_rate"] is None and b16["interruptions_per_day"] is None
    assert b16["acceptance_rate"] == 0


def test_thresholds_match_the_level_a_bar():
    assert rla.THRESHOLDS == {
        "accepted_min": 10, "video_min": 4, "code_min": 4, "hard_fails_max": 0, "faults_required": 5,
    }
