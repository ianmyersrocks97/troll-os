"""Owner -> approved job -> HIVE -> private briefing through the actual coordinator."""
import threading
import sqlite3
import time
from contextlib import closing

import pytest

from scaffold.coordinator.hive_workers import KEEP, PREFIX, record_failure
from scaffold.coordinator.test_intent_jobs import _start, _wait
from scaffold.coordinator.test_routes_comp import USER, HIVE, isolated_model_choice  # noqa: F401
from scaffold.coordinator.test_self_tune_coordinator import start  # noqa: F401
from scaffold.creative import rose_studio
from scaffold.learning import hive_cycle, self_tune

URL = "/api/self-tune/hive"


def test_review_clock_reason(start):
    with start() as c:
        act(c, "enable")
        act(c, "run")
        tuner = c.app.state.tuner
        workers = c.app.state.hive_workers
        assert c.post("/api/self-tune/pause", headers=USER).is_success
        assert "resume self tuning" in read(c)["message"]
        assert c.post("/api/self-tune/resume", headers=USER).is_success
        workers.last_beat = time.monotonic() - 240
        assert "restart" in read(c)["message"].lower()
        # close wakes the loop. Hold its lock so it cannot reacquire the lease before we read.
        with tuner._lock:
            tuner.close()
            workers.last_beat = time.monotonic()
            assert "clock" in read(c)["message"].lower()


def test_a_long_pause_is_not_a_dead_clock(start, monkeypatch):
    beats = []
    monkeypatch.setattr(self_tune.SelfTuner, "run", lambda self, stop, extra, **kw: beats.append(extra))
    with start() as c:
        act(c, "enable")
        act(c, "run")
        assert c.post("/api/self-tune/pause", headers=USER).is_success
        c.app.state.hive_workers.last_beat = time.monotonic() - 240
        beats[0](2)   # one real quiet beat, still paused
        assert c.post("/api/self-tune/resume", headers=USER).is_success
        assert "restart" not in read(c)["message"].lower()


def test_review_bad_json_isolated(start):
    with start() as c:
        workers = c.app.state.hive_workers
        act(c, "enable")
        act(c, "run")
        with closing(workers.tasks()) as ts:
            ts.store.db.execute("INSERT INTO kv(key,value) VALUES(?,?)", (PREFIX + "unrelated", "{"))
        workers.tick()
        assert read(c)["last_run"]
        with closing(workers.tasks()) as ts:
            assert not ts.store.get(PREFIX + "unrelated")


def test_review_transaction_rollback_is_never_silent(start, monkeypatch):
    with start() as c:
        workers = c.app.state.hive_workers
        act(c, "enable")
        _, pid = workers.profile()
        with closing(workers.tasks()) as ts:
            def disk_full(*args):
                ts.store.db.rollback()
                raise sqlite3.OperationalError("disk full")
            ts.store.db.execute("BEGIN IMMEDIATE")
            monkeypatch.setattr(ts.store, "set", disk_full)
            with pytest.raises(sqlite3.OperationalError):
                record_failure(ts.store, pid, "rose", "error")


def test_review_hardware_stop_allows_only_disable_and_forget(start, tmp_path, monkeypatch):
    from scaffold.coordinator import native_stop
    with start() as c:
        act(c, "enable")
        marker = tmp_path / "STOP"
        marker.write_bytes(b"")
        monkeypatch.setattr(native_stop, "marker_for", lambda root: marker)
        assert not act(c, "disable")["enabled"]
        assert not act(c, "clear")["pending"]
        for action in ("enable", "run"):
            assert c.post(URL + "/" + action, headers=USER, json=epoch(c)).status_code == 423
        assert marker.exists()


def test_review_job_category_and_real_text_action(start, monkeypatch):
    from scaffold.capabilities.core import RecoveryRequired
    from scaffold.coordinator import genie_actions

    def fault(*args, **kwargs):
        raise RecoveryRequired("never recorded")

    with start() as c:
        act(c, "enable")
        monkeypatch.setattr(rose_studio, "create", fault)
        assert _wait(c, _start(c))["task"]["state"] == "failed"
        monkeypatch.setattr(genie_actions, "_desk", fault)
        assert _wait(c, _start(c, "Summarize this note: Water the plants."))["task"]["state"] == "failed"
        workers = c.app.state.hive_workers
        _, pid = workers.profile()
        with closing(workers.tasks()) as ts:
            facts = ts.store.get(PREFIX + pid)["facts"]
            assert [f[1:] for f in facts] == [["rose", "cleanup"], ["summarize_note", "cleanup"]]


