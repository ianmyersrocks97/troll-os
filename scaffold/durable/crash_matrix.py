"""S0-06 acceptance driver: kill the pipeline process during each of the five steps (plus a torn-write
case), resume, and check counts / one valid receipt / idempotent second start / executor boundary.

  <python-with-dbos> crash_matrix.py --out evidence/s0-06-builder/matrix-windows.json
  <python-with-dbos> crash_matrix.py --cases execute          # one case

Every case gets a fresh state dir (nothing shared). Stub route only: receipts are NOT_RUN for model
routes by design; this proves durability mechanics, not a model result. Kill method is recorded:
Windows = TerminateProcess (Popen.kill), POSIX = SIGKILL. They are different mechanisms and the
Windows run is never reported as the Linux kill -9 acceptance.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import receipt_effect  # noqa: E402

PIPE = HERE / "hive_pipeline.py"
STEPS = ["intake", "route", "execute", "verify", "store_receipt"]
EXPECTED = "[[40]]"


def child_env(state: Path, **extra) -> dict:
    env = {k: v for k, v in os.environ.items()
           if not k.upper().endswith(("_API_KEY", "_TOKEN")) and (not k.upper().startswith(("HIVE_", "OTEL_", "LITELLM_")) or k == "HIVE_EXECUTOR_SRC")}
    env.update({"HIVE_STATE_DIR": str(state), "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"})
    env.update({k: str(v) for k, v in extra.items()})
    return env


def run_py(py, args, env, timeout=180):
    return subprocess.run([py, "-I", "-B", str(PIPE), *args], env=env, capture_output=True, text=True, timeout=timeout, cwd=str(state_cwd(env)))


def state_cwd(env) -> Path:
    return Path(env["HIVE_STATE_DIR"])


def effects(state: Path, wid: str) -> list[str]:
    p = state / "effects.log"
    return [l.split()[1] for l in p.read_text(encoding="utf-8").splitlines() if l.startswith(wid + " ")] if p.exists() else []


def wf_rows(state: Path, wid: str) -> int:
    with sqlite3.connect(state / "dbos.sqlite") as c:
        return c.execute("select count(*) from workflow_status where workflow_uuid=?", (wid,)).fetchone()[0]


def sha(p: Path) -> str | None:
    p = Path(p)
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None  # a missing receipt is a failed check, not a crash


def kill(proc: subprocess.Popen) -> str:
    if os.name == "nt":
        proc.kill()  # TerminateProcess
        return "windows TerminateProcess (Popen.kill) - NOT Linux kill -9"
    os.kill(proc.pid, signal.SIGKILL)
    return "posix SIGKILL (kill -9)"


def case(py: str, step: str, torn: bool, root: Path, sabotage: str | None = None) -> dict:
    name = step + ("_torn" if torn else "") + (f"__SABOTAGE_{sabotage}" if sabotage else "")
    state = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=root))
    wid = f"HX-S0-06-{name}-{time.time_ns() % 10**9}"
    checks, notes = {}, []
    extra = {"HIVE_TEST_DELAY_STEP": step, "HIVE_TEST_DELAY": 10}
    if torn:
        extra["HIVE_TEST_TORN_RECEIPT"] = 1
    if sabotage:
        extra["HIVE_TEST_SABOTAGE"] = sabotage
    env = child_env(state, **extra)
    logf = open(state / "first-driver.log", "wb")  # files, not pipes: DBOS logs enough to fill a pipe and block the child
    proc = subprocess.Popen([py, "-I", "-B", str(PIPE), "start", "--work-id", wid, "--expected", EXPECTED], env=env, cwd=str(state),
                            stdout=logf, stderr=logf)
    marker = "torn_written" if torn else step
    t0 = time.time()
    while marker not in effects(state, wid):
        if proc.poll() is not None or time.time() - t0 > 120:
            return {"case": name, "status": "FAIL", "reason": "pipeline never reached kill point", "driver_log_tail": (state / "first-driver.log").read_text(errors="replace")[-800:]}
        time.sleep(0.1)
    method = kill(proc)
    proc.wait(timeout=30)
    logf.close()
    pre = effects(state, wid)
    receipt = state / "receipts" / f"{wid}.json"
    if torn:
        ok, why, _ = receipt_effect.validate_file(receipt, wid)
        checks["torn_file_present_and_invalid_before_resume"] = receipt.exists() and not ok
    else:
        checks["no_receipt_before_resume"] = not receipt.exists()
    sab_env = {"HIVE_TEST_SABOTAGE": sabotage} if sabotage else {}
    res = run_py(py, ["resume"], child_env(state, **sab_env))  # no delay hooks on resume
    checks["resume_exit_0"] = res.returncode == 0
    ev = effects(state, wid)
    idx = STEPS.index(step)
    want = {s: (1 if STEPS.index(s) < idx else 2 if s == step else 1) for s in STEPS}
    got = {s: ev.count(s) for s in STEPS}
    checks["step_counts"] = got == want
    notes.append({"want": want, "got": got})
    files = sorted(p.name for p in (state / "receipts").glob("*") if p.name.startswith(wid))
    checks["exactly_one_receipt_file"] = files.count(f"{wid}.json") == 1
    checks["no_extra_receipt_files"] = all(f == f"{wid}.json" or ".partial." in f for f in files)
    quarantined = [f for f in files if ".partial." in f]
    checks["partial_quarantined_iff_torn"] = (len(quarantined) == 1) if torn else (len(quarantined) == 0)
    ok, why, data = receipt_effect.validate_file(receipt, wid)
    checks["receipt_valid_json_schema"] = ok
    checks["receipt_is_stub_NOT_RUN_not_PASS"] = bool(data) and data["status"] == "NOT_RUN" and data["routes_used"][0]["kind"] == "stub"
    checks["verifier_passed_stub_sql"] = bool(data) and data["verdict"]["passed"] is True
    checks["no_tmp_leftovers"] = not list((state / "receipts").glob(".*.tmp"))
    before = (sha(receipt), len(effects(state, wid)), wf_rows(state, wid))
    again = run_py(py, ["start", "--work-id", wid, "--expected", EXPECTED], child_env(state, **sab_env))
    after = (sha(receipt), len(effects(state, wid)), wf_rows(state, wid))
    checks["second_start_exit_0"] = again.returncode == 0
    checks["second_start_no_new_workflow_row"] = before[2] == after[2] == 1
    checks["second_start_no_step_reexecution"] = before[1] == after[1]
    checks["second_start_receipt_unchanged_and_single"] = before[0] == after[0] and sorted(
        p.name for p in (state / "receipts").glob(wid + "*")).count(f"{wid}.json") == 1
    bst = json.loads((state / "executor" / wid / "state.json").read_text(encoding="utf-8"))
    checks["boundary_state_passed_no_in_flight"] = bst["state"] == "passed" and bst["in_flight"] is None
    checks["boundary_recorded_INTERRUPTED_for_killed_step"] = [h["step"] for h in bst["history"] if h["status"] == "INTERRUPTED"] == [step]
    mode = bst.get("bridge_mode")
    checks["bridge_is_executor_functions_not_fallback"] = mode == "executor-functions"
    checks["bridge_mode_recorded"] = mode in ("executor-functions", "local-fallback")
    if mode == "executor-functions":
        cps = sorted((state / "executor" / wid / "checkpoints").glob("c*.json"))
        docs = [json.loads(c.read_text(encoding="utf-8")) for c in cps]
        checks["executor_checkpoint_written_by_source_function"] = (len(cps) >= 5 and all("best_sha256" in d and "new_progress" in d for d in docs)
                                                                    and bst["bridge"]["bound"]["checkpoint"].endswith(":254"))
        checks["checkpoint_hashes_the_stored_receipt"] = bool(docs) and receipt.exists() and docs[-1]["best_sha256"].get("receipt.json") == sha(receipt)
    status = "PASS" if all(checks.values()) else "FAIL"
    return {"case": name, "bridge_mode": mode, "sabotage": sabotage, "status": status, "work_id": wid, "kill_method": method, "state_dir": str(state), "effects_before_resume": pre,
            "checks": checks, "notes": notes, "receipt_sha256": before[0], "resume_stdout_tail": res.stdout[-300:], "resume_stderr_tail": res.stderr[-300:]}


def validator_negatives(root: Path) -> dict:
    """The receipt validator itself must reject torn/invalid receipts (guards against vacuous PASS)."""
    good = {"work_id": "w", "status": "NOT_RUN", "routes_used": [{"kind": "stub"}], "verdict": {}, "usage": {}, "input_digest": "d"}
    text = receipt_effect.canonical(good)
    bad = {"half": text[: len(text) // 2], "empty": "", "array": "[]", "status": text.replace("NOT_RUN", "MAYBE"),
           "workid": text.replace('"w"', '"x"', 1), "no_routes": text.replace('"routes_used": [\n    {\n      "kind": "stub"\n    }\n  ]', '"routes_used": []')}
    rejected = {k: (not receipt_effect.validate_text(v, "w")[0]) for k, v in bad.items()}
    return {"good_accepted": receipt_effect.validate_text(text, "w")[0], "bad_rejected": rejected,
            "status": "PASS" if receipt_effect.validate_text(text, "w")[0] and all(rejected.values()) else "FAIL"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--out")
    ap.add_argument("--cases", nargs="*", default=STEPS + ["store_receipt_torn"])
    ap.add_argument("--workdir", default=None)
    ap.add_argument("--no-sabotage", action="store_true", help="skip the negative controls")
    a = ap.parse_args()
    root = Path(a.workdir or tempfile.mkdtemp(prefix="s0-06-matrix-"))
    root.mkdir(parents=True, exist_ok=True)
    results = []
    for c in a.cases:
        torn = c.endswith("_torn")
        r = case(a.python, c.removesuffix("_torn"), torn, root)
        print(r["case"], r["status"], {k: v for k, v in r.get("checks", {}).items() if not v})
        results.append(r)
    controls = []
    if not a.no_sabotage:  # the matrix must FAIL these broken effects, else it proves nothing
        for sab, must_fail in (("duplicate_effect", "no_extra_receipt_files"), ("missing_effect", "receipt_valid_json_schema")):
            r = case(a.python, "store_receipt", False, root, sabotage=sab)
            caught = r.get("status") == "FAIL" and r.get("checks", {}).get(must_fail) is False
            print(r["case"], "CAUGHT" if caught else "NOT CAUGHT", "(expected FAIL on", must_fail + ")")
            controls.append({"sabotage": sab, "expected_failing_check": must_fail, "caught": caught, "case": r})
    neg = validator_negatives(root)
    print("validator_negatives", neg["status"])
    overall = "PASS" if all(r["status"] == "PASS" for r in results) and neg["status"] == "PASS" and all(c["caught"] for c in controls) else "FAIL"
    out = {"platform": sys.platform, "python": sys.version.split()[0], "interpreter": a.python, "overall": overall,
           "kill_method_note": "Windows runs use TerminateProcess; only POSIX runs use SIGKILL (kill -9)",
           "sources": {p.name: sha(p) for p in sorted(HERE.glob("*.py"))}, "cases": results, "sabotage_controls": controls, "validator_negatives": neg}
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        with open(a.out, "x", encoding="utf-8") as f:
            json.dump(out, f, indent=2)
    print("OVERALL", overall)
    return 0 if overall == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
