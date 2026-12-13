#!/usr/bin/env python3
"""S0-08 minimal work-order runner: one git worktree per work order, builder then a verifier
from a different model family, one receipt. Replaces a runner service; Vibe Kanban is an
optional viewer on top, not a dependency.

  python run_workorder.py --repo C:/hive-work/cmp --workorder workorders/S0-04.md --lane BUILD --dry-run
  python run_workorder.py --repo ... --workorder ... --lane BUILD              # really runs the CLIs

Never touches the main checkout: all writes happen in <repo>/../hive-worktrees/<work_id>.
Never merges. Merge happens only after a PASS receipt, by a human or a later work order.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

try:
    import yaml  # PyYAML
except ImportError:  # pragma: no cover
    sys.exit("pip install pyyaml")

HERE = Path(__file__).resolve().parent


def sh(argv, cwd=None, timeout=None, stdin_text=None):
    return subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout, errors="replace",
                          input=stdin_text)


def fill(cmd, **kw):
    return [part.format(**kw) for part in cmd]


def work_id_of(path: Path) -> str:
    m = re.search(r"^work_id:\s*(\S+)", path.read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else path.stem


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--workorder", required=True)
    ap.add_argument("--lane", required=True)
    ap.add_argument("--lanes", default=str(HERE / "lanes.yaml"))
    ap.add_argument("--receipts", default="receipts")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    cfg = yaml.safe_load(open(a.lanes, encoding="utf-8"))
    lane = cfg["lanes"][a.lane]
    b, v = cfg["executors"][lane["builder"]], cfg["executors"][lane["verifier"]]
    if b["family"] == v["family"]:
        sys.exit(f"refusing: builder and verifier are both {b['family']}")
    repo = Path(a.repo).resolve()
    wo = Path(a.workorder).resolve()
    wid = work_id_of(wo)
    wt = repo.parent / "hive-worktrees" / wid
    branch = f"wo/{wid}"
    limits = cfg["limits"]

    head = sh(["git", "-C", str(repo), "rev-parse", "HEAD"]).stdout.strip() or None
    if not wt.exists():
        r = sh(["git", "-C", str(repo), "worktree", "add", "-b", branch, str(wt), "HEAD"])
        if r.returncode:
            sys.exit(f"worktree add failed: {r.stderr.strip()}")
    prompt = wt / ".hive" / f"{wid}.prompt.md"
    prompt.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(wo, prompt)

    steps, status, t0 = [], "NOT_RUN", time.time()
    for role, ex in (("builder", b), ("verifier", v)):
        argv = fill(ex["cmd"], prompt_file=str(prompt), worktree=str(wt))
        if a.dry_run:
            steps.append({"role": role, "family": ex["family"], "class": ex["class"], "argv": argv, "exit": None})
            continue
        try:
            r = sh(argv, cwd=wt, timeout=limits["wall_clock_max_min"] * 60,
                   stdin_text=prompt.read_text(encoding="utf-8") if ex.get("stdin") else None)
            steps.append({"role": role, "family": ex["family"], "class": ex["class"], "argv": argv,
                          "exit": r.returncode, "stdout_tail": r.stdout[-2000:]})
        except subprocess.TimeoutExpired:
            steps.append({"role": role, "argv": argv, "exit": None, "error": "wall_clock_max reached"})
            status = "BLOCKED"
            break
    if not a.dry_run and status != "BLOCKED":
        # The verifier's exit code is not a verdict (AGENTS.md): the verifier must write
        # .hive/<work_id>.verdict.json with {"status": "PASS"|"FAIL", "evidence": [...]}.
        vf = wt / ".hive" / f"{wid}.verdict.json"
        status = json.loads(vf.read_text())["status"] if vf.exists() else "FAIL"

    changed = sh(["git", "-C", str(wt), "status", "--porcelain"]).stdout.splitlines()
    receipt = {
        "work_id": wid, "lane": a.lane, "status": status,
        "executor": {"builder": lane["builder"], "verifier": lane["verifier"]},
        "source_commit": head, "worktree": str(wt), "branch": branch,
        "changed_paths": [ln[3:] for ln in changed if not ln[3:].startswith(".hive/")],
        "steps": steps, "dry_run": a.dry_run,
        "usage": {"input_tokens": None, "output_tokens": None, "paid_usd": 0,
                  "wall_minutes": round((time.time() - t0) / 60, 2)},
        "unknowns": ["token usage: read from the CLIs' OpenTelemetry export (S0-07)"],
        "written_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    out = Path(a.receipts) / f"{wid}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(f"{status} -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
