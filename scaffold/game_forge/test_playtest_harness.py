"""Unit tests for Focus 16 deterministic seeded playtest harness (HIVE-398)."""
from __future__ import annotations

import copy

import pytest

from scaffold.game_forge.playtest_harness import (
    MAX_REPLAY_STEPS,
    MAX_SEEDS,
    MAX_TICKS_CAP,
    run_playtest,
)
from scaffold.game_forge.project_schema import VALID_GENRES, default_sample_project


def _make_custom_project(level: dict) -> dict:
    project = copy.deepcopy(default_sample_project("platformer"))
    lvl = copy.deepcopy(level)
    if "grid_w" in lvl:
        project["grid_w"] = lvl.pop("grid_w")
    if "grid_h" in lvl:
        project["grid_h"] = lvl.pop("grid_h")
    base_level = copy.deepcopy(project["levels"][0]) if project.get("levels") else {}
    base_level.update(lvl)
    project["levels"] = [base_level]
    return project


def test_determinism_same_seed_matches_exactly() -> None:
    project = default_sample_project("platformer")
    first = run_playtest(project, seed=1337, max_ticks=600, level_index=0)
    second = run_playtest(project, seed=1337, max_ticks=600, level_index=0)

    assert first["ok"] is True
    assert first["capability"] == "HIVE-398"
    assert first["replay_sha256"] == second["replay_sha256"]
    assert first == second


def test_multi_seed_run() -> None:
    project = default_sample_project("platformer")
    seeds = [1, 2, 3, 4, 5]
    result = run_playtest(project, seeds=seeds, max_ticks=600, level_index=0)

    assert result["seeds_run"] == seeds
    assert len(result["runs"]) == len(seeds)
    assert [r["seed"] for r in result["runs"]] == seeds
    assert result["collision_invariants_ok"] is True
    assert result["completion_rate"] > 0.0
    assert result["avg_ticks"] is not None
    assert result["min_moves_to_goal"] == result["shortest_path_len"]
    assert result["par_ratio"] is not None
    assert result["difficulty_band"] in {"trivial", "easy", "balanced", "challenging"}
    for run in result["runs"]:
        assert run["wall_violations"] == 0
        assert run["bounds_violations"] == 0
        assert run["hazard_hits"] == 0
        assert len(run["replay"]) <= MAX_REPLAY_STEPS


@pytest.mark.parametrize("genre", list(VALID_GENRES))
def test_all_default_genres_winnable_and_invariant_safe(genre: str) -> None:
    project = default_sample_project(genre)
    result = run_playtest(project, seeds=[7, 42, 99], max_ticks=600, level_index=0)

    assert result["ok"] is True
    assert result["genre"] == genre
    assert result["reachable"] is True
    assert result["softlock_detected"] is False
    assert result["collision_invariants_ok"] is True
    assert result["completion_rate"] > 0.0
    assert result["difficulty_band"] != "unwinnable"
    assert len(result["replay_sha256"]) == 64


def test_walled_off_goal_is_unwinnable_and_softlocked() -> None:
    level = {
        "id": "walled-goal",
        "grid_w": 6,
        "grid_h": 5,
        "spawn": [0, 2],
        "goal": [5, 2],
        "walls": [[4, 1], [4, 2], [4, 3], [5, 1], [5, 3]],
        "hazards": [],
        "collectibles": [[1, 2]],
        "par_ticks": 10,
    }
    project = _make_custom_project(level)
    result = run_playtest(project, seeds=[11, 22], max_ticks=250, level_index=0)

    assert result["reachable"] is False
    assert result["softlock_detected"] is True
    assert result["shortest_path_len"] is None
    assert result["min_moves_to_goal"] is None
    assert result["avg_ticks"] is None
    assert result["par_ratio"] is None
    assert result["completion_rate"] == 0.0
    assert result["difficulty_band"] == "unwinnable"
    assert result["collision_invariants_ok"] is True
    assert result["collectibles_total"] == 1
    assert result["collectibles_reachable"] == 1
    assert len(result["replay"]) <= MAX_REPLAY_STEPS


def test_unreachable_collectible_detection() -> None:
    level = {
        "id": "sealed-coin",
        "grid_w": 7,
        "grid_h": 5,
        "spawn": [0, 0],
        "goal": [6, 0],
        "walls": [[2, 3], [4, 3], [3, 2], [3, 4]],
        "hazards": [],
        "collectibles": [[1, 0], [3, 3]],
        "par_ticks": 10,
    }
    project = _make_custom_project(level)
    result = run_playtest(project, seed=5, max_ticks=200, level_index=0)

    assert result["reachable"] is True
    assert result["softlock_detected"] is False
    assert result["collectibles_total"] == 2
    assert result["collectibles_reachable"] == 1
    assert result["unreachable_collectibles"] == [[3, 3]]


def test_hazard_avoidance_invariants() -> None:
    level = {
        "id": "hazard-corridor",
        "grid_w": 7,
        "grid_h": 4,
        "spawn": [0, 1],
        "goal": [6, 1],
        "walls": [],
        "hazards": [[2, 1], [3, 1], [4, 1]],
        "collectibles": [],
        "par_ticks": 12,
    }
    project = _make_custom_project(level)
    result = run_playtest(project, seeds=[3, 14, 15, 92], max_ticks=300, level_index=0)

    assert result["reachable"] is True
    assert result["collision_invariants_ok"] is True
    assert result["wall_violations"] == 0
    assert result["bounds_violations"] == 0
    assert result["hazard_hits"] == 0
    assert result["completion_rate"] > 0.0
    hazard_set = {(2, 1), (3, 1), (4, 1)}
    for run in result["runs"]:
        for step in run["replay"]:
            assert tuple(step["pos"]) not in hazard_set


def test_replay_is_bounded_to_max_steps() -> None:
    level = {
        "id": "long-wait",
        "grid_w": 6,
        "grid_h": 5,
        "spawn": [0, 0],
        "goal": [5, 4],
        "walls": [[4, 4], [5, 3]],
        "hazards": [],
        "collectibles": [],
        "par_ticks": 20,
    }
    project = _make_custom_project(level)
    result = run_playtest(project, seed=1, max_ticks=MAX_REPLAY_STEPS + 150, level_index=0)

    assert len(result["replay"]) == MAX_REPLAY_STEPS
    assert result["runs"][0]["replay_truncated"] is True


@pytest.mark.parametrize(
    "kwargs",
    [
        {"seed": True},
        {"seed": False},
        {"seed": -1},
        {"seed": 2**32},
        {"max_ticks": True},
        {"max_ticks": 0},
        {"max_ticks": -5},
        {"max_ticks": MAX_TICKS_CAP + 1},
        {"seeds": []},
        {"seeds": [True]},
        {"seeds": [-1]},
        {"seeds": list(range(MAX_SEEDS + 1))},
        {"level_index": True},
        {"level_index": -1},
        {"level_index": 99},
    ],
)
def test_invalid_parameters_rejected(kwargs: dict) -> None:
    project = default_sample_project("platformer")
    with pytest.raises((ValueError, TypeError)):
        run_playtest(project, **kwargs)
