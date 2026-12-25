from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from scaffold.coordinator.f17_http import F17Gates
from scaffold.coordinator.routes_play import build_router
from scaffold.coordinator.server import create_app
from scaffold.play.engine import GAMES, GOOD_RUNS, MAX_LEVEL, NEEDS, PLAIN, PlayStore

USER, HIVE = {"X-HG-Token": "play-user-token"}, {"X-HG-Token": "play-hive-token"}


@pytest.fixture
def store(tmp_path):
    return PlayStore(tmp_path / "play.sqlite")


def run(s, n, who="ian", game="lanterns", level=1, tried=10, correct=10, **kw):
    return s.record(who, run_id=f"r{n}", game=game, level=level, tried=tried, correct=correct, **kw)


def test_catalog_uses_known_needs():
    assert len(GAMES) == 18 and all(set(g["needs"]) <= set(NEEDS) for g in GAMES.values())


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
    assert p["best"] == [{"game": "lanterns", "name": "Lantern Crossing", "level": 1, "seconds_per_piece": 3.0}]
    assert p["skills"] == [{"skill": "planning", "xp": 30, "runs": 4, "seconds": 81.0, "level": 1}]


def test_ruled_out_games_stay_away_and_work_is_always_possible(store):
    assert store.set_avoid("ian", ["Hand-eye coordination"]) == ["hand_eye"]
    ids = {g["id"] for g in store.choose("ian")}
    assert "lanterns" in ids and not ids & {"hero-city", "nitro-fuel", "coach-jump", "misinformation"}
    store.set_avoid("ian", list(NEEDS))
    assert store.choose("ian") and [g["id"] for g in store.choose("ian", work="sort-pictures")] == ["picture-sort", PLAIN["id"]]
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


def test_the_same_run_id_in_two_games_is_two_runs(store):
    run(store, 1)
    assert run(store, 1, game="stem", correct=5) == {"saved": True, "skill": "maths", "xp": 5, "level": 1, "opened": None}
    again = run(store, 1, game="stem", correct=5)
    assert again["saved"] is False and again["xp"] == 5


def test_good_runs_at_the_same_moment_open_a_level_once(store):
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(lambda n: run(store, n), range(16)))
    assert [g["opened"] for g in got if g["opened"]] == [2] and store.progress("ian")["xp"] == 160


BODY = {"run_id": "r1", "game": "lanterns", "level": 1, "tried": 10, "correct": 9, "seconds": 42}
CALLS = [("GET", "/api/play", None), ("GET", "/api/play/for/sort", None), ("POST", "/api/play/run", BODY),
         ("PUT", "/api/play/avoid", {"avoid": ["speed"]}), ("DELETE", "/api/play", None)]


@pytest.fixture
def c(tmp_path):
    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>main</title>", "utf-8")
    app = create_app(tmp_path / "state", token=USER["X-HG-Token"], hive_token=HIVE["X-HG-Token"],
                     boot_token="play-boot", html_path=html, use_dbos=False)
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        yield client


def ok(answer):
    assert answer.status_code < 300, answer.text
    return answer.json()


def me(c):
    return ok(c.get("/api/play", headers=USER))["profile"]


def test_a_page_of_somebody_else_cannot_save(c):
    for method, path, body in CALLS[2:4]:
        assert c.request(method, path, json={**body, "profile": "p_other"}, headers=USER).status_code == 409
        assert c.request(method, path, json=body, headers=USER).status_code == 400
    mine = ok(c.get("/api/play", headers=USER))
    assert mine["xp"] == 0 and mine["avoid"] == []


