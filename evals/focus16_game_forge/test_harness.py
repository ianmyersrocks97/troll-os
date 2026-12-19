"""Focus 16 eval harness self-test (dev + holdout + fail-closed HIVE_HOLDOUT_DIR + 0% dummy solver)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import gamecheck
import task


def test_focus16_eval_harness_and_fail_closed_holdout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HIVE_HOLDOUT_DIR", raising=False)
    dev_cases = task.load_cases("dev")
    holdout_cases = task.load_cases("holdout")
    assert len(dev_cases) >= 12
    assert len(holdout_cases) >= 6

    for case in dev_cases + holdout_cases:
        actual = gamecheck.run_case(case)
        ok, reason = gamecheck.check_completion(case, json.dumps(actual))
        assert ok, f"{case['id']} failed: {reason}"
        dummy_ok, _ = gamecheck.check_completion(case, json.dumps({"ok": "dummy"}))
        assert not dummy_ok, f"{case['id']} unexpectedly accepted dummy output"

    # Fail closed on missing or whitespace-only HIVE_HOLDOUT_DIR
    monkeypatch.setenv("HIVE_HOLDOUT_DIR", str(tmp_path / "absent"))
    with pytest.raises(FileNotFoundError):
        task.load_cases("holdout")

    monkeypatch.setenv("HIVE_HOLDOUT_DIR", "   ")
    with pytest.raises(ValueError):
        task.load_cases("holdout")

    # External holdout takes precedence when present
    ext_dir = tmp_path / "ext" / "focus16_game_forge"
    ext_dir.mkdir(parents=True, exist_ok=True)
    ext_case = {"id": "ext-1", "kind": "media_3d_pin", "expected": {"ok": True, "pin_ok": True}}
    (ext_dir / "holdout.jsonl").write_text(json.dumps(ext_case) + "\n", encoding="utf-8")
    monkeypatch.setenv("HIVE_HOLDOUT_DIR", str(tmp_path / "ext"))
    loaded = task.load_cases("holdout")
    assert len(loaded) == 1 and loaded[0]["id"] == "ext-1"
