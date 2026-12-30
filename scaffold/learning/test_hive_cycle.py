"""Exercise the pinned HIVE library and disposable Store used by Troll OS."""
import socket
import subprocess
import tempfile

import pytest

from scaffold.learning.hive_cycle import run_cycle


def ready():
    return False


def test_service_scratch_is_required_when_configured(tmp_path, monkeypatch):
    private = tmp_path / "private"
    monkeypatch.setenv("HX_HIVE_SCRATCH", str(private))
    with pytest.raises(FileNotFoundError):
        run_cycle([], ready)
    private.mkdir()
    assert run_cycle([], ready)["processed"] == 0
    assert not list(private.iterdir())


def test_review_is_local_proposal_only_and_repeatable(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("HIVE attempted a network or child process operation")

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    facts = [("HIVE-123", "check_failed")] * 3 + [("HIVE-321", "error")] * 2 + [("HIVE-999", "error")]
    report = run_cycle(facts, ready)
    assert report["processed"] == 6 and len(report["drafts"]) == 2
    assert "3 times" in report["drafts"][0] and "HIVE-123" in report["drafts"][0]
    assert "partial output" in report["drafts"][1] and "HIVE-999" not in str(report)
    assert report == run_cycle(facts, ready)
    assert not list(tmp_path.iterdir())


def test_only_recurrences_and_full_counts():
    assert run_cycle([], ready)["processed"] == 0
    assert run_cycle([("HIVE-1", "error"), ("HIVE-1", "timeout")], ready)["drafts"] == []
    facts = [(f"HIVE-{i}", "error") for i in range(6)] * 2 + [("HIVE-5", "error")] * 116
    report = run_cycle(facts, ready)
    assert report["processed"] == 128 and len(report["drafts"]) == 5
    assert "118 times" in report["drafts"][0] and "6 recurring" in report["briefing"]


@pytest.mark.parametrize("bad", [
    [("HIVE-1", "my private note")], [("/home/file", "error")], [("A", "")],
    [("A", None)], ["AB"], [("A", "b" * 65)], [("A", "B")] * 129,
])
def test_invalid_facts_refused_without_echo(bad):
    with pytest.raises(ValueError, match="^Expected up to 128 tool and failure code pairs$"):
        run_cycle(bad, ready)


def test_stop_during_drafting_cleans_even_partial_output(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))

    def stop_after_write():
        return any(tmp_path.glob("*/staging/Pending_Guardrails.md"))

    with pytest.raises(InterruptedError):
        run_cycle([("HIVE-1", "error")] * 2, stop_after_write)
    assert not list(tmp_path.iterdir())


def test_no_shared_staging_folder(tmp_path, monkeypatch):
    run_cycle([], ready)
    from hive import idle_jobs

    monkeypatch.setattr(idle_jobs, "load", lambda: {"staging_root": str(tmp_path)})
    with pytest.raises(ValueError, match="private temporary staging"):
        run_cycle([("HIVE-1", "error")] * 2, ready)
    assert not list(tmp_path.iterdir())
