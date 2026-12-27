"""HIVE-621..625 against the checks written in the capability file of 26 Dec 2026."""
import json

import pytest

from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import CheckFailed, execute
from scaffold.capabilities.operations import get_tool
from scaffold.coordinator.test_intent_jobs import client
from scaffold.coordinator.test_operation_intent import job
from scaffold.exec_graph.graph import GraphError, order


def queue(*rows):
    return {"jobs": [{"id": i, "depends": list(d), **({} if m is None else {"minutes": m})} for i, d, m in rows]}


def run(n, data, root):
    receipt = execute(get_tool(f"HIVE-{n}"), data, root)
    return json.loads((root / receipt["files"].popitem()[0]).read_text(encoding="utf-8"))


def test_621_names_the_circle_and_keeps_the_separate_job(tmp_path):
    # "A -> B -> C -> A returns those three edges. A separate job stays available."
    out = run(621, {"graph": queue(("B", "A", 1), ("C", "B", 1), ("A", "C", 1), ("D", "", 1))}, tmp_path)
    assert {(e["first"], e["then"]) for e in out["cycle"]} == {("A", "B"), ("B", "C"), ("C", "A")}
    assert out["can_start_now"] == ["D"]


def test_621_accepts_an_execution_graph_that_graph_py_refuses(tmp_path):
    graph = {"nodes": [{"node_id": "x", "depends_on": ["y"]}, {"node_id": "y", "depends_on": ["x"]}]}
    with pytest.raises(GraphError):
        order(graph)
    assert len(run(621, {"graph": graph}, tmp_path)["cycle"]) == 2


def test_622_batches_clear_prerequisites(tmp_path):
    out = run(622, {"graph": queue(("C", "AB", 1), ("A", "", 1), ("B", "", 1))}, tmp_path)
    assert out["batches"] == [["A", "B"], ["C"]]


def test_623_longest_chain(tmp_path):
    # "Parallel branches of 4 and 7 minutes followed by 2 minutes yield 9 minutes with unlimited workers."
    out = run(623, {"graph": queue(("A", "", 4), ("B", "", 7), ("C", "AB", 2))}, tmp_path)
    assert out["earliest_finish_minutes"] == 9 and out["chain"] == ["B", "C"]


def test_623_never_guesses_a_duration(tmp_path):
    with pytest.raises(Blocked, match="missing for: B"):
        run(623, {"graph": queue(("A", "", 4), ("B", "", None))}, tmp_path)


def test_624_flags_both_consumers_and_leaves_the_renderer(tmp_path):
    graph = queue(("parser", "", 1), ("recipe", ["parser"], 1), ("report job", ["parser"], 1), ("renderer", "", 1))
    out = run(624, {"graph": graph, "changed": ["parser"]}, tmp_path)
    assert [r["job"] for r in out["affected"]] == ["recipe", "report job"]


def test_625_hides_only_the_shortcut(tmp_path):
    out = run(625, {"graph": queue(("A", "", 1), ("B", "A", 1), ("C", "AB", 1))}, tmp_path)
    assert out["hidden"] == [["A", "C"]] and sorted(out["shown"]) == [["A", "B"], ["B", "C"]]


@pytest.mark.parametrize("n", [622, 623, 625])
def test_ordering_tools_explain_a_circle(tmp_path, n):
    with pytest.raises(Blocked, match="circle"):
        run(n, {"graph": queue(("A", "B", 1), ("B", "A", 1))}, tmp_path)


@pytest.mark.parametrize("n", range(621, 626))
@pytest.mark.parametrize("data", [
    {}, {"graph": {"jobs": []}}, {"graph": {}}, {"graph": "absent.json"}, {"graph": "damaged.json"},
    {"graph": queue(("A", "Z", 1))}, {"graph": queue(("A", "", 1), ("A", "", 1))}, {"graph": queue(("A", "", -1))},
], ids=["empty", "no-jobs", "no-list", "absent", "damaged", "unknown-prerequisite", "duplicate", "negative"])
def test_wrong_or_empty_input_writes_nothing(tmp_path, n, data):
    (tmp_path / "damaged.json").write_text('{"jobs": [', encoding="utf-8")
    with pytest.raises((ValueError, OSError)):
        execute(get_tool(f"HIVE-{n}"), dict(data, **({"changed": ["A"]} if data else {})), tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["damaged.json"]


@pytest.mark.parametrize("n,key,wrong", [
    (621, "cycle", []), (622, "batches", [["A"], ["B"], ["C"]]), (623, "earliest_finish_minutes", 13),
    (624, "affected", []), (625, "hidden", []),
])
def test_the_independent_check_rejects_a_wrong_answer(tmp_path, n, key, wrong):
    tool = get_tool(f"HIVE-{n}")
    data = tool.example(tmp_path)
    result = tool.run(data, tmp_path)
    assert tool.verify(data, result, tmp_path)
    path = tmp_path / result["files"][0]
    out = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(dict(out, **{key: wrong})), encoding="utf-8")
    assert not tool.verify(data, result, tmp_path)


@pytest.mark.parametrize("words,n,field,expected", [
    ("Explain why these jobs are waiting on each other", 621, "can_start_now", ["D"]),
    ("Which of these jobs can run together?", 622, "batches", [["A", "B"], ["C"]]),
    ("TEE, how soon can these jobs finish?", 623, "earliest_finish_minutes", 9),
    ("What does changing A affect in these jobs?", 624, "affected", [{"job": "C", "because_of": "A"}]),
    ("Simplify this activity map", 625, "hidden", []),
])
def test_plain_words_through_the_coordinator(client, words, n, field, expected):
    import base64
    rows = [("A", "B", 1), ("B", "A", 1), ("D", "", 1)] if n == 621 else [("A", "", 4), ("B", "", 7), ("C", "AB", 2)]
    attached = {"name": "queue.json", "b64": base64.b64encode(json.dumps(queue(*rows)).encode()).decode()}
    task, data = job(client, words, input_files=[attached])
    assert f"HIVE-{n}" in task["goal"] and json.loads(data)[field] == expected
