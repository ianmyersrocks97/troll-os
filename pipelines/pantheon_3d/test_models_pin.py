"""generate_gods refuses a changed model file before anything is unloaded; a pack differs in any byte. No graphics card needed."""
import hashlib
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import generate_gods as G  # noqa: E402


def test_a_changed_model_stops_the_job_before_the_card_is_taken(tmp_path, monkeypatch):
    model, data = tmp_path / "m.safetensors", b"weights"
    model.write_bytes(data)
    pin = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    monkeypatch.setattr(G.setup_env, "PINS", {**G.setup_env.PINS, "models": [pin]})
    monkeypatch.setattr(G.setup_env, "target", lambda m: model)
    monkeypatch.setattr(G.lane, "_data_dir", lambda: tmp_path / "data")
    G.verify_models()
    model.write_bytes(b"weightz")               # same size, but later
    os.utime(model, ns=(1, 1))
    # Whatever breaks, nothing here may reach the real card, a model or the coordination log.
    monkeypatch.setattr(G, "take_card", lambda: pytest.fail("the card was taken with a changed model"))
    monkeypatch.setattr(G, "leave_card", lambda: None)
    monkeypatch.setattr(G, "STAGES", dict.fromkeys(G.STAGES, lambda *a: None))
    said = []
    monkeypatch.setattr(G, "say", lambda *a: said.append(a))
    monkeypatch.setattr(sys, "argv", ["generate_gods.py", "mesh", "--god", next(iter(G.GODS))])
    with pytest.raises(G.lane.big_model.Refused):
        G.main()
    assert not said
