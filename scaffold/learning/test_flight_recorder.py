"""Stage 1 gate: every call gets a row, no private words are stored, and recording never hurts a job."""
import os
import sqlite3
import stat
import time

import pytest

from scaffold.capabilities.core import Blocked, Tool
from scaffold.capabilities.execution import CheckFailed, execute
from scaffold.gateway import vram_swap
from scaffold.learning import flight_recorder as flight
from scaffold.v4_runtime.router import DirectRouter

PHRASE = "zebra-orchid-7731 my private sentence"
MARK = "zebra-orchid-7731"


@pytest.fixture
def box(tmp_path, monkeypatch):
    assert flight.flush()
    monkeypatch.setenv("HIVE_FLIGHT_ROOT", str(tmp_path / "flight"))
    (tmp_path / "job").mkdir()
    yield tmp_path
    flight.flush()


def rows(box):
    assert flight.flush(30)
    db = sqlite3.connect(box / "flight" / "hive.sqlite3")
    db.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in db.execute("SELECT * FROM flight ORDER BY rowid")]
    finally:
        db.close()


def tool(kind="ok"):
    name = MARK + ".txt"

    def run(data, root):
        if kind == "error":
            raise ValueError(f"cannot read {name}: {data['prompt']}")
        if kind == "blocked":
            raise Blocked(data["prompt"])
        if kind == "stopped":
            raise InterruptedError(data["prompt"])
        (root / name).write_text(data["prompt"], encoding="utf-8")
        return {"files": [name]}

    return Tool({"ok": 1, "error": 2, "blocked": 3, "stopped": 4, "check_failed": 5}[kind],
                run, lambda root: {}, lambda data, result, root: kind != "check_failed")


def run_tool(box, kind):
    try:
        execute(tool(kind), {"prompt": PHRASE}, box / "job")
    except (ValueError, Blocked, InterruptedError):
        pass


class Reply(DirectRouter):
    def _post_once(self, url, body):
        return {"choices": [{"message": {"content": PHRASE}}], "usage": {"total_tokens": 42}}


def test_thousand_mixed_calls_give_thousand_correct_rows(box, monkeypatch):
    local = Reply(model="tiny-model", respect_voice_priority=False)
    skill = DirectRouter(skills={"clock": lambda text: PHRASE})
    monkeypatch.setattr(vram_swap, "sample_vram_mib", lambda: {"free_mib": 500})
    calls = [
        (lambda: run_tool(box, "ok"), ("HIVE-001", "ok", None)),
        (lambda: run_tool(box, "error"), ("HIVE-002", "error", None)),
        (lambda: run_tool(box, "blocked"), ("HIVE-003", "blocked", None)),
        (lambda: run_tool(box, "stopped"), ("HIVE-004", "stopped", None)),
        (lambda: run_tool(box, "check_failed"), ("HIVE-005", "check_failed", None)),
        (lambda: local.route(PHRASE), ("tiny-model", "local-model", 42)),
        (lambda: local.route(PHRASE, confidence=0.0), ("router", "declined", None)),
        (lambda: skill.route(PHRASE), ("clock", "zero-model", None)),
        (lambda: vram_swap._wait_for_free(100, timeout=0), ("gpu:wait", "ok", None)),
        (lambda: str(vram_swap.GpuBusy(PHRASE)), ("gpu:busy", "refused", None)),
    ]
    for i in range(1000):
        calls[i % 10][0]()
    got = rows(box)
    assert len(got) == 1000 and len({r["id"] for r in got}) == 1000
    assert [(r["tool"], r["result"], r["tokens"]) for r in got] == [calls[i % 10][1] for i in range(1000)]
    assert all(r["run"] == r["id"] and r["parent"] == "" and r["run_ms"] >= 0 and r["wait_ms"] >= 0
               and len(r["fingerprint"]) == 12 and abs(time.time() - r["at"]) < 600 for r in got)
    assert not any(MARK in str(value) for r in got for value in r.values())
    files = [p for p in (box / "flight").rglob("*") if p.is_file()]
    assert files and all(MARK.encode() not in p.read_bytes() for p in files)


