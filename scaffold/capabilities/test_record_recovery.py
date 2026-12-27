"""HIVE-626..630 against the checks written in the capability file of 26 Dec 2026."""
import base64
import json

import pytest

from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import execute
from scaffold.capabilities.operations import get_tool
from scaffold.coordinator.test_intent_jobs import client, USER
from scaffold.coordinator.test_operation_intent import job

BASE = [{"id": "a", "name": "Lamp", "state": "ready"}, {"id": "b", "name": "Desk", "state": "ready"},
        {"id": "c", "name": "Old"}]
PHONE = [{"id": "a", "name": "Lamp", "state": "broken"}, BASE[1], {"id": "d", "name": "New"}]


def run(n, data, root):
    receipt = execute(get_tool(f"HIVE-{n}"), data, root)
    out = [json.loads((root / f).read_text(encoding="utf-8")) for f in receipt["files"]]
    return out[0] if len(out) == 1 else out


def packet(root):
    made = root / "made"
    made.mkdir(exist_ok=True)
    result = run(628, {"baseline": BASE, "edited": PHONE}, made)
    (made / "edit-packet.json").unlink()
    return result


def test_626_interior_fragment_finds_the_seeded_record(tmp_path):
    records = [{"id": "run-1", "text": "boot ok E_DEVICE_77QX2_LOST"}, {"id": "run-2", "text": "boot ok"}]
    out = run(626, {"records": records, "fragment": "77QX"}, tmp_path)
    assert out["ids"] == ["run-1"] and out["route"] == "trigram index"


def test_626_short_fragment_goes_elsewhere_and_quotes_are_data(tmp_path):
    records = [{"id": "r", "text": 'say "no" QX'}]
    out = run(626, {"records": records, "fragment": "qx"}, tmp_path)
    assert out["ids"] == ["r"] and out["route"] == "plain scan"
    (tmp_path / "record-matches.json").unlink()
    assert run(626, {"records": records, "fragment": '"no"'}, tmp_path)["ids"] == ["r"]


def test_627_match_near_the_end_is_in_the_excerpt(tmp_path):
    records = [{"id": "long", "text": "filler words. " * 500 + "the coolant pump stalled here."},
               {"id": "other", "text": "nothing"}]
    out = run(627, {"records": records, "query": "coolant pump"}, tmp_path)
    [row] = out["excerpts"]
    assert row["id"] == "long" and "[coolant pump]" in row["passage"] and len(row["passage"]) < 300


def test_628_replay_on_the_baseline_matches_every_row(tmp_path):
    out = run(628, {"baseline": BASE, "edited": PHONE}, tmp_path)
    copy = {r["id"]: r for r in BASE}
    for change in out["changes"]:
        assert copy.get(change["id"]) == change["before"]
        copy.pop(change["id"], None)
        if change["after"]:
            copy[change["id"]] = change["after"]
    assert copy == {r["id"]: r for r in PHONE}


def test_629_two_edits_to_one_field_wait_for_review(tmp_path):
    desktop = [{"id": "a", "name": "Lamp", "state": "loaned"}, BASE[1], BASE[2]]
    before = json.dumps(desktop)
    (tmp_path / "desktop.json").write_text(before, encoding="utf-8")
    out = run(629, {"packet": packet(tmp_path), "desktop": "desktop.json"}, tmp_path)
    assert out["conflicts"] == [{"id": "a", "field": "state", "base": "ready", "incoming": "broken",
                                 "desktop": "loaned"}]
    assert {r["id"] for r in out["safe_to_apply"]} == {"c", "d"}
    assert (tmp_path / "desktop.json").read_text(encoding="utf-8") == before


def test_630_inverse_recovers_the_baseline(tmp_path):
    restored, inverse = run(630, {"packet": packet(tmp_path), "current": PHONE}, tmp_path)
    assert sorted(restored["records"], key=lambda r: r["id"]) == BASE
    assert {c["id"] for c in inverse["changes"]} == {"a", "c", "d"}