def test_routes(c):
    BODY = {**globals()["BODY"], "profile": me(c)}
    for method, path, body in CALLS:
        assert c.request(method, path, json=body).status_code in (401, 403)
        assert c.request(method, path, json=body, headers=HIVE).status_code == 403
    assert ok(c.post("/api/play/run", json=BODY, headers=USER))["xp"] == 9
    for bad in ({**BODY, "tokens": 5}, {**BODY, "run_id": "r2", "level": 5}, {"game": "lanterns"}):
        assert c.post("/api/play/run", json=bad, headers=USER).status_code == 400
    assert c.put("/api/play/avoid", json={"avoid": ["frogs"], "profile": BODY["profile"]}, headers=USER).status_code == 400
    assert ok(c.put("/api/play/avoid", json={"avoid": ["hand-eye"], "profile": BODY["profile"]}, headers=USER)) == {"avoid": ["hand_eye"]}
    mine = ok(c.get("/api/play", headers=USER))
    assert mine["xp"] == 9 and "hero-city" not in {g["id"] for g in mine["games"]}
    assert ok(c.get("/api/play/for/sort", headers=USER)) == {"games": [PLAIN]}
    ok(c.post("/api/stop", headers=USER))
    for method, path, body in CALLS[2:]:
        assert c.request(method, path, json=body, headers=USER).status_code == 423
    assert ok(c.get("/api/play", headers=USER))["xp"] == 9


def test_guests_and_other_people_see_nothing_of_it(c):
    ok(c.post("/api/play/run", json={**BODY, "profile": me(c)}, headers=USER))
    first = ok(c.get("/api/profiles", headers=USER))
    ok(c.post("/api/profiles/guest/enter", json={}, headers=USER))
    for method, path, body in CALLS:
        assert c.request(method, path, json=body, headers=USER).status_code == 403
    ok(c.post("/api/profiles/guest/exit", json={}, headers=USER))
    new = ok(c.post("/api/profiles", json={"name": "Second"}, headers=USER))
    pid = (new.get("profile") or new)["id"]
    ok(c.post("/api/profiles/switch", json={"profile_id": pid}, headers=USER))
    assert ok(c.get("/api/play", headers=USER))["xp"] == 0
    ok(c.delete("/api/play", headers=USER))
    old = next(p["id"] for p in first["profiles"] if p["id"] != pid)
    ok(c.post("/api/profiles/switch", json={"profile_id": old}, headers=USER))
    assert ok(c.get("/api/play", headers=USER))["xp"] == 9
    ok(c.delete("/api/play", headers=USER))
    assert ok(c.get("/api/play", headers=USER))["xp"] == 0


def _small_app(tmp_path, **more):
    gates, state = F17Gates(), {"id": "p_1", "stopped": False}
    ctx = {"check_origin": lambda r: None, "check_token": lambda r: None, "require_user_actor": lambda r, why: None,
           "is_guest": lambda: False, "is_stopped": lambda: state["stopped"], "active_profile_id": lambda: state["id"],
           "f17_gates": gates, "state_root": tmp_path, **more}
    app = FastAPI()
    app.include_router(build_router(ctx))
    return TestClient(app), gates, state


@pytest.mark.parametrize("method,path,sent", [("POST", "/api/play/run", BODY), ("PUT", "/api/play/avoid", {"avoid": ["speed"]})])
@pytest.mark.parametrize("change,status", [("profile", 409), ("stop", 423)])
def test_a_change_while_the_body_arrives_saves_nothing(tmp_path, change, status, method, path, sent):
    client, gates, state = _small_app(tmp_path)

    def body():
        if change == "stop":
            state["stopped"] = True
        else:
            gates.profile_changing("switch")
        yield json.dumps({**sent, "profile": "p_1"}).encode()

    assert client.request(method, path, content=body()).status_code == status
    mine = PlayStore(tmp_path / "play.sqlite").progress("p_1")
    assert mine["xp"] == 0 and mine["avoid"] == []


def test_a_profile_change_just_before_the_commit_saves_nothing(tmp_path, monkeypatch):
    client, gates, _ = _small_app(tmp_path)
    real = PlayStore._open

    def switch_now(c, profile, skill):  # called inside the open transaction
        gates.profile_changing("switch")
        return real(c, profile, skill)

    monkeypatch.setattr(PlayStore, "_open", staticmethod(switch_now))
    assert client.post("/api/play/run", json={**BODY, "profile": "p_1"}).status_code == 409
    monkeypatch.undo()
    assert PlayStore(tmp_path / "play.sqlite").progress("p_1")["xp"] == 0


