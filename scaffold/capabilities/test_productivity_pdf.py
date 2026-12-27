"""Benign PDF parser boundary faults. No user data or live external services."""
from __future__ import annotations

import builtins
from contextlib import contextmanager
from io import BytesIO
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from scaffold.capabilities import productivity_pdf as pdf
from scaffold.capabilities.core import Blocked
from scaffold.capabilities.productivity import TOOLS
from scaffold.capabilities.productivity_docs import _pdf, _simple

TOOLS_BY_ID = {t.number: t for t in TOOLS}


def test_worker_boundaries_are_required_and_parsers_never_load_in_host(tmp_path, monkeypatch):
    original = builtins.__import__

    def restrict(name, *args, **kwargs):
        assert not (name == "pypdf" or name.startswith("pypdf."))
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", restrict)
    _simple(tmp_path, "one.pdf", "", ["Page one", "Page two"], 1)
    _simple(tmp_path, "two.pdf", "", ["Page three"])
    data = {"parts": [{"file": "one.pdf", "pages": [2, 1]}, {"file": "two.pdf", "pages": "all"}]}
    tool = TOOLS_BY_ID[44]
    output = tool.run(data, tmp_path)
    assert tool.verify(data, output, tmp_path)
    assert _pdf(tmp_path, output["files"][0]) == ["Page two", "Page one", "Page three"]


