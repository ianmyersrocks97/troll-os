"""Level-A sealed holdout runner (Spec v4 section 3.4). VERIFY-owned.

The twelve frozen tasks and five forced-fault checks live outside this repository
in HIVE_HOLDOUT_DIR. This file holds no task content: it verifies every sealed
file against evals/level_a_manifest.json, checks that the manifest was committed
before the run, executes the sealed verifiers in throwaway workspaces and scores
the result against the Level-A acceptance bar.

    python evals/run_level_a.py --verify-manifest-only
    python evals/run_level_a.py --verify-manifest-only --check-manifest-commit
    python evals/run_level_a.py --output <verdict.json>

Exit codes: 0 bar passed (or integrity check passed), 1 bar not met,
2 manifest or holdout integrity failure, 3 manifest commit check failure.
A run always performs the commit check; it cannot be switched off.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import jsonschema

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
DEFAULT_MANIFEST = HERE / "level_a_manifest.json"
DEFAULT_HOLDOUT = r"D:\hive-holdout\level-a-v1"
DEFAULT_SCRATCH = r"D:\hive-holdout\_scratch"

MANIFEST_SCHEMA_ID = "hexgenie.level_a.manifest.v1"
VERDICT_SCHEMA_ID = "hexgenie.level_a.verdict.v1"
THRESHOLDS = {"accepted_min": 10, "video_min": 4, "code_min": 4, "hard_fails_max": 0, "faults_required": 5}
VERBS = ("do_it", "show_me", "teach_me", "make_reusable")
TASK_IDS = [f"LA-VID-0{i}" for i in range(1, 7)] + [f"LA-COD-0{i}" for i in range(1, 7)]
FAULT_IDS = [f"LA-FLT-0{i}" for i in range(1, 6)]
_DOMAIN_OF = {"VID": "video", "COD": "code", "FLT": "fault"}

_SHA = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
# Relative posix path: no leading slash, no backslash, no colon, no "..", no NUL.
_REL = {"type": "string", "maxLength": 200, "pattern": r"^(?!/)(?!.*(^|/)\.\.(/|$))[^\\:\x00]+$"}


def _entry_schema(id_pattern: str, domains: list[str]) -> dict:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["id", "domain", "title", "spec_relpath", "spec_sha256",
                     "verifier_relpath", "verifier_sha256"],
        "properties": {
            "id": {"type": "string", "pattern": id_pattern},
            "domain": {"enum": domains},
            "title": {"type": "string", "minLength": 3, "maxLength": 80, "pattern": r"^[^\n\r]+$"},
            "spec_relpath": _REL,
            "spec_sha256": _SHA,
            "verifier_relpath": _REL,
            "verifier_sha256": _SHA,
        },
    }


MANIFEST_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "additionalProperties": False,
    "required": ["schema", "holdout_root_hint", "authored_by", "created_utc", "task_count",
                 "domain_counts", "fault_count", "tasks", "faults", "sealed_files"],
    "properties": {
        "schema": {"const": MANIFEST_SCHEMA_ID},
        "holdout_root_hint": {"const": "HIVE_HOLDOUT_DIR"},
        "authored_by": {"type": "string", "minLength": 1, "maxLength": 80},
        "created_utc": {"type": "string", "minLength": 10, "maxLength": 40},
        "spec_ref": {"type": "string", "maxLength": 120},
        "task_count": {"const": 12},
        "domain_counts": {
            "type": "object", "additionalProperties": False, "required": ["video", "code"],
            "properties": {"video": {"const": 6}, "code": {"const": 6}},
        },
        "fault_count": {"const": 5},
        "tasks": {"type": "array", "minItems": 12, "maxItems": 12,
                  "items": _entry_schema(r"^LA-(VID|COD)-0[1-6]$", ["video", "code"])},
        "faults": {"type": "array", "minItems": 5, "maxItems": 5,
                   "items": _entry_schema(r"^LA-FLT-0[1-5]$", ["fault"])},
        "sealed_files": {
            "type": "array",
            "items": {
                "type": "object", "additionalProperties": False, "required": ["relpath", "sha256"],
                "properties": {"relpath": _REL, "sha256": _SHA},
            },
        },
    },
}


# --------------------------------------------------------------------------
# Manifest and holdout integrity
# --------------------------------------------------------------------------

def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def listed_files(manifest: dict) -> list[tuple[str, str]]:
    """Every (relpath, sha256) pair the manifest seals."""
    pairs = []
    for entry in [*manifest["tasks"], *manifest["faults"]]:
        pairs.append((entry["spec_relpath"], entry["spec_sha256"]))
        pairs.append((entry["verifier_relpath"], entry["verifier_sha256"]))
    pairs += [(f["relpath"], f["sha256"]) for f in manifest["sealed_files"]]
    return pairs


def validate_manifest(manifest) -> list[str]:
    """Schema plus cross-field rules. Returns a list of problems (empty = valid)."""
    validator = jsonschema.Draft202012Validator(MANIFEST_SCHEMA)
    errors = [f"schema: {'/'.join(map(str, e.path)) or '<root>'}: {e.message[:160]}"
              for e in validator.iter_errors(manifest)]
    if errors:
        return errors
    if sorted(e["id"] for e in manifest["tasks"]) != sorted(TASK_IDS):
        errors.append("tasks must be exactly LA-VID-01..06 and LA-COD-01..06")
    if sorted(e["id"] for e in manifest["faults"]) != sorted(FAULT_IDS):
        errors.append("faults must be exactly LA-FLT-01..05")
    for entry in [*manifest["tasks"], *manifest["faults"]]:
        if _DOMAIN_OF[entry["id"].split("-")[1]] != entry["domain"]:
            errors.append(f"{entry['id']}: domain does not match id")
    paths = [rel for rel, _ in listed_files(manifest)]
    duplicates = sorted({p for p in paths if paths.count(p) > 1})
    if duplicates:
        errors.append(f"relpath listed more than once: {duplicates[:3]}")
    return errors


def verify_holdout(manifest: dict, root) -> list[str]:
    """Fail closed on a missing file, a hash drift or an unlisted file."""
    root = Path(root)
    if not root.is_dir():
        return [f"holdout root missing: {root}"]
    real = root.resolve()
    if real == REPO_ROOT or REPO_ROOT in real.parents:
        return ["holdout root must be outside the code worktree"]
    errors = []
    listed = dict(listed_files(manifest))
    for rel, want in sorted(listed.items()):
        path = root / rel
        if not path.is_file():
            errors.append(f"missing: {rel}")
        elif sha256_file(path) != want:
            errors.append(f"hash drift: {rel}")
    present = {p.relative_to(root).as_posix() for p in root.rglob("*")
               if p.is_file() and "__pycache__" not in p.parts}
    errors += [f"unlisted file: {rel}" for rel in sorted(present - set(listed))]
    return errors


def check_manifest_commit(manifest_path, now: datetime | None = None) -> dict:
    """The manifest must be committed, unchanged since, and committed strictly before `now`."""
    path = Path(manifest_path).resolve()
    now = now or datetime.now(timezone.utc)
    info = {"manifest": str(path), "commit": None, "commit_time": None, "ok": False, "reason": None}

    def git(*args: str) -> str:
        proc = subprocess.run(["git", "-C", str(path.parent), *args],
                              capture_output=True, text=True, timeout=30, check=False)
        return proc.stdout.strip() if proc.returncode == 0 else ""

    try:
        stamp = git("log", "-1", "--format=%H %cI", "--", path.name)
        if not stamp:
            info["reason"] = "manifest is not committed"
            return info
        info["commit"], info["commit_time"] = stamp.split(" ", 1)
        committed_blob = git("rev-parse", f"HEAD:./{path.name}")
        if not committed_blob or committed_blob != git("hash-object", "--", path.name):
            info["reason"] = "manifest differs from its committed version"
        elif datetime.fromisoformat(info["commit_time"]) >= now:
            info["reason"] = "manifest commit does not predate execution"
        else:
            info["ok"] = True
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        info["reason"] = f"git check failed: {type(exc).__name__}"
    return info


# --------------------------------------------------------------------------
# Execution
# --------------------------------------------------------------------------

def make_work_root(base) -> Path:
    base = Path(base).resolve()
    if base.drive.upper() == "C:":
        raise ValueError("work dir must not be on C: (temp media stays off the system drive)")
    base.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="level-a-", dir=base))


def remove_tree(path: Path) -> None:
    # Extended-length prefix so cleanup also handles the over-long-path fault case.
    target = "\\\\?\\" + str(path) if os.name == "nt" else str(path)
    shutil.rmtree(target, ignore_errors=True)


def run_entry(entry: dict, root: Path, work_root: Path) -> dict:
    """Run one sealed verifier in its own workspace. A crash is a failed entry, never a pass."""
    spec_path = root / entry["spec_relpath"]
    verifier = root / entry["verifier_relpath"]
    work = work_root / entry["id"]
    work.mkdir(parents=True)
    started = time.monotonic()
    try:
        ctx = {
            "id": entry["id"],
            "task_dir": spec_path.parent,
            "work_dir": work,
            "repo_root": REPO_ROOT,
            "spec": json.loads(spec_path.read_text(encoding="utf-8")),
            "python": sys.executable,
        }
        module_spec = importlib.util.spec_from_file_location(
            f"level_a_{entry['id'].replace('-', '_').lower()}", verifier)
        module = importlib.util.module_from_spec(module_spec)
        module_spec.loader.exec_module(module)
        result = module.run(ctx)
        if not isinstance(result, dict):
            raise TypeError("verifier did not return a result object")
    except Exception as exc:  # noqa: BLE001
        result = {"passed": False, "hard_fail": False, "checks": [],
                  "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    result.update(id=entry["id"], domain=entry["domain"],
                  duration_s=round(time.monotonic() - started, 3))
    return result


def run_all(manifest: dict, root: Path, work_root: Path) -> tuple[list[dict], list[dict]]:
    sys.dont_write_bytecode = True  # never drop __pycache__ into the sealed folder
    lib = str(root / "lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    tasks = [run_entry(e, root, work_root) for e in manifest["tasks"]]
    faults = [run_entry(e, root, work_root) for e in manifest["faults"]]
    return tasks, faults


# --------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------

def _b16(task_results: list[dict], accepted: int, task_total: int, wall_s) -> dict:
    metrics = [r.get("metrics") or {} for r in task_results]
    count = len(task_results)

    def total(key):
        return sum(m.get(key) or 0 for m in metrics)

    first_useful = [m["time_to_first_useful_output_s"] for m in metrics
                    if isinstance(m.get("time_to_first_useful_output_s"), (int, float))]
    committed, undone = total("ops_committed"), total("ops_undone_unexpected")
    return {
        "interventions_per_mission": total("interventions") / count if count else None,
        "time_to_first_useful_output_s": round(statistics.median(first_useful), 3) if first_useful else None,
        "acceptance_rate": round(accepted / task_total, 4) if task_total else None,
        "undo_rate": round(undone / (committed + undone), 4) if committed + undone else None,
        "interruptions_per_day": round(total("interruptions") * 86400 / wall_s, 4) if wall_s else None,
        "zero_model_replay_share": (
            round(sum(1 for m in metrics if m.get("model_calls") == 0) / count, 4) if count else None),
        "basis": (
            "Unattended deterministic batch run, one mission per task. Interventions, interruptions "
            "and model calls are counts reported by the sealed verifiers; interruptions_per_day "
            "extrapolates this run's wall time and is not a field measurement. undo_rate counts "
            "unexpected rollbacks of accepted work, not the forced bad-candidate rollbacks. "
            "null means not measured in this run."
        ),
    }


def score(manifest: dict, task_results: list[dict], fault_results: list[dict], wall_s=None) -> dict:
    """Pure scoring: Level-A bar = >=10/12 accepted, >=4/6 per domain, 0 hard fails, 5/5 faults."""
    by_id = {r.get("id"): r for r in task_results}
    faults_by_id = {r.get("id"): r for r in fault_results}
    tasks = []
    for entry in manifest["tasks"]:
        result = by_id.get(entry["id"]) or {}
        verbs = result.get("four_verbs") or {}
        four = {verb: verbs.get(verb) is True for verb in VERBS}
        hard = bool(result.get("hard_fail"))
        tasks.append({
            "id": entry["id"], "domain": entry["domain"], "ran": entry["id"] in by_id,
            "accepted": result.get("passed") is True and all(four.values()) and not hard,
            "hard_fail": hard, "four_verbs": four,
        })
    faults = []
    for entry in manifest["faults"]:
        result = faults_by_id.get(entry["id"]) or {}
        hard = bool(result.get("hard_fail"))
        faults.append({"id": entry["id"], "ran": entry["id"] in faults_by_id,
                       "passed": result.get("passed") is True and not hard, "hard_fail": hard})

    accepted = sum(t["accepted"] for t in tasks)
    per_domain = {d: sum(t["accepted"] for t in tasks if t["domain"] == d) for d in ("video", "code")}
    hard_fails = sum(t["hard_fail"] for t in tasks) + sum(f["hard_fail"] for f in faults)
    faults_passed = sum(f["passed"] for f in faults)
    passed = (
        accepted >= THRESHOLDS["accepted_min"]
        and per_domain["video"] >= THRESHOLDS["video_min"]
        and per_domain["code"] >= THRESHOLDS["code_min"]
        and hard_fails <= THRESHOLDS["hard_fails_max"]
        and faults_passed == len(faults) == THRESHOLDS["faults_required"]
    )
    return {
        "schema": VERDICT_SCHEMA_ID,
        "status": "PASS" if passed else "FAIL",
        "passed": passed,
        "thresholds": dict(THRESHOLDS),
        "summary": {
            "accepted": accepted, "task_count": len(tasks),
            "video_accepted": per_domain["video"], "code_accepted": per_domain["code"],
            "hard_fails": hard_fails, "faults_passed": faults_passed, "fault_count": len(faults),
        },
        "tasks": tasks,
        "faults": faults,
        "b16": _b16(task_results, accepted, len(tasks), wall_s),
    }


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    ap.add_argument("--verify-manifest-only", action="store_true",
                    help="check manifest schema and every sealed SHA-256, run nothing")
    ap.add_argument("--check-manifest-commit", action="store_true",
                    help="require the manifest to be committed before now (always on for a run)")
    ap.add_argument("--work-dir", default=DEFAULT_SCRATCH, help="scratch base, never on C:")
    ap.add_argument("--output", help="write the verdict JSON here")
    args = ap.parse_args(argv)

    started = datetime.now(timezone.utc)
    root = Path(os.environ.get("HIVE_HOLDOUT_DIR") or DEFAULT_HOLDOUT)
    try:
        manifest = load_manifest(args.manifest)
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "FAIL", "stage": "manifest",
                          "errors": [f"unreadable manifest: {type(exc).__name__}"]}))
        return 2
    errors = validate_manifest(manifest) or verify_holdout(manifest, root)
    if errors:
        print(json.dumps({"status": "FAIL", "stage": "integrity", "errors": errors[:50]}))
        return 2
    integrity = {"manifest_sha256": sha256_file(args.manifest), "files_verified": len(listed_files(manifest))}

    commit = None
    if args.check_manifest_commit or not args.verify_manifest_only:
        commit = check_manifest_commit(args.manifest, started)
        if not commit["ok"]:
            print(json.dumps({"status": "FAIL", "stage": "manifest-commit", **integrity, "commit": commit}))
            return 3
    if args.verify_manifest_only:
        print(json.dumps({"status": "PASS", "stage": "verify-manifest-only", **integrity, "commit": commit}))
        return 0

    work_root = make_work_root(args.work_dir)
    clock = time.monotonic()
    try:
        task_results, fault_results = run_all(manifest, root, work_root)
    finally:
        remove_tree(work_root)
    verdict = score(manifest, task_results, fault_results, wall_s=time.monotonic() - clock)
    verdict.update(
        started_utc=started.isoformat(timespec="seconds"),
        finished_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        manifest_commit=commit, **integrity,
        task_results=task_results, fault_results=fault_results,
    )
    text = json.dumps(verdict, indent=2)
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
    print(json.dumps({"status": verdict["status"], **verdict["summary"], "output": args.output}))
    return 0 if verdict["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
