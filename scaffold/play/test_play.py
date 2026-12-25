from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from scaffold.coordinator.server import create_app
from scaffold.play.engine import GAMES, GOOD_RUNS, MAX_LEVEL, NEEDS, PLAIN, PlayStore

USER, HIVE = {"X-HG-Token": "play-user-token"}, {"X-HG-Token": "play-hive-token"}


@pytest.fixture
def store(tmp_path):
    return PlayStore(tmp_path / "play.sqlite")


def run(s, n, who="ian", game="lanterns", level=1, tried=10, correct=10, **kw):
    return s.record(who, run_id=f"r{n}", game=game, level=level, tried=tried, correct=correct, **kw)


def test_catalog_uses_known_needs():
    assert len(GAMES) == 11 and all(set(g["needs"]) <= set(NEEDS) for g in GAMES.values())


def test_a_level_opens_by_progress_and_weak_runs_cost_nothing(store):
    for n in range(20):
        assert run(store, f"weak{n}", correct=3)["opened"] is None
    for n in range(GOOD_RUNS - 1):
        assert run(store, n)["opened"] is None
    with pytest.raises(ValueError, match="not open yet"):
        run(store, "early", level=2)
    assert run(store, "last", correct=8)["opened"] == 2
    assert run(store, "bad", level=2, correct=0)["level"] == 2
    # Easy runs do not open level 3.
    for n in range(10):
        assert run(store, f"easy{n}")["level"] == 2


def test_the_top_level_is_the_end(store):
    for level in range(1, MAX_LEVEL + 1):
        for n in range(GOOD_RUNS):
            last = run(store, f"{level}-{n}", level=level)
    assert last == {"saved": True, "skill": "planning", "xp": 10 * MAX_LEVEL, "level": MAX_LEVEL, "opened": None}


def test_a_resent_run_counts_once_even_at_the_same_moment(store):
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(lambda _: run(store, "same"), range(16)))
    assert sum(g["saved"] for g in got) == 1
    assert store.progress("ian")["xp"] == 10


def test_times_are_the_persons_own(store):
    run(store, 1, seconds=50)
    run(store, 2, seconds=30)
    run(store, 3, seconds=1, correct=0)  # rushing through it wrong is no best time
    run(store, 4)                        # a time is never required
    run(store, 1, who="somebody", seconds=5)
    p = store.progress("ian")
    assert p["best"] == [{"game": "lanterns", "level": 1, "seconds_per_piece": 3.0}]
    assert p["skills"] == [{"skill": "planning", "xp": 30, "runs": 4, "seconds": 81.0, "level": 1}]


def test_ruled_out_games_stay_away_and_work_is_always_possible(store):
    assert store.set_avoid("ian", ["Hand-eye coordination"]) == ["hand_eye"]
    ids = {g["id"] for g in store.choose("ian")}
    assert "lanterns" in ids and not ids & {"hero-city", "nitro-fuel", "coach-jump", "misinformation"}
    store.set_avoid("ian", list(NEEDS))
    assert store.choose("ian") and store.choose("ian", work="sort")[-1] == PLAIN
    assert "hero-city" in {g["id"] for g in store.choose("somebody")}
    with pytest.raises(ValueError, match="choose from"):
        store.set_avoid("ian", ["frogs"])
    assert len(store.progress("ian")["avoid"]) == len(NEEDS)  # a refused change leaves the old list


@pytest.mark.parametrize("bad", [
    {"run_id": "C:\\Users\\x"}, {"run_id": ""}, {"game": "nope"}, {"game": []}, {"level": 0}, {"level": True}, {"tried": 0},
    {"tried": 10**9}, {"correct": 11}, {"correct": -1}, {"correct": 1.5}, {"seconds": 0}, {"seconds": float("nan")},
    {"seconds": float("inf")}, {"seconds": "5"},
])
def test_malformed_runs_are_refused(store, bad):
    with pytest.raises(ValueError):
        store.record("ian", **{"run_id": "r", "game": "lanterns", "level": 1, "tried": 10, "correct": 5, **bad})
    assert store.progress("ian")["xp"] == 0


def test_forget_is_only_for_oneself_and_history_survives_a_restart(store):
    run(store, 1)
    run(store, 1, who="somebody")
    store.forget("ian")
    again = PlayStore(store.path)
    assert again.progress("ian")["skills"] == [] and again.progress("somebody")["xp"] == 10


def test_routes(tmp_path):
    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>main</title>", "utf-8")
    app = create_app(tmp_path / "state", token=USER["X-HG-Token"], hive_token=HIVE["X-HG-Token"],
                     boot_token="play-boot", html_path=html, use_dbos=False)
    body = {"run_id": "r1", "game": "lanterns", "level": 1, "tried": 10, "correct": 9, "seconds": 42}
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        assert c.get("/api/play").status_code in (401, 403)
        assert c.get("/api/play", headers=HIVE).status_code == 403
        assert c.post("/api/play/run", json=body, headers=HIVE).status_code == 403
        assert c.post("/api/play/run", json=body, headers=USER).json()["xp"] == 9
        assert c.post("/api/play/run", json={**body, "tokens": 5}, headers=USER).status_code == 400
        assert c.post("/api/play/run", json={**body, "run_id": "r2", "level": 5}, headers=USER).status_code == 400
        assert c.put("/api/play/avoid", json={"avoid": ["hand-eye"]}, headers=USER).json() == {"avoid": ["hand_eye"]}
        mine = c.get("/api/play", headers=USER).json()
        assert mine["xp"] == 9 and "hero-city" not in {g["id"] for g in mine["games"]}
        assert c.get("/api/play/for/sort", headers=USER).json() == {"games": [PLAIN]}
        assert c.post("/api/stop", headers=USER).status_code == 200
        assert c.post("/api/play/run", json={**body, "run_id": "r3"}, headers=USER).status_code == 423
        assert c.delete("/api/play", headers=USER).status_code == 423
        assert c.get("/api/play", headers=USER).json()["xp"] == 9