def test_a_reader_waiting_for_the_guard_does_not_block_a_save(store):
    @contextmanager
    def guard():
        run(store, 1)  # somebody else commits while this reader is only now getting the guard
        yield

    assert store.progress("ian", guard=guard())["xp"] == 0
    assert store.progress("ian")["xp"] == 10


@pytest.mark.parametrize("nobody", ["", "__guest__", None])
def test_without_a_person_nothing_is_kept(tmp_path, nobody):
    client, _, state = _small_app(tmp_path)
    state["id"] = nobody
    for method, path, body in CALLS:
        assert client.request(method, path, json=body).status_code == 403


def test_a_broken_store_is_503(tmp_path):
    (tmp_path / "play.sqlite").write_bytes(b"not a database" * 100)
    client, _, _ = _small_app(tmp_path)
    assert client.get("/api/play").status_code == 503


def test_world_pieces_idempotent_monotonic_and_guarded(store, c, tmp_path):
    # Idempotent sequential and concurrent recording: same artifact_id creates exactly 1 permanent piece.
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(
            lambda _: store.record_finished_work("ian", artifact_id="art-001", piece_kind="lantern", work_kind="doc"),
            range(12),
        ))
    assert sum(1 for r in got if r["created"]) == 1
    assert all(r["total_pieces"] == 1 for r in got)
    second = store.record_finished_work("ian", artifact_id="art-002", piece_kind="bench", work_kind="code")
    assert second["created"] is True and second["total_pieces"] == 2

    # Weak runs / failing never remove world pieces.
    run(store, "weak-after", correct=0)
    prog = store.progress("ian")
    assert [p["artifact_id"] for p in prog["world_pieces"]] == ["art-001", "art-002"]

    with pytest.raises(ValueError, match="piece_kind"):
        store.record_finished_work("ian", artifact_id="art-bad", piece_kind="trophy")

    # HTTP route guards: HIVE 403, guest 403, STOP 423, wrong profile 409, forbidden gamified fields 400.
    prof = me(c)
    piece_body = {"artifact_id": "art-http-1", "piece_kind": "arch", "work_kind": "build", "profile": prof}
    assert c.post("/api/play/work-piece", json=piece_body).status_code in (401, 403)
    assert c.post("/api/play/work-piece", json=piece_body, headers=HIVE).status_code == 403
    assert c.post("/api/play/work-piece", json={**piece_body, "profile": "p_other"}, headers=USER).status_code == 409
    for bad_key in ("multiplier", "interrupted", "credits", "tokens", "streak"):
        assert c.post("/api/play/work-piece", json={**piece_body, bad_key: 1}, headers=USER).status_code == 400
    assert c.post("/api/play/work-piece", json={**piece_body, "piece_kind": "coin"}, headers=USER).status_code == 400

    first = ok(c.post("/api/play/work-piece", json=piece_body, headers=USER))
    dup = ok(c.post("/api/play/work-piece", json=piece_body, headers=USER))
    assert first["created"] is True and dup["created"] is False and dup["total_pieces"] == 1
    assert len(ok(c.get("/api/play", headers=USER))["world_pieces"]) == 1

    # Guest mode cannot read or write.
    ok(c.post("/api/profiles/guest/enter", json={}, headers=USER))
    assert c.post("/api/play/work-piece", json=piece_body, headers=USER).status_code == 403
    ok(c.post("/api/profiles/guest/exit", json={}, headers=USER))

    # STOP latch returns 423.
    ok(c.post("/api/stop", headers=USER))
    assert c.post("/api/play/work-piece", json=piece_body, headers=USER).status_code == 423
    ok(c.post("/api/system/clear-stop", headers=USER))

    # Profile switch mid-body saves nothing (409).
    client, gates, _ = _small_app(tmp_path)
    def switching_body():
        gates.profile_changing("switch")
        yield json.dumps({"artifact_id": "art-mid", "piece_kind": "stone", "profile": "p_1"}).encode()
    assert client.post("/api/play/work-piece", content=switching_body()).status_code == 409
    assert PlayStore(tmp_path / "play.sqlite").progress("p_1")["world_pieces"] == []

    # DELETE /api/play forgets only the active profile's world pieces.
    ok(c.delete("/api/play", headers=USER))
    assert ok(c.get("/api/play", headers=USER))["world_pieces"] == []


