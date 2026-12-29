"""The files of Trollie's camera page (usr/share/hexgenie/senses), checked against senses/senses.lock.json.

  python3 senses_files.py            # says what is there and checks it
  python3 senses_files.py <folder>   # also writes the folder, for the browser and WSL tests

Nothing is downloaded. HX_SENSES points at one folder with all five MediaPipe files, if they are not where the project keeps them.
"""
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent)]
from common import SCAFFOLD, host_path, need, sha256_bytes

INTO = "usr/share/hexgenie/senses/"
GENESIS = SCAFFOLD / "interface/genesis"
PAGE = {name: HERE / "senses" / name for name in ("index.html", "senses.mjs", "pointer.mjs")}
SHARED = {"input-camera.mjs": GENESIS / "spatial/input-camera.mjs", "gesture.mjs": GENESIS / "arena/gesture.mjs"}
KEPT = [host_path("C:/myr5-work/r119/vendor/mediapipe/0.10.14"), host_path("C:/myr5-work/r119/vendor/mediapipe/0.10.14/wasm"),
        host_path("D:/hive-work/pantheon-faces-env"), GENESIS / "arena"]


def rows():
    out = {INTO + name: (p.read_bytes().replace(b"\r\n", b"\n"), "senses") for name, p in {**PAGE, **SHARED}.items()}
    lock = json.loads((HERE / "senses/senses.lock.json").read_bytes())["files"]
    places = [Path(os.environ["HX_SENSES"])] if os.environ.get("HX_SENSES") else KEPT
    for name, row in lock.items():
        found = next((d / name for d in places if (d / name).is_file()), None)
        need(found, "a tracking file is not on this PC: " + name + " (" + row["from"] + ")")
        raw = found.read_bytes()
        need(sha256_bytes(raw) == row["sha256"], "a tracking file is not the reviewed one: " + str(found))
        out[INTO + name] = (raw, "senses")
    return out


if __name__ == "__main__":
    got = rows()
    for path, (raw, _) in got.items():
        print(len(raw), path)
        if len(sys.argv) > 1:
            to = Path(sys.argv[1]) / path.removeprefix(INTO)
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_bytes(raw)