@pytest.mark.parametrize("current", [
    [{"id": "a", "name": "Lamp", "state": "repaired"}, BASE[1], PHONE[2]],  # edited again
    [PHONE[0], BASE[1]],                                                   # added row since removed
    PHONE + [{"id": "c", "name": "Remade"}],                               # deleted id reused
], ids=["edited", "removed", "reused"])
def test_630_refuses_to_lose_a_later_edit(tmp_path, current):
    with pytest.raises(Blocked, match="later edit would be lost"):
        run(630, {"packet": packet(tmp_path), "current": current}, tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["made"]


@pytest.mark.parametrize("n,other", [(629, "desktop"), (630, "current")])
def test_damaged_compact_and_foreign_packets_are_refused(tmp_path, n, other):
    good = packet(tmp_path)
    damaged = json.loads(json.dumps(good))
    damaged["changes"][0]["before"]["state"] = "tampered"
    compact = dict(good, changes=[{"id": c["id"], "after": c["after"]} for c in good["changes"]])
    for bad, words in ((damaged, "damaged"), (compact, "compact"), ({"changes": []}, "not a HIVE")):
        with pytest.raises(Blocked, match=words):
            run(n, {"packet": bad, other: PHONE}, tmp_path)


@pytest.mark.parametrize("n,data", [
    (626, {}), (626, {"records": [], "fragment": "abc"}), (626, {"records": [{"id": "x"}], "fragment": "abc"}),
    (626, {"files": [], "fragment": "abc"}), (627, {}), (627, {"records": [{"id": "x", "text": "t"}], "query": ""}),
    (627, {"records": "damaged.json", "query": "a"}), (628, {}), (628, {"baseline": [], "edited": []}),
    (628, {"baseline": [{"name": "no id"}], "edited": []}), (628, {"baseline": "damaged.json", "edited": []}),
    (629, {}), (629, {"packet": "damaged.json", "desktop": []}), (630, {}), (630, {"packet": {}, "current": []}),
])
def test_wrong_or_empty_input_writes_nothing(tmp_path, n, data):
    (tmp_path / "damaged.json").write_text('{"records": [', encoding="utf-8")
    with pytest.raises((ValueError, OSError, Blocked)):
        run(n, data, tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["damaged.json"]


@pytest.mark.parametrize("n,key,wrong", [
    (626, "ids", []), (627, "excerpts", []), (628, "changes", []), (629, "conflicts", []), (630, "records", []),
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


def attach(name, value):
    raw = value if isinstance(value, str) else json.dumps(value)
    return {"name": name, "b64": base64.b64encode(raw.encode()).decode()}


def test_plain_words_search_through_the_coordinator(client):
    log = attach("run.log", "start\nfail E_DEVICE_77QX2_LOST\n")
    task, data = job(client, "Find the error fragment 77QX in this log", input_files=[log])
    assert "HIVE-626" in task["goal"] and json.loads(data)["ids"] == ["run.log"]
    task, data = job(client, 'Show me the passage about "fail" in this log', input_files=[log])
    assert "HIVE-627" in task["goal"] and "[fail]" in json.loads(data)["excerpts"][0]["passage"]


def test_plain_words_journal_through_the_coordinator(client, tmp_path):
    files = [attach("phone.json", PHONE), attach("base.json", BASE)]  # attachment order must not matter
    task, data = job(client, "Make an edit packet from base.json to phone.json", input_files=files)
    made = json.loads(data)
    assert "HIVE-628" in task["goal"] and [c["id"] for c in made["changes"]] == ["a", "c", "d"]
    desktop = [{"id": "a", "name": "Lamp", "state": "loaned"}, BASE[1], BASE[2]]
    task, data = job(client, "Review the edit packet packet.json against desktop.json",
                     input_files=[attach("packet.json", made), attach("desktop.json", desktop)])
    assert "HIVE-629" in task["goal"] and json.loads(data)["conflicts"][0]["desktop"] == "loaned"
    task, data = job(client, "Roll back the session in packet.json on current.json",
                     input_files=[attach("packet.json", made), attach("current.json", PHONE)])
    assert "HIVE-630" in task["goal"] and data[:2] == b"PK"
    refused = client.post("/api/comp/intent/compose", headers=USER, json={
        "text": "Undo the session in packet.json on current.json",
        "input_files": [attach("packet.json", made), attach("current.json", PHONE)]})
    assert refused.status_code == 400  # "undo" is the coordinator's own stop word; it submits nothing
