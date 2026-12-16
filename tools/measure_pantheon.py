"""Observe only the descendants of two synthetic journey tests. No model or GPU probes."""
from pathlib import Path
import json
import tempfile
import subprocess
import sys
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]
PYTHON = Path("C:/Users/ianmy/AppData/Local/Programs/Python/Python311/python.exe")


def measure(script, args):
    if any((ROOT / p).exists() for p in ("STOP", "ledger/overseer/STOP", "profile/STOP", "profile/state/STOP")):
        raise RuntimeError("STOP")
    began = time.monotonic()
    log = tempfile.TemporaryFile()
    proc = subprocess.Popen([PYTHON, "-IB", ROOT/"scaffold/workspace"/script, *args],
                            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log,
                            stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
    parent = psutil.Process(proc.pid)
    peak = samples = 0
    while proc.poll() is None:
        try:
            processes = [parent, *parent.children(recursive=True)]
        except psutil.NoSuchProcess:
            break
        total = 0
        for process in processes:
            try:
                total += process.memory_info().rss
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        peak = max(peak, total)
        samples += 1
        time.sleep(.05)
    proc.wait(timeout=30)
    log.seek(0)
    data = log.read().decode(errors="replace")
    log.close()
    if proc.returncode:
        raise RuntimeError(data[-500:])
    if script == "test_poseidon.py":
        result = json.loads(next(line for line in data.splitlines() if line.startswith("{")))
        details = dict(job=result["batch"]["job"], commit_count=sum(r["ok"] for r in result["batch"]["results"]),
                       stop_ms=result["first"]["stop_ms"], test_ms=result["total_ms"])
    else:
        if "PASS W28 controls" not in data:
            raise RuntimeError("incomplete Notes test")
        details = dict(log=data.splitlines())
    return dict(script=script, args=args, elapsed_seconds=time.monotonic()-began,
                process_tree_rss_peak_bytes=peak, samples=samples, details=details,
                vram_peak_bytes=None, vram_note="No per-process GPU counters available in this harness")


if __name__ == "__main__":
    if not sys.flags.isolated or sys.flags.optimize or not sys.dont_write_bytecode:
        raise RuntimeError("Use pinned Python -IB")
    result = dict(scope="Windows fixture processes including child tools. RSS sampled every 50 ms plus enumeration, "
                        "shared memory may be counted more than once and short peaks missed. Not a hardware ceiling.",
                  forge=measure("test_poseidon.py", ["TestForge.test_restart"]),
                  notes=measure("test_notes_panel.py", []))
    print(json.dumps(result, indent=2))
