"""Writes proof/.../tiny-model.json: a hand-made model of a few kilobytes and what a model site would publish about it.

  python -B make_tiny_model.py      (only for the virtual-machine test; it stands in for a real download)
"""
import base64
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from scaffold.scout.test_scout import Site, punctuator  # noqa: E402

files = punctuator()
entry = Site().add("maker/tiny-punctuation", files)
out = HERE / "proof/usr/libexec/hexgenie/test/tiny-model.json"
out.write_text(json.dumps({"entry": entry, "files": {n: base64.b64encode(b).decode() for n, b in files.items()}}, indent=1) + "\n",
               encoding="utf-8", newline="\n")
print(out.stat().st_size, "bytes")