def read(c):
    response = c.get(URL, headers=USER)
    assert response.status_code == 200, response.text
    assert "no-store" in response.headers["cache-control"]
    return response.json()


def epoch(c):
    gate = c.app.state.f17_gates
    return {"profile_generation": gate.profile_gen, "stop_generation": gate.stop_gen}


def act(c, verb):
    read(c)
    response = c.post(URL + "/" + verb, headers=USER, json=epoch(c))
    assert response.status_code == 200, response.text
    return response.json()


def test_real_job_failure_to_private_briefing_and_restart(start, monkeypatch):
    def fail(*args, **kwargs):
        raise ValueError("secret fixture words")
    monkeypatch.setattr(rose_studio, "create", fail)
    with start() as c:
        assert not read(c)["enabled"]
        assert _wait(c, _start(c))["task"]["state"] == "failed"
        assert act(c, "enable")["pending"] == 0
        for count in (21, 22):
            assert _wait(c, _start(c, f"Make a blue 3D rose with {count} petals"))["task"]["state"] == "failed"
        assert read(c)["pending"] == 2
    with start() as c:
        workers = c.app.state.hive_workers
        c.app.state.tuner.tick()
        monkeypatch.setattr(self_tune, "why_wait", lambda voice: "OBS is open")
        workers.tick()
        assert "OBS" in read(c)["message"]
        monkeypatch.setattr(self_tune, "why_wait", lambda voice: None)
        workers.tick()
        result = read(c)
        assert result["processed"] == 2 and result["pending"] == 0, result
        assert len(result["drafts"]) == 1 and "rose" in result["drafts"][0]
        assert "secret" not in str(result) and "petals" not in str(result)
        workers.tick()
        assert read(c)["last_run"] == result["last_run"]
        act(c, "disable")
        assert c.post(URL + "/run", headers=USER, json=epoch(c)).status_code == 409
        assert not act(c, "clear")["drafts"]
    with start() as c:
        assert not read(c)["enabled"] and not read(c)["last_run"]


def test_local_unreadable_photo_reaches_hive_without_a_model(start):
    with start() as c:
        act(c, "enable")
        for _ in range(2):
            plan = c.post("/api/comp/intent/compose", headers=USER, json={
                "text": "Resize this photo to 40 by 32",
                "input_files": [{"name": "broken.png", "b64": "bm90IGFuIGltYWdl"}],
            })
            assert plan.is_success, plan.text
            data = plan.json()
            assert data["model_calls"] == 0
            receipt = c.post("/api/comp/intent/confirm", headers=USER, json={
                "proposal_id": data["t2_proposal"]["id"], "plan_sha256": data["plan_sha256"],
                "input_modality": "keyboard",
            })
            assert receipt.is_success, receipt.text
            url = "/api/comp/intent/jobs/" + receipt.json()["task_id"]
            deadline = time.monotonic() + 120  # cold image decoders on the shared build drive
            while (task := c.get(url, headers=USER).json()["task"])["state"] in ("queued", "running"):
                assert time.monotonic() < deadline, task
                time.sleep(.25)
            assert task["state"] == "failed", task
        assert read(c)["pending"] == 2
        c.app.state.hive_workers.tick()
        result = read(c)
        assert "HIVE-242" in result["drafts"][0], result
        assert "another copy" in result["drafts"][0], result
        assert "broken.png" not in str(result)


def test_existing_background_clock_picks_up_work_without_manual_tick(start, monkeypatch):
    monkeypatch.setitem(self_tune.SelfTuner.run.__kwdefaults__, "first", .2)
    monkeypatch.setitem(self_tune.SelfTuner.run.__kwdefaults__, "every", .3)
    with start() as c:
        workers = c.app.state.hive_workers
        act(c, "enable")
        _, pid = workers.profile()
        with closing(workers.tasks()) as ts:
            for _ in range(2):
                record_failure(ts.store, pid, "rose", "blocked")
        deadline = time.monotonic() + 90
        while not (result := read(c))["last_run"]:
            assert time.monotonic() < deadline, result
            time.sleep(.25)
        assert result["processed"] == 2 and len(result["drafts"]) == 1


