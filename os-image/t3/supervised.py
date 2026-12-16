"""Seed supervised threads once. Refuse unsafe or ambiguous existing state."""
import json
from pathlib import Path
import sys


def seed(base):
    directory = base / "userdata"
    target = directory / "settings.json"
    if target.resolve() != target:
        raise ValueError("indirect settings")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not target.exists():
        with target.open("x") as f:
            json.dump({"defaultRuntimeMode": "approval-required"}, f)
    if target.stat().st_nlink != 1 or json.loads(target.read_bytes()).get("defaultRuntimeMode") != "approval-required":
        raise ValueError("supervised mode required")


if __name__ == "__main__":
    seed(Path(sys.argv[1]))
