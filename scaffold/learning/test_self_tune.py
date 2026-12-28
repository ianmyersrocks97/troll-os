"""Self-tuning: simulated weeks with real recorder rows, real signed chain and real SQLite, in temporary folders."""
import json
import os
import random
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from scaffold.learning import flight_recorder
from scaffold.learning import self_tune as st
from scaffold.learning.self_tune import CUTOFF, JOB_ORDER, SelfTuner


def signer():
    from scaffold.learning.recursive_loop import Signer
    return Signer(seed=b"s" * 32)


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("HIVE_FLIGHT_ROOT", str(tmp_path / "flight"))
    made = []

    class Lab:
        stops = 0
        busy = None
        root = tmp_path / "tune"

        def tuner(self):
            t = SelfTuner(self.root, signer, stop_gen=lambda: self.stops, busy=lambda: self.busy)
            made.append(t)
            return t

        def work(self, t, n=40, *, speed=lambda head_start: 1.0, bad=lambda head_start: 0.0, seed=0):
            """n jobs that waited, recorded exactly the way IntentJobs records them."""
            dice = random.Random(seed)
            for i in range(n):
                kind, usual = (("rose", 20.0), ("film", 60.0))[i % 2]
                now = t.value(JOB_ORDER)
                wait = usual * speed(now) * dice.gauss(1, .15)
                result = "error" if (i // 2 % 10) < bad(now) * 10 else "ok"
                t.job_done(kind, 2 + i // 2 % 2, t.arm(JOB_ORDER), result, wait * 1000, usual * 200)
            assert flight_recorder.flush(60)

        def week(self, t, beats=14, n=60, **how):
            for i in range(beats):
                t.tick()
                self.work(t, n, seed=i, **how)
            t.tick()

        def lock(self):
            db = sqlite3.connect(self.root / "hive.sqlite3", isolation_level=None, check_same_thread=False)
            db.execute("BEGIN EXCLUSIVE")
            return db

    yield Lab()
    for t in made:
        t.close()
    flight_recorder.flush()


def outcomes(t):
    return [r["outcome"] for r in t.status()["records"]]


def begun(lab, **how):
    """A tuner with one test running."""
    t = lab.tuner()
    t.tick()
    lab.work(t, 40, **how)
    t.tick()
    assert t.value(JOB_ORDER) == 30, t.status()
    return t


FASTER = {"speed": lambda head_start: .5 if head_start else 1.0}


# ---- the simulated week
def test_a_real_improvement_is_kept_with_plain_before_and_after_numbers(lab):
    t = begun(lab, **FASTER)
    lab.work(t, 60, seed=1, **FASTER)
    t.tick()
    assert t.value(JOB_ORDER) == 30 and outcomes(t) == ["kept"]
    record = t.status()["records"][0]
    assert float(record["before"]["average wait"].split()[0]) > 1.5 * float(record["after"]["average wait"].split()[0])
    assert "quick jobs may go ahead by up to 30 seconds" in record["changed"] and record["why"]
    again = lab.tuner()
    t.close()
    again.tick()
    assert again.value(JOB_ORDER) == 30   # from the signed chain
    assert "Kept" in again.spoken()


def test_a_tempting_change_that_makes_more_jobs_fail_is_put_back(lab):
    t = begun(lab, **FASTER)
    lab.work(t, 60, seed=1, bad=lambda h: .3 if h else 0, **FASTER)
    t.tick()
    assert t.value(JOB_ORDER) == 0 and outcomes(t) == ["put back"]
    assert "failed or came late" in t.status()["records"][0]["why"]


def test_good_at_first_and_worse_later_is_rolled_back_without_help(lab):
    t = begun(lab, **FASTER)
    lab.work(t, 60, seed=1, **FASTER)
    t.tick()
    assert outcomes(t) == ["kept"]
    lab.work(t, 60, seed=2, speed=lambda h: 1.6 if h else 1)
    t.tick()
    assert outcomes(t)[:2] == ["kept", "rolled back"] and t._good[JOB_ORDER][0] == 0


def test_pure_noise_changes_nothing(lab):
    t = lab.tuner()
    lab.week(t)
    assert "put back" in outcomes(t) and "kept" not in outcomes(t)
    assert t._good[JOB_ORDER][0] == 0


@pytest.mark.parametrize("burst", [0, .5])
def test_noise_is_almost_never_mistaken_for_a_win(burst):
    kept = 0
    for seed in range(400):
        dice, rows = random.Random(seed), []
        for arm in ("old", "new"):
            for i in range(40):
                wait = dice.expovariate(1 / 20) if dice.random() >= burst else dice.expovariate(1 / 90)
                rows.append({"tool": f"job:rose:{2 + i % 2}", "fingerprint": flight_recorder.fingerprint(arm),
                             "result": "ok", "wait_ms": wait * 1000, "run_ms": 1})
        r = st.compare_jobs(rows, "old", "new")
        kept += r["better"] and r["bad_after"] <= r["bad_before"]
    assert kept <= 12   # 3 in 100


def test_different_work_is_never_compared(lab):
    t = begun(lab)
    for i in range(200):   # only a kind of job that was never seen before the change
        t.job_done("music", 2, t.arm(JOB_ORDER), "ok", 10, 10)
    t.tick()
    assert t.value(JOB_ORDER) == 0 and "too little matching work" in t.status()["records"][0]["why"]


def test_too_little_data_changes_nothing_and_says_so(lab):
    t = lab.tuner()
    t.tick()
    lab.work(t, 10)
    t.tick()
    assert t.value(JOB_ORDER) == 0 and not outcomes(t)
    waiting = {s["key"]: s.get("waiting_for") for s in t.status()["settings"]}
    assert waiting[JOB_ORDER] == "Too little to measure: 10 of 20 jobs had to wait. No change."
    assert waiting[CUTOFF].startswith("Too little to measure: 0 of 45")


# ---- crash, restart, two loops, locks, clocks
CRASH = """
import os, sys
sys.path.insert(0, sys.argv[2])
from scaffold.learning.recursive_loop import Signer
from scaffold.learning.self_tune import SelfTuner, JOB_ORDER
from scaffold.learning import flight_recorder
t = SelfTuner(sys.argv[1], lambda: Signer(seed=b"s" * 32), busy=lambda: None)
t.tick()
for i in range(40):
    t.job_done("rose", 2, t.arm(JOB_ORDER), "ok", 20000 + 500 * (i % 5), 1000)
flight_recorder.flush()
t.tick()
print("testing", t.value(JOB_ORDER), flush=True)
os._exit(9)
"""


def test_a_crash_during_a_test_restores_the_last_good_value(lab):
    t = begun(lab, **FASTER)   # first a proven value of 30, so "good" is not simply the default
    lab.work(t, 60, seed=1, **FASTER)
    t.tick()
    t.close()
    run = subprocess.run([sys.executable, "-B", "-c", CRASH, str(lab.root), str(Path(__file__).parents[2])],
                         capture_output=True, text=True, env=os.environ.copy())
    assert run.returncode == 9 and "testing 120" in run.stdout, run.stdout + run.stderr
    after = lab.tuner()
    lab.busy = "you are talking to Troll OS"   # restoring does not wait for a quiet moment
    after.tick()
    assert after.value(JOB_ORDER) == 30 and outcomes(after) == ["kept", "put back"]
    assert "stopped during the test" in after.status()["records"][-1]["why"]


def test_a_power_cut_between_the_sealed_test_and_the_note_leaves_one_valid_value(lab, monkeypatch):
    t = begun(lab, **FASTER)
    lab.work(t, 60, seed=1, **FASTER)
    monkeypatch.setattr(SelfTuner, "_kept", lambda *a: (_ for _ in ()).throw(KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        t.tick()
    monkeypatch.undo()
    monkeypatch.setenv("HIVE_FLIGHT_ROOT", str(lab.root.parent / "flight"))
    t.close()
    after = lab.tuner()
    after.tick()
    assert after.value(JOB_ORDER) == 30 and outcomes(after) == ["kept"]
    assert "Rolled back" in after.roll_back() and after.value(JOB_ORDER) == 0


def test_a_signed_baseline_alone_is_not_taken_for_a_finished_test(lab, monkeypatch):
    """The sealed test signs the starting value first. A crash right after that must not keep the change."""
    t = begun(lab, **FASTER)
    lab.work(t, 60, seed=1, **FASTER)
    learner = st._learning()[3]
    monkeypatch.setattr(learner, "_sign_record", _crash_on_second(learner._sign_record))
    with pytest.raises(KeyboardInterrupt):
        t.tick()
    monkeypatch.undo()
    t.close()
    after = lab.tuner()
    after.tick()
    assert after.value(JOB_ORDER) == 0 and outcomes(after) == ["put back"]


def _crash_on_second(real):
    calls = []

    def sign(*args, **kw):
        calls.append(1)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return real(*args, **kw)
    return sign


def test_a_paused_loop_stays_paused_after_a_restart(lab):
    t = begun(lab)
    assert "paused" in t.pause() and t.value(JOB_ORDER) == 0
    assert t.settle()
    t.close()
    after = lab.tuner()
    for i in range(3):
        after.tick()
        lab.work(after, 60, seed=i)
    assert after.paused and after.value(JOB_ORDER) == 0 and after.message == "Self-tuning is paused."
    after.resume()
    after.tick()
    assert after.value(JOB_ORDER) != 0


def test_two_loops_at_once_leave_one_in_charge(lab):
    first = begun(lab, **FASTER)
    second = lab.tuner()
    second.tick()
    assert "Another running Troll OS" in second.message and second.value(JOB_ORDER) == 0
    assert "nothing I can roll back" in second.roll_back() and not second.settle()
    lab.work(first, 60, seed=1, **FASTER)
    first.tick()
    second.tick()
    assert outcomes(first) == ["kept"] and second.value(JOB_ORDER) == 30
    first.close()
    second.tick()
    assert second.message.startswith("Self-tuning is")   # it takes over when the first one ends


def test_a_locked_database_means_the_good_value_and_no_waiting_for_stop_or_undo(lab):
    t = begun(lab)
    db = lab.lock()
    try:
        t.command("tuning_undo")   # the loop now has something to write
        beat = threading.Thread(target=t.tick)
        beat.start()
        time.sleep(.5)
        assert beat.is_alive()     # it holds its own lock and waits for the database
        began = time.perf_counter()
        lab.stops += 1
        said = [t.command("tuning_undo"), t.command("tuning_pause"), t.command("tuning_status")]
        assert t.value(JOB_ORDER) == 0 and all(said)
        assert time.perf_counter() - began < .1 and beat.is_alive()
        beat.join(30)
        assert t.value(JOB_ORDER) == 0 and "busy" in t.message
    finally:
        db.close()
    assert t.settle()
    assert outcomes(t) == ["put back"] and t.value(JOB_ORDER) == 0 and t.paused


def test_a_database_locked_when_a_test_should_be_kept_keeps_nothing(lab):
    t = begun(lab, **FASTER)
    lab.work(t, 60, seed=1, **FASTER)
    db = lab.lock()
    try:
        t.tick()
        assert t.value(JOB_ORDER) == 0 and "nothing was changed" in t.message
    finally:
        db.close()
    t.tick()
    assert outcomes(t)[0] == "put back" and t._good[JOB_ORDER][0] == 0


@pytest.mark.parametrize("jump", [-40 * 365 * 86400, -3600, 20 * 86400])
def test_a_jumping_clock_changes_no_decision(lab, monkeypatch, jump):
    real = time.time
    t = begun(lab, **FASTER)
    lab.work(t, 10, seed=1, **FASTER)
    monkeypatch.setattr(time, "time", lambda: real() + jump)
    t.tick()
    assert t.value(JOB_ORDER) == 30 and not outcomes(t)   # neither timed out nor decided early
    lab.work(t, 60, seed=2, **FASTER)
    t.tick()
    assert outcomes(t) == ["kept"]


def test_a_clock_years_ahead_empties_the_recorder_and_so_changes_nothing(lab, monkeypatch):
    real = time.time
    t = begun(lab, **FASTER)
    monkeypatch.setattr(time, "time", lambda: real() + 5 * 365 * 86400)
    for i in range(3):   # the recorder drops its old rows, so nothing is left to compare with
        lab.work(t, 60, seed=i, **FASTER)
        t.tick()
    assert outcomes(t) == ["put back"] and t._good[JOB_ORDER][0] == 0


# ---- what may never be tuned
@pytest.mark.parametrize("name", sorted(st.FORBIDDEN) + ["voice volume", None, "", "../job-order"])
def test_anything_off_the_list_is_refused(lab, name):
    with pytest.raises(PermissionError):
        lab.tuner().try_next(name)


def test_the_list_cannot_be_widened_or_reached_around():
    from scaffold.v4_runtime.router import DEFAULT_CONFIDENCE_THRESHOLD
    assert st.SETTINGS[CUTOFF].default == DEFAULT_CONFIDENCE_THRESHOLD
    assert not st.FORBIDDEN & set(st.SETTINGS)
    with pytest.raises(TypeError):
        st.SETTINGS["budgets"] = st.Setting("Budgets", 0, steps=(0, 1))
    with pytest.raises(AttributeError):
        st.SETTINGS[JOB_ORDER].steps = (0, 99999)
    recipe = st._learning()[1]
    for key, value in (("budgets", 1), (JOB_ORDER, 31), (JOB_ORDER, True), (CUTOFF, .1), (CUTOFF, float("nan")),
                       ("local-model", 1)):
        with pytest.raises(ValueError):
            recipe(key, value)
    for key in ("model-excerpts", "speech-threads", "local-model"):
        with pytest.raises(PermissionError, match=r"\w+ \w+"):
            st.check_request(key)


def test_a_row_that_was_tampered_with_never_becomes_the_value(lab):
    t = begun(lab, **FASTER)
    lab.work(t, 60, seed=1, **FASTER)
    t.tick()
    t.close()
    with sqlite3.connect(lab.root / "hive.sqlite3") as db:
        table = next(n for (n,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
                     if any("tune/state" in str(row) for row in db.execute(f"SELECT * FROM {n}")))
        key, value = [c[1] for c in db.execute(f"PRAGMA table_info({table})")][:2]
        name, raw = next(row[:2] for row in db.execute(f"SELECT {key}, {value} FROM {table}") if row[0].endswith("/chain"))
        chain = json.loads(raw)
        chain[-1]["recipe"] = json.dumps({"setting": JOB_ORDER, "value": 9999}, sort_keys=True)
        db.execute(f"UPDATE {table} SET {value}=? WHERE {key}=?", (json.dumps(chain), name))
    db.close()
    after = lab.tuner()
    after.tick()
    assert after.value(JOB_ORDER) == 0


# ---- the owner's word
def test_stop_ends_a_test_at_once_and_the_old_value_remains(lab):
    t = begun(lab, **FASTER)
    lab.work(t, 60, seed=1, **FASTER)   # good enough to keep, had Stop not been pressed
    lab.stops += 1
    assert t.value(JOB_ORDER) == 0
    t.tick()
    assert outcomes(t) == ["put back"] and "Stop" in t.status()["records"][0]["why"]


def test_one_step_undo_of_a_kept_change(lab):
    t = begun(lab, **FASTER)
    lab.work(t, 60, seed=1, **FASTER)
    t.tick()
    said = t.command("tuning_undo")
    assert "Rolled back" in said and "first come, first served" in said and t.value(JOB_ORDER) == 0
    assert t.settle() and outcomes(t) == ["kept", "rolled back"]
    t.close()
    after = lab.tuner()
    after.tick()
    assert after._good[JOB_ORDER][0] == 0
    assert "no tuning to roll back" in after.roll_back() or after._trial


def test_only_one_setting_is_tested_at_a_time(lab):
    t = begun(lab, **FASTER)
    answers(t, 150, lambda score, dice: score > .8)
    t.tick()
    assert t.value(CUTOFF) == .6 and t.value(JOB_ORDER) == 30 and not outcomes(t)
    lab.work(t, 60, seed=1, **FASTER)
    t.tick()
    t.tick()
    assert outcomes(t)[:2] == ["kept", "kept"] and t.value(CUTOFF) > .7


def test_the_queue_follows_the_order_without_starving_or_mislabelling(lab):
    from types import SimpleNamespace

    from scaffold.coordinator.intent_jobs import IntentJobs
    ran, seen, arm = [], [], ["old"]
    tuner = SimpleNamespace(arm=lambda key: arm[0], head_start=lambda kind: {"slow": 30, "quick": 1}[kind] * (arm[0] == "new"),
                            job_done=lambda *row: seen.append(row[:4]))
    jobs = IntentJobs(None, None, None, tuner=tuner)
    jobs._run = lambda pid, tid, *rest: ran.append(tid) or {"state": "done", "run": {}}
    gate = threading.Event()

    def rush():
        gate.clear()
        for _ in range(st.WORKERS):
            jobs.pool.submit(gate.wait, 30)
        for i, kind in enumerate(("slow", "slow", "quick")):
            spec = {"recipe": {"action": "engine", "params": {"engine": kind}}}
            jobs.dispatch({"id": f"{kind}{i}", "profile_id": "p"}, None, spec, None)

    def finish(n):
        gate.set()
        deadline = time.monotonic() + 30
        while len(seen) < n and time.monotonic() < deadline:
            time.sleep(.01)

    real_next, turn = jobs._next, threading.Lock()

    def one_by_one():   # so the order of picking is the order of `ran`
        with turn:
            real_next()
    jobs._next = one_by_one
    rush()
    finish(3)
    assert ran == ["slow0", "slow1", "quick2"]                 # as built: first come, first served
    assert [row[:3] for row in seen] == [("slow", 0, "old"), ("slow", 1, "old"), ("quick", 2, "old")]
    ran.clear(), seen.clear()
    jobs._cancels.clear()
    arm[0] = "new"
    rush()
    finish(3)
    assert ran == ["quick2", "slow0", "slow1"]
    ran.clear(), seen.clear()
    jobs._cancels.clear()
    rush()
    arm[0] = "old"                                             # changed while they waited: proves nothing
    finish(3)
    assert [row[2] for row in seen] == [None] * 3
    jobs.shutdown()


def test_it_waits_for_voice_recording_and_games(lab):
    t = lab.tuner()
    lab.busy = "OBS is open"
    t.tick()
    lab.work(t, 60)
    t.tick()
    assert t.value(JOB_ORDER) == 0 and t.message == "Self-tuning is waiting because OBS is open."


@pytest.mark.parametrize("full,title,obs,voice,says", [
    (False, "", "", "idle", None), (True, "Some Game", "", "idle", "game"), (None, "", "", "idle", "cannot tell"),
    (True, "Troll OS · World Tree", "", "idle", None), (False, "", "obs64.exe", "idle", "OBS"), (False, "", "", "listening", "talking"),
])
def test_what_counts_as_busy(monkeypatch, full, title, obs, voice, says):
    from types import SimpleNamespace

    import psutil
    from scaffold.harmonia_channels import approvals_and_uia
    from scaffold.v4_governance import vram_broker
    monkeypatch.setattr(vram_broker, "foreground_fullscreen", lambda: full)
    monkeypatch.setattr(approvals_and_uia.WindowFocusReader, "read", lambda self: {"title": title})
    monkeypatch.setattr(psutil, "process_iter", lambda attrs: [SimpleNamespace(info={"name": obs or "notepad.exe"})])
    found = st.why_wait(voice)
    assert found is None if says is None else says in found
    assert "Some Game" not in str(found)


# ---- how sure the router must be
def answers(t, n, truth, seed=0):
    dice = random.Random(seed)
    for i in range(n):
        score = round(dice.uniform(.3, .95), 3)
        here = score >= t.value(CUTOFF)
        t.note_answer({"action_id": f"a{seed}-{i}", "confidence": score, "mode": "local-model" if here else "x",
                       "reason": "ok" if here else "below_confidence"})
        good = truth(score, dice)
        t.judge(good if here else not good)


def test_a_better_cutoff_is_kept_on_answers_it_had_not_seen(lab):
    t = lab.tuner()
    t.tick()
    answers(t, 150, lambda score, dice: score > .8)
    t.tick()
    assert outcomes(t) == ["kept"] and .75 < t.value(CUTOFF) < .85
    record = t.status()["records"][0]
    assert record["after"]["wrong answers"] < record["before"]["wrong answers"]
    t.roll_back()
    assert t.value(CUTOFF) == .6


def test_a_cutoff_that_lets_more_wrong_answers_through_is_put_back(lab):
    t = lab.tuner()
    t.tick()
    answers(t, 150, lambda score, dice: score > .6 or dice.random() < .8)   # handing off below .6 is mostly needless
    t.tick()
    assert outcomes(t) == ["put back"] and t.value(CUTOFF) == .6
    assert "wrong answers" in t.status()["records"][0]["why"]


def test_random_verdicts_never_move_the_cutoff(lab):
    t = lab.tuner()
    t.tick()
    for seed in range(6):
        answers(t, 50, lambda score, dice: dice.random() < .5, seed)
        t.tick()
    assert "kept" not in outcomes(t) and t.value(CUTOFF) == .6


def test_a_lucky_run_of_verdicts_is_not_a_better_cutoff():
    kept = 0
    for seed in range(400):
        dice = random.Random(seed)
        rows = [{"n": i, "score": dice.uniform(.3, .95), "correct": dice.random() < .5} for i in range(60)]
        kept += st.compare_cutoffs(rows, .6, .75)["better"]
    assert kept <= 12   # 3 in 100


def test_an_invented_confidence_is_not_evidence(lab):
    t = lab.tuner()
    for fake in (1.0, 1, None, "0.4"):
        t.note_answer({"action_id": "a", "confidence": fake, "mode": "local-model"})
    assert "Nothing was saved" in t.judge(False)


# ---- proposals, records, the watcher
def test_a_failing_tool_becomes_a_proposal_with_evidence_and_nothing_else(lab):
    for i in range(12):
        flight_recorder.record("HIVE-650", "error" if i < 5 else "ok", run_ms=5)
        flight_recorder.record("HIVE-651", "refused" if i < 5 else "ok", run_ms=5)   # refusing is not breaking
    t = lab.tuner()
    t.tick()
    [found] = t.status()["proposals"]
    assert (found["tool"], found["runs"], found["failed"]) == ("HIVE-650", 12, 5)
    assert found["proposal"].endswith("Nothing was changed.")


def test_records_hold_no_private_words_or_paths(lab):
    t = lab.tuner()
    t.tick()
    for i in range(300):
        t.job_done("C:/Users/someone/secret plan.txt", 2, t.arm(JOB_ORDER), "ok", 20000 + i, 1000)
        if i % 60 == 59:
            t.tick()
    assert outcomes(t)
    kept = b"".join(p.read_bytes() for p in lab.root.parent.rglob("*") if p.is_file() and p.name != "owner.lock")
    assert b"secret plan" not in kept and b"someone" not in kept


def test_the_watcher_needs_real_choices(monkeypatch):
    from scaffold.learning import router_dataset
    monkeypatch.setattr(router_dataset, "export_episodes_to_dataset", lambda *a, **k: [])
    artifact, said = st.shadow_router(None, None, None)
    assert artifact is None and "100 of your own choices" in said
