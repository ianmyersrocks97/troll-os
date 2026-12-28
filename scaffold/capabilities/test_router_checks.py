"""HIVE-711..715: Ian's written checks, bad inputs, tampered results and plain words."""
import random

import pytest

from .core import Blocked
from .execution import execute
from .operations import get_tool, unavailable
from .test_planning import BAD, solve, spoken, tamper_is_caught


def test_711_a_project_never_sits_on_both_sides(tmp_path):
    orders = [{"id": f"w{n}", "project": f"p{n % 4}"} for n in range(20)]
    data = {"orders": orders, "folds": 4}
    out = solve(711, tmp_path, data, "folds.json")
    project = {o["id"]: o["project"] for o in orders}
    for fold in out["folds"]:
        assert not {project[i] for i in fold["train"]} & {project[i] for i in fold["validate"]}
    tamper_is_caught(711, tmp_path, data, "folds.json",
                     lambda o: o["folds"][0]["train"].append(o["folds"][0]["validate"][0]))
    router = tmp_path / "router"  # learned_router examples name the project source_group
    router.mkdir()
    examples = [{"example_id": f"e{n}", "source_group": f"g{n % 2}"} for n in range(6)]
    assert len(solve(711, router, {"examples": examples, "folds": 2}, "folds.json")["folds"]) == 2
    with pytest.raises(Blocked, match="Too little history"):
        execute(get_tool("HIVE-711"), {"orders": orders, "folds": 5}, router)


def test_712_training_is_always_earlier_with_the_gap(tmp_path):
    data = {"outcomes": [{"id": f"o{n}", "at": n // 2} for n in range(24)], "splits": 3, "gap": 2}
    out = solve(712, tmp_path, data, "replay.json")
    at = {r["id"]: r["at"] for r in data["outcomes"]}
    for period in out["periods"]:
        assert max(at[i] for i in period["train"]) < min(at[i] for i in period["evaluate"])
    tamper_is_caught(712, tmp_path, data, "replay.json",
                     lambda o: o["periods"][0]["train"].append(o["periods"][-1]["evaluate"][-1]))


def test_713_shows_twenty_points_and_the_sample_size(tmp_path):
    data = {"predictions": [{"probability": .9, "success": n < 70} for n in range(100)]}
    (band,) = solve(713, tmp_path, data, "reliability.json")["bands"]
    assert band["samples"] == 100 and band["gap_points"] == pytest.approx(20)
    tamper_is_caught(713, tmp_path, data, "reliability.json", lambda o: o["bands"][0].update(gap_points=0))


def test_714_costlier_wrong_answers_raise_the_cutoff(tmp_path):
    rows = [{"score": n / 10, "correct": n in (2, 3, 4, 6, 7, 8, 9)} for n in range(10)]
    test = [{"score": .1, "correct": False}, {"score": .9, "correct": True}]
    cutoffs = []
    for name, wrong in (("cheap", 1), ("dear", 10)):
        folder = tmp_path / name
        folder.mkdir()
        data = {"validation": rows, "test": test, "wrong_cost": wrong, "escalate_cost": 1}
        out = solve(714, folder, data, "cutoff.json")
        cutoffs.append(out["cutoff"])
        assert out["untouched"] == {"cost": 1, "wrong_local": 0, "handed_off": 1, "samples": 2}
    assert cutoffs == [.2, .6]
    tamper_is_caught(714, folder, data, "cutoff.json", lambda o: o.update(cutoff=.2))


def test_715_planted_signal_outranks_noise_and_twins_are_flagged(tmp_path):
    noise = random.Random(3)
    rows = [{"signal": n % 2 + noise.random() * .2, "noise": noise.random(), "label": "y" if n % 2 else "n"}
            for n in range(120)]
    for row in rows:
        row["twin"] = row["signal"] * 2
    data = {"train": rows[:80], "test": rows[80:]}
    out = solve(715, tmp_path, data, "features.json")
    lost = {r["feature"]: r["accuracy_lost"] for r in out["ranked"]}
    assert min(lost["signal"], lost["twin"]) > lost["noise"] + .1
    assert out["correlated"] == [["signal", "twin", 1.0]] and out["warning"]
    tamper_is_caught(715, tmp_path, data, "features.json", lambda o: o.update(held_out_accuracy=.5))


@pytest.mark.parametrize("number,damaged,empty", [
    (711, {"folds": 2, "orders": [{"id": "a"}, {"id": "b"}]}, {"orders": []}),
    (712, {"outcomes": [{"id": "a", "at": "noon"}]}, {"outcomes": []}),
    (713, {"predictions": [{"probability": 2, "success": True}] * 3}, {"predictions": []}),
    (714, {"wrong_cost": 1, "escalate_cost": 1, "validation": [{"score": .5, "correct": "yes"}] * 12},
     {"wrong_cost": 1, "escalate_cost": 1, "validation": []}),
    (715, {"train": [{"a": "x", "label": "y"}] * 12, "test": [{"a": 1, "label": "y"}] * 12}, {"train": [], "test": []}),
])
def test_damaged_and_empty_inputs_are_refused(tmp_path, number, damaged, empty):
    for data in (damaged, empty, {}):
        with pytest.raises(BAD):
            execute(get_tool(f"HIVE-{number}"), data, tmp_path)


@pytest.mark.parametrize("number,words", [
    (711, "Split these work orders by project from this JSON"),
    (712, "Replay these outcomes forward in time from this JSON"),
    (713, "Check how reliable the router confidence is from this JSON"),
    (714, "Choose the escalation cutoff from this JSON"),
    (715, "Check which router features matter from this JSON"),
])
def test_plain_words_run_through_the_coordinator(tmp_path, number, words):
    tool = get_tool(f"HIVE-{number}")
    assert unavailable(tool) is None
    spoken(tmp_path, number, words, [tmp_path / tool.example(tmp_path)["source"]])
