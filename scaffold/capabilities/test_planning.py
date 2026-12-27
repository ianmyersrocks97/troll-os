"""HIVE-676..680: Ian's written checks, bad inputs, tampered results and plain words."""
import base64
import json

import pytest

from scaffold.coordinator import operation_intent as routing
from scaffold.coordinator.test_intent_jobs import client  # noqa: F401 - pytest fixture
from scaffold.coordinator.test_operation_intent import job
from scaffold.creative.design import ActionError

from .core import Blocked
from .execution import execute
from .operations import get_tool, unavailable

BAD = (ValueError, KeyError, TypeError, Blocked)


def solve(number, root, data, report):
    tool = get_tool(f"HIVE-{number}")
    execute(tool, data, root)  # runs the operation and then its own independent check
    return json.loads((root / report).read_text("utf-8"))


def tamper_is_caught(number, root, data, report, change):
    out = json.loads((root / report).read_text("utf-8"))
    tool, result = get_tool(f"HIVE-{number}"), {"files": [report]}
    assert tool.verify(data, result, root)
    change(out)
    (root / report).write_text(json.dumps(out), "utf-8")
    assert not tool.verify(data, result, root)


def spoken(tmp_path, number, words, files=()):
    """The real coordinator path: words and attached files -> plan -> approved run."""
    attached = [{"name": p.name, "b64": base64.b64encode(p.read_bytes()).decode()} for p in files]
    recipe = routing.resolve_request(words, {"input_files": attached} if attached else {})
    assert recipe["params"]["key"] == f"HIVE-{number}", recipe
    assert f"HIVE-{number}" in routing.describe(recipe["params"])
    out = tmp_path / "published"
    out.mkdir()
    assert routing.run(recipe["params"], out, lambda: False).stat().st_size > 0


JOBS = {"jobs": [{"id": n, "stages": [{"resource": "cpu", "seconds": 5}, {"resource": "gpu", "seconds": 5}]}
                 for n in ("one", "two")]}


def test_676_two_small_passages_beat_one_large(tmp_path):
    data = {"token_cap": 10, "passages": [{"id": "long", "tokens": 9, "score": 10},
                                          {"id": "a", "tokens": 5, "score": 6}, {"id": "b", "tokens": 5, "score": 6}]}
    out = solve(676, tmp_path, data, "passages.json")
    assert out["chosen"] == ["a", "b"] and out["tokens"] == 10 and out["status"] == "optimal"
    tamper_is_caught(676, tmp_path, data, "passages.json", lambda o: o.update(chosen=["long"], score=10))


def test_677_phone_without_runtime_gets_no_job(tmp_path):
    data = {"jobs": [{"id": "asr", "needs": ["whisper"]}, {"id": "cut", "needs": ["ffmpeg"]}],
            "workers": [{"id": "phone", "has": ["ffmpeg"], "cost": {"asr": 1, "cut": 50}},
                        {"id": "desk", "has": ["whisper", "ffmpeg"], "cost": {"asr": 90, "cut": 1}}]}
    out = solve(677, tmp_path, data, "assignment.json")
    assert out["assigned"] == {"asr": "desk", "cut": "phone"} and out["total_cost"] == 140
    tamper_is_caught(677, tmp_path, data, "assignment.json",
                     lambda o: o.update(assigned={"asr": "phone", "cut": "desk"}, total_cost=2))


def test_678_stages_overlap_across_jobs_without_double_booking(tmp_path):
    out = solve(678, tmp_path, JOBS, "reservations.json")
    assert out["finish"] == 15 and out["one_at_a_time"] == 20 and out["status"] == "optimal"
    slots = out["slots"]
    assert any(a["resource"] == "cpu" and b["resource"] == "gpu" and a["job"] != b["job"]
               and a["start"] < b["finish"] and b["start"] < a["finish"] for a in slots for b in slots)

    def double_book(o):
        first, second = [s for s in o["slots"] if s["resource"] == "gpu"]
        second.update(start=first["start"], finish=first["finish"])

    tamper_is_caught(678, tmp_path, JOBS, "reservations.json", double_book)