def test_focus_sessions_plain_history_idempotent_and_guarded(store, c, tmp_path):
    # Concurrent recording of the same session_id saves exactly once and preserves the first entry.
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(
            lambda _: store.record_focus_session(
                "ian",
                session_id="fs-dup",
                session_date="2026-12-20",
                elapsed_seconds=900,
                label="Morning writing",
            ),
            range(12),
        ))
    assert sum(1 for r in got if r["saved"]) == 1
    assert all(r["total_sessions"] == 1 for r in got)
    dup_diff = store.record_focus_session(
        "ian",
        session_id="fs-dup",
        session_date="2026-12-21",
        elapsed_seconds=2700,
        label="Overwrite attempt",
    )
    assert dup_diff["saved"] is False
    assert dup_diff["session"]["session_date"] == "2026-12-20"
    assert dup_diff["session"]["elapsed_seconds"] == 900.0
    assert dup_diff["session"]["label"] == "Morning writing"

    # Newest date first, isolated per profile, plain elapsed history with zero extra fields.
    store.record_focus_session("ian", session_id="fs-new", session_date="2026-12-25", elapsed_seconds=2700.5, label="  Design  ")
    store.record_focus_session("other", session_id="fs-other", session_date="2026-12-25", elapsed_seconds=5400)
    sessions = store.progress("ian")["focus_sessions"]
    assert [s["session_id"] for s in sessions] == ["fs-new", "fs-dup"]
    assert sessions[0]["label"] == "Design"
    assert set(sessions[0].keys()) == {"session_id", "session_date", "elapsed_seconds", "label", "recorded_at"}
    assert [s["session_id"] for s in store.progress("other")["focus_sessions"]] == ["fs-other"]

    # Malformed inputs rejected.
    bad_cases = [
        {"session_id": "bad id"},
        {"session_id": ""},
        {"session_date": "2026-02-30"},
        {"session_date": "2026-12-25T10:00:00"},
        {"session_date": "1999-12-31"},
        {"session_date": "9999-12-31"},
        {"session_date": 20261225},
        {"elapsed_seconds": True},
        {"elapsed_seconds": False},
        {"elapsed_seconds": 0},
        {"elapsed_seconds": -5},
        {"elapsed_seconds": float("nan")},
        {"elapsed_seconds": float("inf")},
        {"elapsed_seconds": 10**400},
        {"elapsed_seconds": 86401},
        {"elapsed_seconds": "900"},
        {"label": "line1\nline2"},
        {"label": "bad\x00char"},
        {"label": "bad\x85c1"},
        {"label": "bad\x9bcsi"},
        {"label": "bad\u2028ls"},
        {"label": "bad\u2029ps"},
        {"label": "bad\u202ebidi"},
        {"label": "bad\u034fcgj"},
        {"label": "x" * 121},
        {"label": 123},
        {"label": "bad\ud800"},
    ]
    for bad in bad_cases:
        kw = {"session_id": "fs-bad", "session_date": "2026-12-25", "elapsed_seconds": 900, **bad}
        with pytest.raises(ValueError):
            store.record_focus_session("ian", **kw)
    # Normal Unicode text stays accepted.
    assert store.record_focus_session("ian", session_id="fs-uni", session_date="2026-12-25", elapsed_seconds=60, label="Élodie — 日本語")["saved"] is True

    # HTTP route guards and Cache-Control: no-store.
    get_res = c.get("/api/play", headers=USER)
    assert get_res.status_code == 200 and "no-store" in get_res.headers.get("cache-control", "")
    prof = get_res.json()["profile"]
    fs_body = {"session_id": "fs-http-1", "session_date": "2026-12-25", "elapsed_seconds": 2700, "label": "Deep work", "profile": prof}
    r_unauth = c.post("/api/play/focus-session", json=fs_body)
    assert r_unauth.status_code in (401, 403) and "no-store" in r_unauth.headers.get("cache-control", "")
    r_hive = c.post("/api/play/focus-session", json=fs_body, headers=HIVE)
    assert r_hive.status_code == 403 and "no-store" in r_hive.headers.get("cache-control", "")
    r_prof = c.post("/api/play/focus-session", json={**fs_body, "profile": "p_other"}, headers=USER)
    assert r_prof.status_code == 409 and "no-store" in r_prof.headers.get("cache-control", "")
    for bad_key in ("goal", "streak", "tier", "target_minutes", "multiplier", "interrupted", "credits", "tokens"):
        r_bad = c.post("/api/play/focus-session", json={**fs_body, bad_key: 1}, headers=USER)
        assert r_bad.status_code == 400 and "no-store" in r_bad.headers.get("cache-control", "")
    r_date = c.post("/api/play/focus-session", json={**fs_body, "session_date": "2026-02-30"}, headers=USER)
    assert r_date.status_code == 400 and "no-store" in r_date.headers.get("cache-control", "")
    r_big = c.post("/api/play/focus-session", json={**fs_body, "label": "a" * 5000}, headers=USER)
    assert r_big.status_code == 413 and "no-store" in r_big.headers.get("cache-control", "")
    r_405 = c.put("/api/play/focus-session", headers=USER)
    assert r_405.status_code == 405 and "no-store" in r_405.headers.get("cache-control", "")

    first = c.post("/api/play/focus-session", json=fs_body, headers=USER)
    assert first.status_code == 200 and first.json()["saved"] is True
    assert "no-store" in first.headers.get("cache-control", "")
    dup = ok(c.post("/api/play/focus-session", json=fs_body, headers=USER))
    assert dup["saved"] is False and dup["total_sessions"] == 1
    assert len(ok(c.get("/api/play", headers=USER))["focus_sessions"]) == 1

    # Guest mode cannot read or write.
    ok(c.post("/api/profiles/guest/enter", json={}, headers=USER))
    r_guest = c.post("/api/play/focus-session", json=fs_body, headers=USER)
    assert r_guest.status_code == 403 and "no-store" in r_guest.headers.get("cache-control", "")
    ok(c.post("/api/profiles/guest/exit", json={}, headers=USER))

    # STOP latch returns 423.
    ok(c.post("/api/stop", headers=USER))
    r_stop = c.post("/api/play/focus-session", json=fs_body, headers=USER)
    assert r_stop.status_code == 423 and "no-store" in r_stop.headers.get("cache-control", "")
    ok(c.post("/api/system/clear-stop", headers=USER))

    # Profile switch mid-body saves nothing (409).
    client, gates, _ = _small_app(tmp_path)
    def switching_body():
        gates.profile_changing("switch")
        yield json.dumps({"session_id": "fs-mid", "session_date": "2026-12-25", "elapsed_seconds": 900, "profile": "p_1"}).encode()
    assert client.post("/api/play/focus-session", content=switching_body()).status_code == 409
    assert PlayStore(tmp_path / "play.sqlite").progress("p_1")["focus_sessions"] == []

    # DELETE /api/play forgets only the active profile's focus_sessions.
    store.record_focus_session("p_keep", session_id="fs-keep", session_date="2026-12-25", elapsed_seconds=900)
    ok(c.delete("/api/play", headers=USER))
    assert ok(c.get("/api/play", headers=USER))["focus_sessions"] == []
    assert [s["session_id"] for s in store.progress("p_keep")["focus_sessions"]] == ["fs-keep"]
