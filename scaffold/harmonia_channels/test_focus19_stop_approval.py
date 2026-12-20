"""Stop cuts off pending Pilot approvals before storage or a slow recognition callback."""
from contextlib import closing
import threading

import pytest

from scaffold.harmonia import Membrane
from scaffold.harmonia_channels import approvals_and_uia as ui


@pytest.fixture
def membrane(tmp_path):
    with closing(Membrane(tmp_path / "pilot.sqlite")) as m:
        yield m


def test_stop_invalidates_approval_before_the_disk_write_and_blocks_new_work(membrane, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    real_latch = membrane.latch_stop_isolated
    calls = []

    def slow(**kwargs):
        entered.set()
        assert release.wait(10)
        return real_latch(**kwargs)

    monkeypatch.setattr(membrane, "latch_stop_isolated", slow)
    ap = ui.ApprovalManager(membrane)
    ap.propose("before", summary="open notes", tier=1, executor=lambda: calls.append("before"))
    watcher = ui.PilotAbortWatcher(membrane, approvals=ap, latch_retries=1)
    watcher.start()
    try:
        watcher.arm()
        watcher.enqueue_key("Escape", ts=1)
        watcher.enqueue_key("Escape", ts=1.2)
        assert entered.wait(5)
        assert not watcher.aborted and not membrane.control_state()["stop_latched"]
        assert ap.respond("yes")["status"] == "idle"
        assert ap.pending is None
        assert ap.propose("during", summary="read notes", tier=0,
                          executor=lambda: calls.append("during"))["status"] == "blocked"
        assert not calls
        release.set()
        assert watcher.wait_aborted(timeout_s=10)
        assert watcher.abort_latency_ms is not None and membrane.control_state()["stop_latched"]
        assert ap.propose("held", summary="open notes", tier=1)["rule"] == "firewall.stop_latched"
        membrane.clear_stop()
        assert ap.propose("fresh", summary="open notes", tier=1)["status"] == "awaiting_confirm"
    finally:
        release.set()
        watcher.stop(timeout_s=10)


@pytest.mark.parametrize("answer", ["yes", "no", "read that back", "send the note"])
def test_reply_held_in_echo_guard_cannot_claim_or_cancel_a_new_draft(membrane, answer):
    calls = []
    ap = ui.ApprovalManager(membrane)
    tier = 2 if answer == "send the note" else 1
    ap.propose("old", summary="send the note", tier=tier, executor=lambda: calls.append("old"))

    def interleave(_):
        ap.respond("stop", source="text")
        membrane.clear_stop()
        ap.propose("next", summary="open notes", tier=1, executor=lambda: calls.append("next"))
        return False

    ap.echo_guard = interleave
    response = ap.respond(answer)
    assert response["status"] == "idle" and "old" not in str(response)
    assert not calls and ap.pending.action_id == "next"
    assert ap.respond("yes", source="text")["status"] == "executed"
    assert calls == ["next"]


@pytest.mark.parametrize("tier", [0, 1, 2])
def test_pre_stop_firewall_answer_cannot_publish_or_run_after_clear(membrane, monkeypatch, tier):
    ap = ui.ApprovalManager(membrane)
    gate = ui.firewall_gate
    calls = []

    def interleave(*args, **kwargs):
        decision = gate(*args, **kwargs)
        ap.respond("stop", source="text")
        membrane.clear_stop()
        return decision

    monkeypatch.setattr(ui, "firewall_gate", interleave)
    response = ap.propose("old", summary="open notes", tier=tier, executor=lambda: calls.append(1))
    assert response["status"] == "blocked" and ap.pending is None and not calls


def test_latch_failure_keeps_local_approvals_closed_until_successful_retry(membrane, monkeypatch):
    ap = ui.ApprovalManager(membrane)
    ap.propose("before", summary="open notes", tier=1)
    watcher = ui.PilotAbortWatcher(membrane, approvals=ap, latch_retries=1)
    watcher.arm(mouse_origin=(0, 0))

    def fault(**_):
        raise OSError("unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(membrane, "latch_stop_isolated", fault)
        with pytest.raises(OSError):
            watcher.feed_mouse(100, 0)
    assert not watcher.aborted and ap.pending is None
    assert ap.propose("during", summary="read notes", tier=0)["status"] == "blocked"
    assert watcher.feed_mouse(100, 0) and watcher.aborted
    membrane.clear_stop()
    assert ap.propose("after", summary="open notes", tier=1)["status"] == "awaiting_confirm"


@pytest.mark.parametrize("clear", [False, True])
def test_external_stop_invalidates_an_existing_request_even_after_clear(membrane, clear):
    calls = []
    ap = ui.ApprovalManager(membrane)
    ap.propose("stale", summary="open notes", tier=1, executor=lambda: calls.append("old"))
    membrane.latch_stop_isolated(actor="user")
    if clear:
        membrane.clear_stop()
    assert ap.respond("yes")["status"] == "blocked"
    assert not calls and ap.pending is None


def test_concurrent_answers_can_claim_a_request_only_once(membrane):
    calls = []
    ap = ui.ApprovalManager(membrane)
    ap.propose("once", summary="open notes", tier=1, executor=lambda: calls.append("once"))

    def second_answer(_):
        assert ap.respond("yes", source="text")["status"] == "executed"
        return False

    ap.echo_guard = second_answer
    assert ap.respond("yes")["status"] == "idle"
    assert calls == ["once"]


def test_stop_precedes_expiration_and_a_failed_audit_write(membrane, monkeypatch):
    ap = ui.ApprovalManager(membrane, clock=lambda: 0)
    ap.propose("old", summary="open notes", tier=1)
    ap.clock = lambda: 10_000

    def unavailable(*args, **kwargs):
        raise OSError("unavailable")

    monkeypatch.setattr(ap, "_log", unavailable)
    with pytest.raises(OSError):
        ap.respond("stop")
    assert membrane.control_state()["stop_latched"] is True
    assert ap.pending is None


@pytest.mark.parametrize("encrypted", [False, True])
@pytest.mark.parametrize("trigger", [False, True])
def test_watcher_prepares_one_idle_writer_and_releases_it_on_its_own_thread(
        tmp_path, monkeypatch, encrypted, trigger):
    from scaffold.harmonia import membrane as db

    owner = threading.get_ident()
    events = []
    original = db.open_isolated_db_connection

    class Traced:
        def __init__(self, conn):
            object.__setattr__(self, "conn", conn)

        def __setattr__(self, name, value):
            setattr(self.conn, name, value)

        def __getattr__(self, name):
            return getattr(self.conn, name)

        def execute(self, sql, *args):
            events.append((threading.get_ident(), sql.split()[0]))
            return self.conn.execute(sql, *args)

        def close(self):
            events.append((threading.get_ident(), "close"))
            self.conn.close()

    def acquire(*args, **kwargs):
        events.append((threading.get_ident(), "open"))
        return Traced(original(*args, **kwargs))

    monkeypatch.setattr(db, "open_isolated_db_connection", acquire)
    with closing(Membrane(tmp_path / "test.sqlite", passphrase="test-only" if encrypted else None)) as m:
        watcher = ui.PilotAbortWatcher(m, busy_timeout_ms=100)
        before = m.control_state()
        watcher.start()
        try:
            assert [kind for _, kind in events] == ["open", "SELECT"]
            assert before == m.control_state()
            # The warm read holds no transaction. A later change survives Stop.
            m.set_offline_switch(not before["offline_switch"])
            if trigger:
                watcher.arm(mouse_origin=(0, 0))
                watcher.enqueue_mouse(100, 0)
                assert watcher.wait_aborted(timeout_s=5)
                after = m.control_state()
                assert after["generation"] == before["generation"] + 1 and after["stop_latched"]
                assert after["offline_switch"] is not before["offline_switch"]
                ops = [kind for _, kind in events]
                assert ops.count("BEGIN") == ops.count("COMMIT") == 1
                assert ops[-3:] == ["COMMIT", "SELECT", "close"]
        finally:
            watcher.stop(timeout_s=5)
        assert not watcher.is_alive
        assert len({tid for tid, _ in events}) == 1 and events[0][0] != owner
        assert [k for _, k in events if k in ("open", "close")] == ["open", "close"]


def test_stop_warmup_failure_uses_the_normal_isolated_retry_path(membrane, monkeypatch):
    from scaffold.harmonia import membrane as db

    attempts = []
    original = db.open_isolated_db_connection

    def cold(*args, **kwargs):
        attempts.append(kwargs["busy_timeout_ms"])
        if len(attempts) == 1:
            raise OSError("cannot prepare")
        return original(*args, **kwargs)

    monkeypatch.setattr(db, "open_isolated_db_connection", cold)
    watcher = ui.PilotAbortWatcher(membrane, busy_timeout_ms=73, latch_retries=1)
    watcher.start()
    try:
        watcher.arm(mouse_origin=(0, 0))
        watcher.enqueue_mouse(100, 0)
        assert watcher.wait_aborted(timeout_s=5)
        assert attempts == [73, 73] and membrane.control_state()["stop_latched"]
    finally:
        watcher.stop(timeout_s=5)


def test_shutdown_during_preparation_drops_old_input_on_restart(membrane, monkeypatch):
    from contextlib import contextmanager

    pending, release, stopped = threading.Event(), threading.Event(), []
    original = membrane.prepare_isolated_stop

    @contextmanager
    def delay(**kwargs):
        with original(**kwargs):
            pending.set()
            assert release.wait(10)
            yield

    monkeypatch.setattr(membrane, "prepare_isolated_stop", delay)
    watcher = ui.PilotAbortWatcher(membrane)

    def start():
        try:
            watcher.start()
        except RuntimeError as exc:
            stopped.append(str(exc))

    starter = threading.Thread(target=start)
    starter.start()
    try:
        assert pending.wait(5)
        watcher.enqueue_key("Escape", ts=1.0)
        watcher.enqueue_key("Escape", ts=1.1)
        watcher.stop(timeout_s=0)
    finally:
        release.set()
        starter.join(timeout=5)
        watcher.stop(timeout_s=5)
    assert not starter.is_alive() and not watcher.is_alive
    assert stopped == ["Pilot abort watcher is stopping"]
    assert not membrane.control_state()["stop_latched"]
    monkeypatch.setattr(membrane, "prepare_isolated_stop", original)
    watcher.arm(mouse_origin=(0, 0))
    watcher.start()
    try:
        watcher.enqueue_mouse(100, 0)
        assert watcher.wait_aborted(timeout_s=5)
        assert watcher.abort_reason == "mouse_move"
    finally:
        watcher.stop(timeout_s=5)


def test_failed_warm_write_never_reuses_the_broken_connection(membrane, monkeypatch):
    from scaffold.harmonia import membrane as db

    original = db.open_isolated_db_connection
    opened, closed = [], []

    class Broken:
        def __init__(self, conn):
            self.conn = conn

        def execute(self, sql, *args):
            if sql == "BEGIN IMMEDIATE":
                raise OSError("lost connection")
            return self.conn.execute(sql, *args)

        def close(self):
            self.conn.close()
            closed.append(True)

    def acquire(*args, **kwargs):
        opened.append(True)
        conn = original(*args, **kwargs)
        return Broken(conn) if len(opened) == 1 else conn

    monkeypatch.setattr(db, "open_isolated_db_connection", acquire)
    watcher = ui.PilotAbortWatcher(membrane, latch_retries=2, latch_retry_delay_s=0)
    watcher.start()
    try:
        watcher.arm(mouse_origin=(0, 0))
        watcher.enqueue_mouse(100, 0)
        assert watcher.wait_aborted(timeout_s=5)
        assert len(opened) == 2 and closed == [True] and membrane.control_state()["stop_latched"]
    finally:
        watcher.stop(timeout_s=5)


def test_blocked_start_never_reports_a_ready_watcher(membrane, monkeypatch):
    from contextlib import contextmanager

    release = threading.Event()

    @contextmanager
    def stalled(**kwargs):
        assert release.wait(10)
        yield

    monkeypatch.setattr(membrane, "prepare_isolated_stop", stalled)
    watcher = ui.PilotAbortWatcher(membrane)
    try:
        with pytest.raises(TimeoutError, match="not ready"):
            watcher.start()
    finally:
        release.set()
        watcher.stop(timeout_s=5)
    assert not watcher.is_alive and not watcher.aborted
    assert not membrane.control_state()["stop_latched"]