def test_679_two_drives_oversize_flagged_and_better_than_first_fit(tmp_path):
    items = [{"id": f"f{n}", "size": s} for n, s in enumerate((6, 6, 4, 4, 11))]
    data = {"capacity": 10, "items": items}
    out = solve(679, tmp_path, data, "drives.json")
    assert out["count"] == 2 and out["oversize"] == ["f4"]
    tamper_is_caught(679, tmp_path, data, "drives.json", lambda o: o.update(oversize=[]))
    hard = tmp_path / "hard"
    hard.mkdir()
    # first-fit needs three drives here; two are enough
    out = solve(679, hard, {"capacity": 12, "items": [{"id": f"f{n}", "size": s}
                                                      for n, s in enumerate((6, 5, 4, 3, 3, 3))]}, "drives.json")
    assert out["count"] == 2


def test_680_keeps_the_higher_penalty_and_the_required_stop(tmp_path):
    stops = [{"id": "low", "visit_minutes": 2, "required": False, "penalty": 1},
             {"id": "high", "visit_minutes": 2, "required": False, "penalty": 9}]
    data = {"allowance_minutes": 25, "travel_minutes": [[0, 10, 10], [10, 0, 10], [10, 10, 0]], "stops": stops}
    out = solve(680, tmp_path, data, "errands.json")
    assert out["route"] == ["high"] and out["deferred"] == ["low"] and out["minutes"] == 22
    tamper_is_caught(680, tmp_path, data, "errands.json",
                     lambda o: o.update(route=["low"], deferred=["high"]))
    must = tmp_path / "must"
    must.mkdir()
    stops[0]["required"] = True
    assert solve(680, must, data, "errands.json")["route"] == ["low"]
    data["allowance_minutes"] = 5
    with pytest.raises(Blocked, match="No plan satisfies"):
        execute(get_tool("HIVE-680"), data, must)


@pytest.mark.parametrize("number,damaged,empty", [
    (676, {"token_cap": 10, "passages": [{"id": "a", "tokens": -1, "score": 1}]}, {"token_cap": 10, "passages": []}),
    (677, {"jobs": [{"id": "a"}], "workers": []}, {"jobs": [], "workers": []}),
    (678, {"jobs": [{"id": "a", "stages": [{"resource": "cpu", "seconds": 1.5}]}]}, {"jobs": []}),
    (679, {"capacity": 0, "items": [{"id": "a", "size": 1}]}, {"capacity": 10, "items": []}),
    (680, {"allowance_minutes": 9, "travel_minutes": [[0]], "stops": [
        {"id": "a", "visit_minutes": 1, "required": False, "penalty": 1}]},
     {"allowance_minutes": 9, "travel_minutes": [[0]], "stops": []}),
])
def test_damaged_and_empty_inputs_are_refused(tmp_path, number, damaged, empty):
    (tmp_path / "broken.json").write_text('{"passages": [', "utf-8")
    for data in (damaged, empty, {}, {"source": "broken.json"}, {"source": "missing.json"}):
        with pytest.raises((*BAD, FileNotFoundError)):
            execute(get_tool(f"HIVE-{number}"), data, tmp_path)


@pytest.mark.parametrize("number,words", [
    (676, "Pick the best passages under 10 tokens from this JSON"),
    (677, "Please assign these jobs to my devices from this JSON."),
    (678, "Can you schedule these pipeline jobs from this JSON?"),
    (679, "Pack these files onto drives from this JSON"),
    (680, "Plan my errands from this JSON"),
])
def test_plain_words_run_through_the_coordinator(tmp_path, number, words):
    tool = get_tool(f"HIVE-{number}")
    assert unavailable(tool) is None
    name = tool.example(tmp_path)["source"]
    spoken(tmp_path, number, words, [tmp_path / name])


def test_plain_words_without_the_file_select_nothing():
    with pytest.raises(ActionError):
        routing.resolve_request("HIVE-676", {})


def test_plain_words_through_the_server_need_approval_and_download(client, tmp_path):
    body = {"token_cap": 10, "passages": [{"id": "secretpassage", "tokens": 5, "score": 6}]}
    attached = [{"name": "p.json", "b64": base64.b64encode(json.dumps(body).encode()).decode()}]
    _, content = job(client, "Pick the best passages under 10 tokens from this JSON",
                     input_files=attached, hidden=("secretpassage",))
    assert json.loads(content)["chosen"] == ["secretpassage"]
