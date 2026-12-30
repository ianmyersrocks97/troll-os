"""Self-tuning through the real coordinator: real jobs, real queue, real recorder rows, temporary stores."""
import contextlib
import threading
import time
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scaffold.coordinator.server import create_app
from scaffold.coordinator.task_store import TaskStore
from scaffold.coordinator.test_intent_jobs import _plan
from scaffold.coordinator.test_routes_comp import HIVE, USER, isolated_model_choice  # noqa: F401 - a fixture
from scaffold.creative import rose_studio
from scaffold.learning import flight_recorder, self_tune
from scaffold.learning.self_tune import CUTOFF, JOB_ORDER
from scaffold.v4_runtime.router import DirectRouter


@pytest.fixture
def start(tmp_path, monkeypatch, isolated_model_choice):  # noqa: F811
    monkeypatch.setenv("HIVE_FLIGHT_ROOT", str(tmp_path / "flight"))
    monkeypatch.setattr(self_tune, "why_wait", lambda voice: None)
    monkeypatch.setitem(self_tune.SelfTuner.run.__kwdefaults__, "first", 1e6)   # the tests beat by hand
    monkeypatch.setitem(self_tune.SelfTuner.run.__kwdefaults__, "every", 1e6)
    monkeypatch.setattr(DirectRouter, "_post_once",   # no model and no graphics card
                        lambda self, url, body: {"choices": [{"message": {"content": "The fern."}}]})
    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>comp</title>", encoding="utf-8")

    @contextlib.contextmanager
    def run():
        app = create_app(tmp_path / "state", token=USER["X-HG-Token"], hive_token=HIVE["X-HG-Token"],
                         html_path=html, use_dbos=False)
        with TestClient(app, base_url="http://127.0.0.1:8765") as c:
            c.state_dir = tmp_path / "state"
            yield c
    return run


