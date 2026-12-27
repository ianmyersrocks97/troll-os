"""HIVE-681..685 against supplied files and against real flight recorder rows."""
import sqlite3

import pytest

from scaffold.learning import flight_recorder

from .core import Blocked
from .execution import execute
from .operations import get_tool, unavailable
from .test_planning import BAD, solve, spoken, tamper_is_caught

AT = "2026-12-27T10:{:02d}:00+00:00"


@pytest.fixture
def recorder(tmp_path, monkeypatch):
    monkeypatch.setenv("HIVE_FLIGHT_ROOT", str(tmp_path / "flight"))
    return tmp_path / "flight"


def test_681_picks_the_earlier_sample_and_marks_stale_unknown(tmp_path):
    data = {"failures": [{"id": "f", "device": "desk", "at": AT.format(5)},
                         {"id": "g", "device": "phone", "at": AT.format(30)}],
            "samples": [{"device": "desk", "at": AT.format(4), "free_mib": 1},
                        {"device": "desk", "at": AT.format(6), "free_mib": 2},
                        {"device": "phone", "at": AT.format(10), "free_mib": 3}]}
    one, two = solve(681, tmp_path, data, "snapshots.json")["failures"]
    assert one["sample"]["free_mib"] == 1 and one["age_seconds"] == 60
    assert two["sample"] is None and two["unknown_because"] == "sample too old"
    tamper_is_caught(681, tmp_path, data, "snapshots.json",
                     lambda o: o["failures"][0].update(sample=data["samples"][1]))


def test_682_burst_ages_out_and_pending_is_separate(tmp_path):
    events = [{"id": f"burst{n}", "queued": n, "started": 100 + n} for n in range(3)]
    events += [{"id": "later", "queued": 999, "started": 1000}, {"id": "stuck", "queued": 900}]
    data = {"events": events, "window_seconds": 300}
    out = solve(682, tmp_path, data, "queue.json")
    assert out["windows"][2]["p50_seconds"] == 100 and out["windows"][2]["in_window"] == 3
    assert out["windows"][3] == {"started": 1000, "wait_seconds": 1, "in_window": 1, "p50_seconds": 1, "p90_seconds": 1}
    assert out["pending"] == [{"id": "stuck", "age_seconds": 100}]
    tamper_is_caught(682, tmp_path, data, "queue.json", lambda o: o["windows"][3].update(p50_seconds=100))


def test_683_one_change_is_one_difference_and_missing_keys_are_named(tmp_path):
    data = {"before": {"m": {"context": 2048, "threads": 8, "old": 1}},
            "after": {"m": {"context": 4096, "threads": 8, "new": None}}}
    out = solve(683, tmp_path, data, "drift.json")
    assert out["changes"] == [{"group": "m", "setting": "context", "before": 2048, "after": 4096}]
    assert out["missing_after"] == [["m", "old"]] and out["added_after"] == [["m", "new"]]
    tamper_is_caught(683, tmp_path, data, "drift.json", lambda o: o.update(changes=[]))


def test_684_repeated_calls_count_twice_and_empty_lists_count_zero(tmp_path):
    data = {"runs": [{"id": "r1", "calls": [{"tool": "search"}, {"tool": "search"}]}, {"id": "r2", "calls": []}]}
    out = solve(684, tmp_path, data, "calls.json")
    assert out["tools"]["search"] == {"calls": 2, "most_in_one_run": 2}
    assert out["calls_per_run"] == {"r1": 2, "r2": 0} and len(out["invocations"]) == 2
    tamper_is_caught(684, tmp_path, data, "calls.json", lambda o: o["tools"]["search"].update(calls=1))
    none = tmp_path / "none"
    none.mkdir()
    assert solve(684, none, {"runs": [{"id": "r", "calls": []}]}, "calls.json")["calls_per_run"] == {"r": 0}


def test_685_edges_fall_in_the_documented_bands(tmp_path):
    used = {"zero": 0, "quarter": 25, "half": 50, "just": 51, "full": 100, "over": 101}
    data = {"runs": [{"id": k, "role": "r", "used": v, "allocated": 100} for k, v in used.items()]
            + [{"id": "none", "role": "r", "used": 5, "allocated": 0}]}
    out = solve(685, tmp_path, data, "context.json")
    assert out["roles"]["r"] == {"0-25%": 2, "over 25-50%": 1, "over 50-75%": 1, "over 75-100%": 1}
    assert out["zero_capacity"] == ["none"] and out["over_limit"] == ["over"]
    tamper_is_caught(685, tmp_path, data, "context.json", lambda o: o.update(over_limit=[]))


