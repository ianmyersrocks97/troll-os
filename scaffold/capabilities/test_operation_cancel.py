"""Regression tests for interruptible jobs, including blocked stdin and CPU fan-out."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import sys
import threading

import pytest

from scaffold.capabilities import execution, inference, local_ocr, process_lease
from scaffold.gateway import local_context


@pytest.mark.parametrize("n", [415, 419, 525])
def test_stop_reaches_both_slots(n, monkeypatch, tmp_path):
    """Both contexts must see the enclosing job's callback, never a previous job's."""
    hit = threading.Event()
    entered = threading.Barrier(2, timeout=5)
    checks = []

    class Probe:
        def complete(self, prompt, **kwargs):
            if "budget" in kwargs:
                return {"completion_tokens": 1}
            entered.wait()
            hit.set()
            checks.append(execution.cancelled())
            execution.stopped(execution.cancelled)
            return {"completion_tokens": 2}

        def residency(self):
            return {"slots": 2}

    @contextmanager
    def active(**kwargs):
        assert kwargs["job_root"] == tmp_path
        yield Probe()

    monkeypatch.setattr(local_context, "session", active)
    token = execution._CURRENT_STOP.set(hit.is_set)
    try:
        with pytest.raises(InterruptedError):
            if n == 525:
                from scaffold.capabilities import platform_resources
                platform_resources.run(525, {"roles": [{"name": name, "task": name}
                                                       for name in ("AMBER", "INDIGO")]}, tmp_path)
            else:
                inference._trial(n, {"prompts": ["AMBER", "INDIGO"]}, tmp_path)
        assert checks == [True, True]
    finally:
        execution._CURRENT_STOP.reset(token)
    assert not execution.cancelled()


def test_local_router_stop_while_http_is_in_flight(tmp_path):
    """One private owned child. The long blocking read must end before its deadline."""
    event = threading.Event()
    token = execution._CURRENT_STOP.set(event.is_set)
    try:
        with process_lease.launch([sys.executable, "-I", "-B", "-c", "import time;time.sleep(90)"],
                                  tmp_path, None, max_mib=768) as proc:
            with pytest.raises(InterruptedError), local_context._watch_stop(proc):
                event.set()
                proc.wait(timeout=5)
            assert proc.poll() is not None
    finally:
        execution._CURRENT_STOP.reset(token)


def test_ocr_cancel_reaps_child_with_blocked_stdin(tmp_path, monkeypatch):
    """Use a real stalled child, replacing only the OCR binary at the launch boundary."""
    opened, original = [], process_lease.launch
    @contextmanager
    def waiting(argv, cwd, env, **options):
        assert argv[1:] == ["stdin", "stdout", "-l", "eng", "--psm", "6", "tsv"]
        assert Path(cwd).parent == tmp_path
        assert env["TESSDATA_PREFIX"] == str(local_ocr._DATA)
        with original([sys.executable, "-I", "-B", "-c", "import time;time.sleep(90)"],
                      cwd, None, **options) as p:
            opened.append(p)
            yield p
    monkeypatch.setattr(process_lease, "launch", waiting)
    monkeypatch.setattr(local_ocr, "_check", lambda *args: None)
    calls = []
    def stop():
        if opened:
            calls.append(1)
        return len(calls) >= 3
    with pytest.raises(InterruptedError):
        local_ocr.recognize(tmp_path, b"\x89PNG\r\n\x1a\n" + b"\0" * 2**21, boxes=True, stop=stop)
    assert len(opened) == 1 and opened[0].poll() is not None
    assert not list(tmp_path.iterdir())


def test_ocr_missing_program_refuses_plainly(tmp_path, monkeypatch):
    monkeypatch.setattr(local_ocr, "_EXECUTABLE", tmp_path / "unknown")
    with pytest.raises(execution.Blocked, match="Tesseract"):
        local_ocr.recognize(tmp_path, b"\x89PNG\r\n\x1a\n")
    assert not list(tmp_path.iterdir())