def test_nested_jobs_and_unsafe_ids(box):
    with flight.span("outer"):
        flight.record("C:\\Users\\me\\" + MARK + ".gguf", PHRASE, tokens=PHRASE)
    child, parent = rows(box)
    assert child["parent"] == parent["id"] and child["run"] == parent["run"] == parent["id"]
    assert child["tool"].startswith("id-") and child["result"] == "error" and child["tokens"] is None
    assert MARK not in str(child)


def test_rows_older_than_thirty_days_are_cleared(box):
    flight.record("old", "ok", at=time.time() - flight.KEEP_SECONDS - 60)
    flight.record("new", "ok")
    rows(box)
    # The purge runs before inserts, at most hourly; a fresh root shows it on the next batch.
    moved = box / "flight"
    db = sqlite3.connect(moved / "hive.sqlite3")
    db.execute("INSERT INTO flight (id, at, tool) VALUES ('x', 0, 'ancient')")
    db.commit()
    db.close()
    again = __import__("subprocess").run(
        [__import__("sys").executable, "-c",
         "from scaffold.learning import flight_recorder as f; f.record('later','ok'); assert f.flush(30)"],
        cwd=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), timeout=60)
    assert again.returncode == 0
    assert [r["tool"] for r in rows(box)] == ["new", "later"]


def _job_still_finishes(box):
    started = time.monotonic()
    for _ in range(20):
        assert execute(tool(), {"prompt": PHRASE}, box / "job")["id"] == "HIVE-001"
        (box / "job" / (MARK + ".txt")).unlink()
    assert time.monotonic() - started < 2.0


def test_locked_database_does_not_delay_the_job(box):
    flight.record("seed", "ok")
    rows(box)
    db = sqlite3.connect(box / "flight" / "hive.sqlite3", isolation_level=None)
    db.execute("BEGIN EXCLUSIVE")
    try:
        _job_still_finishes(box)
        flight.flush(10)
    finally:
        db.execute("ROLLBACK")
        db.close()


def test_read_only_database_does_not_fail_the_job(box):
    (box / "flight").mkdir()
    path = box / "flight" / "hive.sqlite3"
    path.write_bytes(b"")
    path.chmod(stat.S_IREAD)
    try:
        _job_still_finishes(box)
        assert flight.flush(10)
        assert path.stat().st_size == 0
    finally:
        path.chmod(stat.S_IREAD | stat.S_IWRITE)


def test_unusable_folder_and_broken_recorder_do_not_fail_the_job(box, monkeypatch):
    (box / "flight").write_text("a file where the folder should be")
    _job_still_finishes(box)
    assert flight.flush(10)
    monkeypatch.setattr(flight, "_start", lambda: 1 / 0)
    _job_still_finishes(box)


def test_added_time_per_call_is_under_five_ms(box, monkeypatch, capsys):
    one = tool()

    def timed(count=300):
        total = 0.0
        for _ in range(count):
            started = time.perf_counter()
            execute(one, {"prompt": PHRASE}, box / "job")
            total += time.perf_counter() - started
            (box / "job" / (MARK + ".txt")).unlink()
        return total * 1000 / count

    def bare(count=2000):
        started = time.perf_counter()
        for _ in range(count):
            with flight.span("HIVE-001", settings=("full", "")):
                pass
        return (time.perf_counter() - started) * 1000 / count

    on, span_on = timed(), bare()
    assert flight.flush(30)
    monkeypatch.setenv("HIVE_FLIGHT_ROOT", "off")
    off, span_off = timed(), bare()
    with capsys.disabled():
        print(f"\n  recorder overhead per call: span {span_on - span_off:.3f} ms; "
              f"execute() on {on:.3f} ms vs off {off:.3f} ms")
    assert span_on - span_off < 5.0