def test_reads_real_recorder_rows(tmp_path, recorder):
    for n, budget in enumerate((2048, 2048, 4096)):
        with flight_recorder.span("local-model", settings=budget) as row:
            row["tokens"] = 100 * (n + 1)
    for _ in range(2):
        flight_recorder.record("gpu:wait", "ok", wait_ms=2000)
    flight_recorder.record("gpu:wait", "refused", wait_ms=9000)
    assert flight_recorder.flush()

    def job(name):
        folder = tmp_path / name
        folder.mkdir()
        return folder

    out = solve(682, job("q"), {"history": "recorder"}, "queue.json")
    assert [round(w["wait_seconds"], 3) for w in out["windows"]] == [2, 2] and out["gave_up_waiting"] == 1
    out = solve(683, job("d"), {"history": "recorder"}, "drift.json")
    assert [c["tool"] for c in out["changes"]] == ["local-model"] and "cannot name" in out["note"]
    calls = job("c")
    out = solve(684, calls, {"history": "recorder"}, "calls.json")
    assert out["tools"]["local-model"]["calls"] == 3 and out["tools"]["local-model"]["tokens"] == 600
    assert out["tools"]["gpu:wait"]["failed"] == 1
    out = solve(685, job("b"), {"history": "recorder", "capacity": {"local-model": 400}}, "context.json")
    assert out["roles"]["local-model"]["over 50-75%"] == 1
    sample = {"device": "this-device", "at": 0, "free_mib": 5}
    out = solve(681, job("s"), {"history": "recorder", "samples": [sample], "freshness_seconds": 60}, "snapshots.json")
    assert [f["unknown_because"] for f in out["failures"]] == ["sample too old"]
    with pytest.raises(Blocked, match="no hardware samples"):
        execute(get_tool("HIVE-681"), {"history": "recorder"}, job("h"))
    with pytest.raises(Blocked, match="no allocated size"):
        execute(get_tool("HIVE-685"), {"history": "recorder"}, job("a"))
    # A row the database does not have must not pass the check.
    db = sqlite3.connect(recorder / "hive.sqlite3")
    db.execute("DELETE FROM flight WHERE tool='local-model'")
    db.commit()
    db.close()
    with pytest.raises(ValueError, match="not in the database"):
        get_tool("HIVE-684").verify({"history": "recorder"}, {}, calls)


@pytest.mark.parametrize("number", [681, 682, 683, 684, 685])
def test_too_little_history_is_said_plainly(tmp_path, recorder, number):
    with pytest.raises(Blocked, match="Too little history"):
        execute(get_tool(f"HIVE-{number}"), {"history": "recorder"}, tmp_path)


def test_recording_switched_off_is_said_plainly(tmp_path, monkeypatch):
    monkeypatch.setenv("HIVE_FLIGHT_ROOT", "off")
    with pytest.raises(Blocked, match="switched off"):
        execute(get_tool("HIVE-684"), {"history": "recorder"}, tmp_path)


@pytest.mark.parametrize("number,damaged,empty", [
    (681, {"failures": [{"id": "f", "device": "d", "at": "yesterday"}], "samples": [{"device": "d", "at": 1}]},
     {"failures": [], "samples": []}),
    (682, {"events": [{"id": "a", "queued": 9, "started": 1}, {"id": "b", "queued": 9, "started": 1}]}, {"events": []}),
    (683, {"before": {"m": 1}, "after": {"m": 2}}, {"before": {}, "after": {}}),
    (684, {"runs": [{"id": "r", "calls": [{}]}]}, {"runs": []}),
    (685, {"runs": [{"id": "r", "role": "p", "used": -1, "allocated": 5}]}, {"runs": []}),
])
def test_damaged_and_empty_inputs_are_refused(tmp_path, number, damaged, empty):
    for data in (damaged, empty, {}, {"history": "somewhere else"}):
        with pytest.raises(BAD):
            execute(get_tool(f"HIVE-{number}"), data, tmp_path)


@pytest.mark.parametrize("number,words", [
    (681, "Show resource use at each failure from this JSON"),
    (682, "Show the queue wait times from this file"),
    (683, "Show what settings changed from this JSON"),
    (684, "How many times was each tool called from this JSON?"),
    (685, "Show the context waste from this JSON"),
])
def test_plain_words_with_a_file(tmp_path, number, words):
    tool = get_tool(f"HIVE-{number}")
    assert unavailable(tool) is None
    spoken(tmp_path, number, words, [tmp_path / tool.example(tmp_path)["source"]])


@pytest.mark.parametrize("number,words", [
    (682, "Show me the queue wait times"),
    (683, "Show me what settings changed"),
    (684, "How many times was each tool called?"),
])
def test_plain_words_read_the_recorder(tmp_path, recorder, number, words):
    for _ in range(2):
        flight_recorder.record("gpu:wait", "ok", wait_ms=10)
    assert flight_recorder.flush()
    spoken(tmp_path, number, words)
