"""Internal fixed-argv entry point for the owned W28 DBOS worker."""
from pathlib import Path
import sys

if __name__ == "__main__":
    try:
        if (len(sys.argv) != 2 or not sys.flags.isolated or not sys.dont_write_bytecode
                or Path(__file__).resolve() != Path("D:/hive-work/genesis-1217/ops/typed_genie/worker.py")):
            raise ValueError("worker denied")
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from ops.typed_genie.host import connect
        owner = connect(sys.argv[1], worker=True)
        for job in owner.journey.ids():
            owner.record(job)
        owner.w28.worker(owner.journey, owner.active)
    except Exception as exc:
        print("Worker stopped", type(exc).__name__, file=sys.stderr)
        if type(exc) is ValueError and str(exc) == "insufficient CPU, RAM or disk headroom":
            raise SystemExit(75) from None
        raise SystemExit(1) from None