def say(c, text):
    r = c.post("/api/voice/command", headers=USER, json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()["spoken_summary"]


def status(c):
    r = c.get("/api/self-tune/status", headers=USER)
    assert r.status_code == 200, r.text
    return r.json()


def rush(c, turn):
    """Eight approved jobs while both workers are held: three slow ones first, then five quick ones."""
    slow, quick = "Make a blue 3D rose with 21 petals", "Summarize this note: Water the plants number "
    plans = [_plan(c, slow if i < 3 else quick + f"{turn} {i}.") for i in range(8)]
    gate, jobs = threading.Event(), c.app.state.intent_jobs
    held = [jobs.pool.submit(gate.wait, 60) for _ in range(2)]
    try:
        ids = []
        for plan in plans:
            r = c.post("/api/comp/intent/confirm", headers=USER, json=plan)
            assert r.status_code == 200, r.text
            ids.append(r.json()["task_id"])
    finally:
        gate.set()
    for f in held:
        f.result(60)
    deadline = time.monotonic() + 240   # this disk is shared with other builds
    for tid in ids:
        while (state := c.get("/api/comp/intent/jobs/" + tid, headers=USER).json()["task"]["state"]) in ("queued", "running"):
            assert time.monotonic() < deadline
            time.sleep(.05)
        assert state == "done"
    assert flight_recorder.flush(60)


@pytest.fixture
def slow_roses(monkeypatch):
    def create(name, params, out, stop):
        time.sleep(3)
        path = out / "rose.txt"
        path.write_text("rose", encoding="utf-8")
        return path
    monkeypatch.setattr(rose_studio, "create", create)


def test_a_better_order_is_found_kept_shown_and_rolled_back_by_voice(start, slow_roses):
    with start() as c:
        tuner = c.app.state.tuner
        tuner.tick()
        assert say(c, "what have you tuned").endswith("I have not changed anything yet.")
        for turn in range(5):
            rush(c, turn)
        tuner.tick()
        assert tuner.value(JOB_ORDER) == 30, status(c)
        assert next(s for s in status(c)["settings"] if s["key"] == JOB_ORDER)["testing"]
        for turn in range(5, 10):
            rush(c, turn)
        tuner.tick()
        [record] = status(c)["records"]
        assert record["outcome"] == "kept", record
        assert float(record["after"]["average wait"].split()[0]) < float(record["before"]["average wait"].split()[0])
        typed = c.post("/api/comp/intent/plan", headers=USER, json={"text": "What have you tuned?"}).json()
        assert typed["status"] == "needs_input" and "Kept" in typed["why_line"] and typed["model_calls"] == 0
    with start() as c:   # after a restart
        c.app.state.tuner.tick()
        assert c.app.state.tuner.value(JOB_ORDER) == 30
        assert "Rolled back" in say(c, "roll back the last tuning")
        assert c.app.state.tuner.value(JOB_ORDER) == 0
        assert c.app.state.tuner.settle() and status(c)["records"][-1]["outcome"] == "rolled back"


def test_the_owner_controls_it_and_nobody_else(start):
    with start() as c:
        tuner = c.app.state.tuner
        tuner.tick()
        for method, path in (("get", "status"), ("post", "undo"), ("post", "pause"), ("post", "resume"),
                             ("post", "verdict"), ("post", "try")):
            assert c.request(method, "/api/self-tune/" + path, headers=HIVE).status_code == 403, path
        refused = c.post("/api/self-tune/try", headers=USER, json={"setting": "budgets"})
        assert refused.status_code == 403 and "Only you can change it" in refused.text
        assert c.post("/api/self-tune/try", headers=USER, json={"setting": "job order"}).status_code == 200
        done = c.post("/api/self-tune/pause", headers=USER).json()
        assert done["saved"] and "paused" in done["message"]
    with start() as c:
        c.app.state.tuner.tick()
        assert status(c)["paused"] and status(c)["message"] == "Self-tuning is paused."
        assert "on again" in say(c, "resume self tuning")
        assert c.post("/api/profiles/guest/enter", headers=USER, json={}).is_success
        assert c.post("/api/self-tune/undo", headers=USER).status_code == 403


@pytest.mark.parametrize("path,body", [("/api/stop", {}), ("/api/voice/command", {"text": "stop"}),
                                       ("/api/harmonia/override", {"kind": "stop"})])
def test_every_stop_ends_a_test_while_the_loop_is_busy(start, path, body):
    with start() as c:
        tuner = c.app.state.tuner
        tuner.tick()
        tuner._trial = (JOB_ORDER, 30, 7, c.app.state.f17_gates.stop_gen)
        assert tuner.value(JOB_ORDER) == 30
        held, release = threading.Event(), threading.Event()

        def hold():
            with tuner._lock:
                held.set()
                release.wait(60)
        busy = threading.Thread(target=hold)
        busy.start()
        try:
            assert held.wait(10)
            assert c.post(path, headers=USER, json=body).status_code == 200   # would hang if STOP took the loop's lock
            assert tuner.value(JOB_ORDER) == 0 and busy.is_alive()
        finally:
            release.set()
            busy.join()
        assert "waiting because Stop is on" in tuner.tick()


def test_the_router_reads_the_cutoff_live_and_learns_from_verdicts(start):
    with start() as c:
        tuner = c.app.state.tuner
        tuner.tick()
        body = {"text": "Which plant needs the most light?", "confidence": .4, "payload_class": "P0"}
        r = c.post("/api/v4/route", headers=USER, json=body)
        assert r.status_code == 200 and "below_confidence" in r.text, r.text
        assert "Saved" in say(c, "that answer was wrong")
        assert tuner.settle()
        with tuner._open() as (store, _):
            assert store.get("tune/answers") == [{"n": 1, "score": .4, "correct": True}]
        assert tuner.value(CUTOFF) == .6
        tuner._good = {**tuner._good, CUTOFF: (.4, 1)}
        again = c.post("/api/v4/route", headers=USER, json={**body, "text": "Which plant needs shade?"})
        assert "below_confidence" not in again.text


def test_the_learn_button_uses_real_corrections_only(start):
    with start() as c:
        learn = lambda: c.post("/api/learning/optimize", headers=USER, json={}).json()
        nothing = learn()
        assert nothing["ok"] and not nothing["decisions"] and "not corrected anything yet" in nothing["message"]
        dates = [("08/14/2021", "2021-08-14"), ("November 27, 2020", "2020-11-27"), ("09/05/2026", "2026-09-05"),
                 ("February 1, 2019", "2019-02-01"), ("12/30/2023", "2023-12-30"), ("03/02/2022", "2022-03-02"),
                 ("July 4, 2018", "2018-07-04"), ("10/11/2020", "2020-10-11")]
        with closing(TaskStore(c.state_dir)) as ts:
            task = ts.create_task()
            row = lambda i, a, b: {"at": i, "field": "date", "from": a, "to": b}
            task["corrections"] = [row(i, *d) for i, d in enumerate(dates[:3])] + [
                {"at": 9, "field": "size", "from": 1200, "to": 800}]
            ts.store.set("task/" + task["id"], task)
            assert "found 3 of your corrections" in learn()["message"]
            task["corrections"] = [row(i, *d) for i, d in enumerate(dates)]
            ts.store.set("task/" + task["id"], task)
        learned = learn()
        assert learned["domain"] == "date" and "message" not in learned and learned["chain_valid"]
        assert learned["decisions"]["date"]["status"] == "promoted"
    with start() as c:   # the undo still knows what was learned after a restart
        undone = c.post("/api/learning/rollback", headers=USER, json={}).json()
        assert undone["rolled_back"] and undone["domain"] == "date"
        assert undone["incumbent"]["genome"] != learned["incumbent"]["genome"]


def test_the_background_beat_runs_by_itself_and_moves_the_maintenance_clock(start, monkeypatch):
    from scaffold.coordinator import routes_self_tune
    beats = []
    monkeypatch.setitem(self_tune.SelfTuner.run.__kwdefaults__, "first", .1)
    monkeypatch.setitem(self_tune.SelfTuner.run.__kwdefaults__, "every", .1)
    monkeypatch.setattr(routes_self_tune, "HOURLY", 2)
    watch = routes_self_tune.hourly_work
    monkeypatch.setattr(routes_self_tune, "hourly_work", lambda t, busy, watcher, upkeep: watch(
        t, busy, watcher, lambda: beats.append(upkeep())))
    with start() as c:
        deadline = time.monotonic() + 60
        while len(beats) < 2 and time.monotonic() < deadline:
            time.sleep(.05)
        assert [b["tick"] for b in beats[:2]] == [1, 2]
        assert status(c)["message"] == "Self-tuning is watching."
        thread = next(t for t in threading.enumerate() if t.name == "self-tune")
    assert not thread.is_alive()


def test_the_learned_router_only_watches(start):
    from scaffold.coordinator.routes_self_tune import attach_watcher
    from scaffold.v4_governance.episodes_and_reports import EpisodeLogger
    from scaffold.v4_governance.trust_ladder import generate_host_key, load_host_key
    with start() as c:
        key = c.state_dir.parent / "watch.key"
        generate_host_key(key)
        signer = load_host_key(key)
        log = EpisodeLogger(c.state_dir / "watch.sqlite", signer)
        keys = {"episode_signer": signer, "episode_verifier": signer.verifier}
        tuner, router = c.app.state.tuner, DirectRouter(skills={"clock": lambda t: {"t": 1} if t == "clock" else None})
        attach_watcher(tuner, router, log, keys)
        assert router.shadow_artifact is None and "not watching yet" in tuner.shadow_message
        for i in range(120):
            log.log(f"task-{i}", f"area{i % 6}.act", ("reject", "accept", "edit")[i % 3])
        before = router.route("clock", confidence=1.0)
        attach_watcher(tuner, router, log, keys)
        assert router.shadow_artifact is not None and "changes nothing" in tuner.shadow_message
        after = router.route("clock", confidence=1.0)
        assert after["mode"] == before["mode"] and len(router.shadow_log) == 1


def seed(tuner, wait=9.0):
    """Recorded work through the same door the queue uses, enough for the loop to begin a test by itself."""
    for _ in range(self_tune.MIN_JOBS + 5):
        tuner.job_done("demo", 3, tuner.arm(JOB_ORDER), "ok", wait * 1000, 1000)
    assert flight_recorder.flush(60)


def begin(c):
    tuner = c.app.state.tuner
    tuner.tick()
    seed(tuner)
    tuner.tick()
    assert tuner._trial and tuner.value(JOB_ORDER) == 30, tuner.message
    return tuner


def test_a_real_stop_ends_a_real_test_and_none_of_the_waiting_jobs_start(start, monkeypatch):
    ran = []
    monkeypatch.setattr(rose_studio, "create", lambda name, *a: ran.append(name) or pytest.fail("a stopped job ran"))
    with start() as c:
        tuner, jobs, gate = begin(c), c.app.state.intent_jobs, threading.Event()
        held = [jobs.pool.submit(gate.wait, 60) for _ in range(2)]
        try:
            ids = [c.post("/api/comp/intent/confirm", headers=USER,
                          json=_plan(c, "Make a blue 3D rose with 21 petals")).json()["task_id"] for _ in range(3)]
            assert len(jobs._waiting) == 3
            assert c.post("/api/stop", headers=USER, json={}).status_code == 200
            assert tuner.value(JOB_ORDER) == 0
        finally:
            gate.set()
        for f in held:
            f.result(60)
        jobs.pool.submit(lambda: None).result(60)
        deadline = time.monotonic() + 60
        while jobs._cancels:
            assert time.monotonic() < deadline
            time.sleep(.05)
        with closing(TaskStore(c.state_dir)) as ts:
            assert [ts.store.get("task/" + t)["state"] for t in ids] == ["cancelled"] * 3
        assert not ran
        assert "waiting because Stop is on" in tuner.tick()
        [record] = status(c)["records"]
        assert record["outcome"] == "put back" and "pressed Stop" in record["why"]
        with tuner._open() as (store, learner):
            state = store.get("tune/state")
            assert state["trial"] is None and tuner._stored(learner, JOB_ORDER) == 0


def test_a_stop_between_looking_and_starting_still_wins(start):
    with start() as c:
        tuner = c.app.state.tuner
        tuner.tick()
        seed(tuner)
        look = tuner._busy

        def busy_then_stop():
            answer = look()
            assert c.post("/api/stop", headers=USER, json={}).status_code == 200
            return answer
        tuner._busy = busy_then_stop
        tuner.tick()
        assert tuner.value(JOB_ORDER) == 0 and not tuner._running()
        tuner._busy = look
        assert "Stop is on" in tuner.tick()
        with tuner._open() as (store, _):
            assert store.get("tune/state")["trial"] is None


@pytest.mark.parametrize("cut", ["before the latch", "in the drain"])
def test_an_unfinished_stop_keeps_self_tuning_still_after_a_restart(start, monkeypatch, cut):
    from scaffold.harmonia.membrane import Membrane
    from scaffold.v4_governance.safe_mode import SafeModeCoordinator

    def broken(*a, **kw):
        raise OSError("the power went")
    with start() as c:
        begin(c)
        with monkeypatch.context() as m:
            m.setattr(*((Membrane, "override") if cut == "before the latch" else (SafeModeCoordinator, "enter_safe_mode")), broken)
            assert c.post("/api/stop", headers=USER, json={}).status_code == 503
        assert (c.state_dir / "stop_pending.json").exists()
        assert c.app.state.tuner.value(JOB_ORDER) == 0
    with start() as c:   # restart with the stop still unfinished
        tuner = c.app.state.tuner
        for _ in range(2):
            assert "Stop is on" in tuner.tick(), tuner.message
        assert tuner.value(JOB_ORDER) == 0 and not status(c)["settings"][0]["testing"]
        assert c.post("/api/system/clear-stop", headers=USER, json={}).status_code == 200
        assert "testing one change" in tuner.tick()


def test_undo_while_stopped_is_saved_and_survives_a_restart(start):
    with start() as c:
        tuner = begin(c)
        epoch = tuner._trial[2]
        for _ in range(self_tune.MIN_JOBS + 5):   # the new order really is quicker
            tuner.job_done("demo", 3, tuner.arm(JOB_ORDER), "ok", 3000 + 20 * _, 1000)
        assert flight_recorder.flush(60)
        tuner.tick()
        assert tuner.value(JOB_ORDER) == 30 and tuner.next_undo() == {**tuner.next_undo(), "entry": f"kept:{epoch}"}
        assert c.post("/api/stop", headers=USER, json={}).status_code == 200
        done = c.post("/api/self-tune/undo", headers=USER, json={"entry": f"kept:{epoch}"})
        assert done.status_code == 200, done.text
        assert tuner.value(JOB_ORDER) == 0
    with start() as c:
        tuner = c.app.state.tuner
        assert "Stop is on" in tuner.tick()
        assert tuner.value(JOB_ORDER) == 0 and tuner.next_undo() is None
        assert status(c)["records"][-1]["outcome"] == "rolled back"
        with tuner._open() as (store, learner):
            assert tuner._stored(learner, JOB_ORDER) == 0 and not store.get("tune/state")["changes"]


def test_only_the_persons_desktop_says_whether_a_game_is_running(start, monkeypatch):
    from scaffold.v4_governance import vram_broker
    monkeypatch.setattr(vram_broker, "_word", None)
    monkeypatch.setattr(vram_broker.sys, "platform", "linux")
    full = vram_broker.foreground_fullscreen
    with start() as c:
        def tell(headers=USER, **body):
            return c.post("/api/self-tune/screen", headers=headers, json=body).status_code
        now = time.monotonic()
        assert full() is None                                     # nobody said anything: unknown, so tuning waits
        assert tell(HIVE, full=False, at=now) in (401, 403) and tell({}, full=False, at=now) in (401, 403) and full() is None
        for bad in (dict(full=False), dict(full=0, at=now), dict(full="no", at=now), dict(full=False, at=True), dict(full=False, at=now + 60),
                    dict(full=False, at=now - 100), dict(full=False, at=now, title="Private letter")):
            assert tell(**bad) == 400 and full() is None, bad
        assert tell(full=True, at=now) == 200 and full() is True
        assert tell(full=False, at=now - 1) == 400 and full() is True   # a word that was overtaken on its way is refused
        assert tell(full=False, at=now + .001) == 200 and full() is False
        monkeypatch.setattr(vram_broker.time, "monotonic", lambda: now + 80)
        assert full() is None                                     # an old word counts for nothing


def test_no_tuning_and_no_hive_review_on_the_basic_screen(start, monkeypatch):
    """There other programs could press keys. The kernel line says which start this is; the clock goes on, and the reason is told."""
    real = Path.read_text
    for line, want in (("ro quiet troll.graphics=basic nomodeset\n", "Troll OS is on its basic or safe screen"), ("ro quiet\n", None)):
        monkeypatch.setattr(Path, "read_text", lambda p, *a, line=line, **k: line if p.as_posix() == "/proc/cmdline" else real(p, *a, **k))
        with start() as c:
            assert c.app.state.tuner._busy() == want
            hive = c.app.state.hive_workers
            assert hive.busy() == want
            before = hive.last_beat
            hive.beat()
            assert hive.last_beat >= before
