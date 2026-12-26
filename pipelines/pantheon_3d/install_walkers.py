"""Put gods the hive made into the World Tree as walkers, after somebody has looked at them: the lean pack only, no seat, no role.

  python install_walkers.py GODS_FOLDER NAME...     (GODS_FOLDER/NAME is the --folder that name was made in)
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

WORLD = Path(__file__).resolve().parents[2] / "client/src/world/sandbox"


def main(folder, *names):
    path = WORLD / "walker-lock.json"
    lock = json.loads(path.read_text("utf8"))
    (WORLD / "walkers").mkdir(exist_ok=True)
    for name in names:
        job, file = Path(folder) / name / "steps/n5_pack/job", f"{name}-lean.glb"
        pin = json.loads((job / "pins.json").read_text("utf8"))[file]
        if hashlib.sha256((job / file).read_bytes()).hexdigest() != pin["sha256"]:
            sys.exit(f"{file} is not the file that was checked")
        shutil.copyfile(job / file, WORLD / "walkers" / file)
        lock["packs"][file] = pin
    lock["packs"] = dict(sorted(lock["packs"].items()))
    path.write_bytes((json.dumps(lock, indent=1) + "\n").encode())


if __name__ == "__main__":
    main(*sys.argv[1:])
