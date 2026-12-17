"""Refresh the disposable CPU smoke and both native vocabulary observations."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ops import g1_worker as worker, g1_worker_completion as cpu, g1_journey as journey


def collect():
    now = datetime.now(timezone.utc)
    files = ("ops/g1_worker.cs", "ops/g1_worker.py", "ops/g1_worker_completion.cs",
             "ops/g1_worker_completion.py", "tools/windows_isolation.py")
    pins = {p:worker.source_hash(ROOT / p) for p in files}
    ev = dict(activation=False, disposition="EXTEND", status="SYNTHETIC_AND_FRAMED_VOCABULARY_ONLY",
              sha256_lf=pins, synthetic=worker.check(), utc=now.isoformat(), vocab={})
    for name in cpu.ZERO:
        obs = cpu.probe(name, now.date())
        ids = obs.pop("input_ids")
        ev["vocab"][name] = dict(obs, input_count=len(ids), input_sha256=sha256(journey.encode(ids)).hexdigest())
    worker.require(pins == {p:worker.source_hash(ROOT / p) for p in files}, "worker files changed during test")
    return ev


if __name__ == "__main__":
    data = collect()
    for name, value in (("smoke",data["synthetic"]), ("framed",data)):
        path = ROOT / "ops" / ("g1_worker_" + name + ".json")
        worker.require(path.resolve() == path, "indirect output")
        path.write_bytes((json.dumps(value, sort_keys=True, indent=2)+"\n").encode("ascii"))
        print(path.name, worker.source_hash(path))
