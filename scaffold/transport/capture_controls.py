"""Capture REC-01 builder evidence; reads source artifacts, writes candidate only."""
import datetime
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import time
import unittest

import test_exec_core

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "evidence" / "rec-01"
BASE = "014a471467df6818e80a35755efd91778ab55b12"


def write(name, obj):
    (OUT / name).write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")


def digest(path):
    content = path.read_bytes()
    return {"path": str(path), "bytes": len(content),
            "sha256": hashlib.sha256(content).hexdigest()}


def main():
    if Path.cwd().resolve() != ROOT:
        raise SystemExit("Run from the explicit candidate directory")
    OUT.mkdir(parents=True, exist_ok=True)
    git_commands = [["git", "rev-parse", "--show-toplevel"],
                    ["git", "branch", "--show-current"], ["git", "rev-parse", "HEAD"]]
    commands, values = [], []
    for argv in git_commands:
        p = subprocess.run(argv, cwd=ROOT, capture_output=True, timeout=5, text=True)
        commands.append({"argv": argv, "cwd": str(ROOT), "exit_code": p.returncode})
        if p.returncode:
            raise SystemExit("candidate_preflight_failed")
        values.append(p.stdout.strip())
    if Path(values[0]).resolve() != ROOT or values[1:] != ["continuation/20261212", BASE]:
        raise SystemExit("candidate_identity_mismatch")
    started = time.monotonic()
    suite = unittest.defaultTestLoader.loadTestsFromModule(test_exec_core)
    log = io.StringIO()
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    elapsed = time.monotonic() - started
    status = "PASS" if result.wasSuccessful() else "FAIL"
    write("controls.json", {"status": status, "scope": "synthetic protocol controls only",
                           "tests_run": result.testsRun,
                           "failure_ids": [case.id() for case, _ in result.failures],
                           "error_ids": [case.id() for case, _ in result.errors],
                           "skipped": len(result.skipped), "wall_seconds": elapsed,
                           "live_engine": "NOT_RUN", "inspect_repair_acceptance": "NOT_RUN"})
    (OUT / "controls.log").write_text(log.getvalue()[:131072], encoding="utf-8")
    command = [sys.executable, "-B", "scaffold/transport/capture_controls.py"]
    commands.append({"argv": command, "cwd": str(ROOT), "exit_code": 0 if result.wasSuccessful() else 1,
                     "scope": "synthetic socketpair controls; no engine endpoint"})
    write("commands.json", {"commands": commands,
                            "earlier_builder_checks": [
                                {"argv": ["D:/Plans/hexGenieOS/runtime/python/python.exe", "-B", "scaffold/transport/test_exec_core.py"],
                                 "exit_code": 1, "result": "incorrect executable path; nothing ran"},
                                {"argv": ["D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe", "-B", "scaffold/transport/test_exec_core.py"],
                                 "exit_code": 1, "result": "initial test run: 13 tests, 24 failures, 6 errors; bytearray HTTP header keys were unhashable"},
                                {"argv": ["D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe", "-B", "scaffold/transport/test_exec_core.py"],
                                 "exit_code": 0, "result": "after bytes conversion: 13 tests PASS"}]})
    source = Path("D:/Plans/hexGenieOS")
    inspect_dir = source / "runtime/python/Lib/site-packages/inspect_ai/util/_sandbox"
    paths = [source / "evidence/repair-vm-diagnosis/diagnosis.json",
             source / "evidence/repair-vm-diagnosis/probe.py",
             inspect_dir / "docker/docker.py", inspect_dir / "docker/compose.py",
             inspect_dir / "registry.py", inspect_dir / "environment.py",
             source / "runtime/python/Lib/site-packages/inspect_ai-0.3.297.dist-info/METADATA",
             source / "runtime/python/pyvenv.cfg", ROOT / "pins.yaml"]
    write("source-artifacts.json", {"access": "read-only", "artifacts": [digest(p) for p in paths]})
    write("receipt.json", {"work_id": "HX-S0-04", "recovery_id": "REC-01", "lane": "BUILD",
                           "executor": {"builder": "codex", "verifier": None, "class": "A"},
                           "disposition": "EXTEND", "status": "BLOCKED", "source_commit": BASE,
                           "branch": values[1], "candidate": str(ROOT),
                           "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                           "controls_status": status, "tests_run": result.testsRun,
                           "python": sys.version, "runtime_path": sys.executable,
                           "inspect_log": None, "routes_used": [],
                           "changed_paths": ["scaffold/transport/", "docs/REPAIR_TRANSPORT.md", "evidence/rec-01/"],
                           "independent_review": "BLOCKED", "live_engine_controls": "NOT_RUN",
                           "inspect_repair_acceptance": "NOT_RUN", "design_attempts": 1,
                           "usage": {"input_tokens": None, "output_tokens": None, "paid_usd": None,
                                     "paid_api_usd": 0, "provider_calls": 0, "local_inference_calls": 0,
                                     "gpu_minutes": 0, "wall_minutes": None},
                           "unknowns": ["Class A subscription tokens and total wall time not metered in this lane",
                                        "paid_usd null: subscription, not metered per call",
                                        "verifier null: Claude quota-blocked; no substitute PASS",
                                        "inspect_log null: actual Inspect acceptance NOT_RUN"],
                           "blocker": "different-family PASS review; reviewed connector/provider integration; live controls; real Inspect acceptance",
                           "next_action": "Review exact manifest without live activation; use review_packet.md"})
    artifacts = sorted((ROOT / "scaffold/transport").glob("*.py"))
    artifacts += [ROOT / "docs/REPAIR_TRANSPORT.md"]
    artifacts += sorted(p for p in OUT.iterdir() if p.is_file() and p.name != "manifest.json")
    entries = []
    for p in artifacts:
        entry = digest(p)
        entry["path"] = p.relative_to(ROOT).as_posix()
        entries.append(entry)
    write("manifest.json", {"algorithm": "SHA-256", "base": BASE,
                            "scope": "owned REC-01 candidate files; excludes this self-referential manifest",
                            "artifacts": entries})
    print(json.dumps({"status": "BLOCKED", "synthetic_controls": status, "tests_run": result.testsRun,
                      "manifest_sha256": digest(OUT / "manifest.json")["sha256"]}))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