def test_damaged_hive_row_does_not_undo_real_terminal_transition(start, monkeypatch):
    def fail(*args, **kwargs):
        raise ValueError("local failure")

    monkeypatch.setattr(rose_studio, "create", fail)
    with start() as c:
        workers = c.app.state.hive_workers
        _, pid = workers.profile()
        with closing(workers.tasks()) as ts:
            ts.store.set(PREFIX + pid, {"enabled": True, "facts": "bad state"})
        assert _wait(c, _start(c))["task"]["state"] == "failed"
        assert not read(c)["enabled"]


def test_profile_change_cannot_redirect_a_control(start):
    with start() as c:
        act(c, "enable")
        before = epoch(c)
        for kind in ("adult", "child"):
            created = c.post("/api/profiles", headers=USER, json={"kind": kind, "name": kind})
            pid = created.json()["profile"]["id"]
            assert c.post("/api/profiles/switch", headers=USER, json={"profile_id": pid}).is_success
            if kind == "adult":
                assert c.post(URL + "/enable", headers=USER, json=before).status_code == 409
                assert not read(c)["enabled"]
            else:
                assert c.get(URL, headers=USER).status_code == 403
                assert c.post(URL + "/enable", headers=USER, json=epoch(c)).status_code == 403


def test_scope_and_permissions(start):
    with start() as c:
        for headers in ({}, HIVE):
            assert c.get(URL, headers=headers).status_code in (401, 403)
            assert c.post(URL + "/enable", headers=headers, json={}).status_code in (401, 403)
        assert c.post(URL + "/enable", headers=USER, json={"goal": "never"}).status_code == 400
        assert c.post(URL + "/other", headers=USER, json={}).status_code == 404
        assert c.post("/api/profiles/guest/enter", headers=USER, json={}).is_success
        assert c.get(URL, headers=USER).status_code == 403
        assert c.post(URL + "/enable", headers=USER, json={}).status_code == 403


@pytest.mark.parametrize("interrupt", ["disable", "clear", "stop"])
def test_no_late_result_or_duplicate_after_interruption(start, monkeypatch, interrupt):
    entered, release = threading.Event(), threading.Event()
    calls = []

    def slow(facts, waiting):
        calls.append(facts)
        entered.set()
        assert release.wait(20)
        return {"processed": 1, "drafts": ["stale"], "briefing": "stale"}

    monkeypatch.setattr(hive_cycle, "run_cycle", slow)
    with start() as c:
        workers = c.app.state.hive_workers
        act(c, "enable")
        act(c, "run")
        worker = threading.Thread(target=workers.tick)
        worker.start()
        try:
            assert entered.wait(15)
            workers.tick()
            if interrupt == "stop":
                assert c.post("/api/stop", headers=USER, json={}).is_success
                assert c.post(URL + "/run", headers=USER, json=epoch(c)).status_code == 423
            else:
                act(c, interrupt)
        finally:
            release.set()
            worker.join(20)
        assert len(calls) == 1 and not worker.is_alive()
        assert not read(c)["last_run"]


def test_bounded_retention_and_retry(start, monkeypatch):
    with start() as c:
        c.app.state.tuner.tick()
        workers = c.app.state.hive_workers
        act(c, "enable")
        _, pid = workers.profile()
        with closing(workers.tasks()) as ts:
            for i in range(132):
                record_failure(ts.store, pid, "rose", "error")
            record_failure(ts.store, pid, "private/path", "blocked")
            record_failure(ts.store, pid, "rose", "private words")
            row = ts.store.get(PREFIX + pid)
            assert len(row["facts"]) == 128
            row["facts"][0][0] = time.time() - KEEP - 10
            ts.store.set(PREFIX + pid, row)
        assert read(c)["pending"] == 127
        attempts = []

        def fault(facts, waiting):
            attempts.append(1)
            raise RuntimeError("never show this")

        monkeypatch.setattr(hive_cycle, "run_cycle", fault)
        workers.tick()
        workers.tick()
        assert len(attempts) == 1 and "retry" in read(c)["message"]
        assert "never show" not in str(read(c))
        assert act(c, "clear")["pending"] == 0