def test_invalid_page_selection_never_publishes(tmp_path):
    _simple(tmp_path, "one.pdf", "", ["Short document"])
    with pytest.raises(ValueError):
        TOOLS_BY_ID[44].run({"parts": [{"file": "one.pdf", "pages": [3]}]}, tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["one.pdf"]


def test_local_blank_form_is_an_exact_byte_match(tmp_path):
    (tmp_path / "blank.pdf").write_bytes(pdf.local_form())
    task = {"source": "blank.pdf", "fields": {"name": "Casey (Sample)"}}
    tool = TOOLS_BY_ID[45]
    result = tool.run(task, tmp_path)
    assert tool.verify(task, result, tmp_path)
    assert (tmp_path / result["files"][0]).read_bytes() == pdf.local_form("Casey (Sample)")
    assert not tool.verify({**task, "fields": {"name": "Other"}}, result, tmp_path)


@pytest.mark.skipif(os.name != "nt", reason="Arbitrary plain text fields currently require the restricted Windows engine.")
def test_other_acroform_runs_only_through_locked_parser(tmp_path):
    (tmp_path / "in.pdf").write_bytes(pdf.local_form("Old value"))
    task = {"source": "in.pdf", "fields": {"name": "New value"}}
    tool = TOOLS_BY_ID[45]
    result = tool.run(task, tmp_path)
    assert tool.verify(task, result, tmp_path)
    assert not tool.verify({**task, "fields": {"name": "Unexpected"}}, result, tmp_path)


def test_worker_unavailable_never_releases_private_document(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(pdf, "_PROGRAM", tmp_path / "missing-worker.py")
    monkeypatch.setattr(pdf.subprocess, "Popen", lambda *args, **kwargs: calls.append(args))
    _simple(tmp_path, "note.pdf", "", ["Selected private document"])
    with pytest.raises(Blocked, match="safely"):
        TOOLS_BY_ID[43].run({"source": "note.pdf"}, tmp_path)
    assert not calls and not (tmp_path / "pages.json").exists()


def test_no_request_sent_before_lockdown():
    fake = SimpleNamespace(stdin=BytesIO(), stdout=BytesIO(b"FAILED\n"), returncode=1, poll=lambda: 1)
    with pytest.raises(Blocked, match="safely"):
        pdf._transfer(fake, b"private-no-release")
    assert not fake.stdin.getvalue()


def test_real_worker_startup_timeout_reaps_incomplete_job(tmp_path, monkeypatch):
    seen = []
    real = pdf._restricted_worker

    @contextmanager
    def audit(cwd):
        with real(cwd) as child:
            seen.append((child, Path(cwd)))
            yield child

    monkeypatch.setattr(pdf, "_restricted_worker", audit)
    monkeypatch.setattr(pdf, "_START_SECONDS", -1)
    monkeypatch.setattr(pdf, "_RUN_SECONDS", -1)
    _simple(tmp_path, "note.pdf", "", ["Time limited job"])
    with pytest.raises(Blocked, match="time limit"):
        TOOLS_BY_ID[43].run({"source": "note.pdf"}, tmp_path)
    assert len(seen) == 1 and seen[0][0].poll() is not None and not seen[0][1].exists()
    assert not (tmp_path / "pages.json").exists()


def test_stop_interrupts_parser_before_sending_input(tmp_path, monkeypatch):
    original = pdf._restricted_worker
    state = {"cancelled": False}

    @contextmanager
    def interrupt(cwd):
        with original(cwd) as proc:
            state.update(cancelled=True, worker=proc)
            yield proc

    monkeypatch.setattr(pdf, "_restricted_worker", interrupt)
    monkeypatch.setattr(pdf, "cancelled", lambda: state["cancelled"])
    _simple(tmp_path, "note.pdf", "", ["Stopped job"])
    with pytest.raises(InterruptedError):
        TOOLS_BY_ID[43].run({"source": "note.pdf"}, tmp_path)
    assert state["worker"].poll() is not None and not (tmp_path / "pages.json").exists()


def test_oversized_inputs_fail_before_subprocess(monkeypatch):
    monkeypatch.setattr(pdf, "BUDGET", 128)
    monkeypatch.setattr(pdf, "_restricted_worker", lambda *_: pytest.fail("No oversized input may reach a child"))
    for files in ([b"a"*129], [b"a"*100, b"b"*100], [b"note"]*14, []):
        with pytest.raises(ValueError):
            pdf.pdf_job("merge", files, pages=["all"]*len(files))


def test_bounded_reader_rejects_oversized_response(monkeypatch):
    monkeypatch.setattr(pdf, "_WIRE_LIMIT", 36)
    fake = SimpleNamespace(stdin=BytesIO(), stdout=BytesIO(b"READY\n" + b"."*40), returncode=0, poll=lambda: 0)
    with pytest.raises((ValueError, Blocked)):
        pdf._transfer(fake, b"short request")


@pytest.mark.parametrize("held", [2, 20])
def test_cleanup_waits_for_owned_handles_without_overwriting_stop(monkeypatch, held):
    attempts = []

    def cleanup():
        attempts.append(1)
        if len(attempts) <= held:
            raise PermissionError("pending release")

    @contextmanager
    def interrupted(cwd):
        raise InterruptedError("stopped")
        yield  # pragma: no cover

    monkeypatch.setattr(pdf, "TemporaryDirectory", lambda **kw: SimpleNamespace(name="private", cleanup=cleanup))
    monkeypatch.setattr(pdf, "_restricted_worker", interrupted)
    monkeypatch.setattr(pdf.time, "sleep", lambda seconds: None)
    with pytest.raises(InterruptedError, match="stopped"):
        pdf._isolated_exchange(b"never read")
    assert len(attempts) == min(held + 1, 12)


@pytest.mark.skipif(os.name != "nt", reason="Restricted primary token and descendant job are Windows-specific.")
def test_stopping_after_restricted_child_reports_ready_reaps_runtime(monkeypatch):
    families = []

    def stop_after_ready(proc, payload):
        root = Path(proc.args[-1])
        assert root.name == "productivity_pdf_windows.py"
        assert proc.stdout.readline(7) == b"READY\n"
        assert (families[0] / "runtime" / "reader.py").is_file()
        assert (families[0] / "owner-only").is_file()
        families.append(proc)
        raise InterruptedError("stopped")

    launch = pdf._restricted_worker

    @contextmanager
    def observe(cwd):
        families.append(Path(cwd))
        with launch(cwd) as child:
            yield child

    monkeypatch.setattr(pdf, "_restricted_worker", observe)
    monkeypatch.setattr(pdf, "_transfer", stop_after_ready)
    with pytest.raises(InterruptedError, match="stopped"):
        pdf._isolated_exchange(b"never sent")
    assert families[1].poll() is not None and not families[0].exists()


@pytest.mark.skipif(os.name != "nt", reason="Primary token attestation is Windows-specific.")
def test_direct_unrestricted_reader_cannot_signal_ready(tmp_path):
    from scaffold.capabilities.process_lease import captured
    result = captured([pdf.sys.executable, "-I", "-B", "-u", pdf._PROGRAM.resolve()], tmp_path,
                      {"SYSTEMROOT": os.environ["SYSTEMROOT"]}, 30, max_mib=384, max_processes=3)
    assert result.returncode != 0 and not result.stdout and not result.stderr
