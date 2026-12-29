"""The Windows transfer helper never imports or loads an owner's real weights."""
import hashlib
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tools import troll_model_kit as kit
from scaffold.local_models import creator_tools, trials


def test_exact_models():
    pins = kit.groups(json.loads((ROOT / "pins.yaml").read_bytes()))
    assert [r["sha256"] for r in pins["chat"]] == [trials.NANBEIGE]
    assert {tuple(r["sha256"] for r in pins[k]) for k in ("qwen", "gemma4", "gemma26")} == set(creator_tools.PAIRS.values())
    assert {pins[k][0]["sha256"] for k in ("juggernaut", "sdxl")} == set(creator_tools.ART.values())


def test_transfer_and_refusal(tmp_path):
    f = tmp_path / "model.gguf"
    f.write_bytes(b"good")
    item = (f, 4, hashlib.sha256(b"good").hexdigest())
    out = tmp_path / "out"
    kit.copy_kit([item], out)
    assert (out / f.name).read_bytes() == b"good"
    with pytest.raises(ValueError, match="new folder"):
        kit.copy_kit([item], out)
    f.write_bytes(b"evil")
    with pytest.raises(ValueError, match="verification"):
        kit.copy_kit([item], tmp_path / "bad")
    assert not (tmp_path / "bad" / f.name).exists()
