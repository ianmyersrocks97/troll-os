"""Kill only a spawned test worker, then recover its canonical task store."""
from contextlib import closing, nullcontext
import multiprocessing
import tempfile
import time

import pytest

from scaffold.coordinator.hive_workers import HiveWorkers, record_failure
from scaffold.coordinator.task_store import TaskStore
from scaffold.learning import hive_cycle


class Gates:
    stopped = False
    profile_gen = 1
    stop_gen = 0

    def bound_action(self, *ticket):
        assert not self.stopped and ticket == (self.profile_gen, self.stop_gen)
        return nullcontext()

    def bound_profile(self, generation):
        assert generation == self.profile_gen
        return nullcontext()


def _workers(root, gates):
    return HiveWorkers(lambda: TaskStore(root / "tasks"),
                       lambda: ((gates.profile_gen, gates.stop_gen), "owner"), gates,
                       lambda: "STOP is on" if gates.stopped else None, lambda: gates.stopped)


def _child(root, point, ready):
    from hive import sleep_cycle

    tempfile.tempdir = str(root)
    gates = Gates()

    def pause(*args):
        # In the first case there is already an actual staging file. In the
        # second the final SQLite update is inside _tx, just before COMMIT.
        if point == "draft":
            assert any(root.glob("*/staging/Pending_Guardrails.md"))
        ready.set()
        time.sleep(90)
        raise AssertionError("parent did not kill worker")

    if point == "draft":
        sleep_cycle.briefing = pause
    else:
        gates.bound_action = pause
    _workers(root, gates).tick()


@pytest.mark.parametrize("point", ["draft", "commit"])
def test_hard_kill_then_stop_and_single_retry(tmp_path, monkeypatch, point):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    before = _workers(tmp_path, Gates())
    before.control(*before.profile(), "enable")
    with closing(before.tasks()) as ts:
        for _ in range(2):
            record_failure(ts.store, "owner", "rose", "error")

    ctx = multiprocessing.get_context("spawn")
    ready = ctx.Event()
    child = ctx.Process(target=_child, args=(tmp_path, point, ready))
    child.start()
    try:
        assert ready.wait(45), f"worker did not reach {point} (exit {child.exitcode})"
        assert child.is_alive()
    finally:
        if child.is_alive():
            child.kill()
        child.join(10)
    assert child.exitcode not in (0, None)
    child.close()

    calls = []
    cycle = hive_cycle.run_cycle

    def counted(facts, waiting):
        calls.append(facts)
        return cycle(facts, waiting)

    monkeypatch.setattr(hive_cycle, "run_cycle", counted)
    gates = Gates()
    gates.stopped, gates.stop_gen = True, 1
    after = _workers(tmp_path, gates)
    after.tick()
    status = after.control(*after.profile(), None)
    assert not calls and status["pending"] == 2
    assert not status["last_run"] and not status["drafts"]

    gates.stopped, gates.stop_gen = False, 2
    after.tick()
    result = after.control(*after.profile(), None)
    assert result["processed"] == 2 and result["pending"] == 0
    assert result["last_run"] and len(result["drafts"]) == 1
    after.tick()
    reopened = _workers(tmp_path, gates)
    reopened.tick()
    assert reopened.control(*reopened.profile(), None) == result
    assert calls == [[("rose", "error"), ("rose", "error")]]
