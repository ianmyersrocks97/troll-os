"""Private Keep as tool and seasonal discovery, independent of the promotion score."""
from contextlib import closing
import json

from fastapi import HTTPException
import pytest

from scaffold.coordinator import circles as c
from scaffold.coordinator.community_packs import DAY
from scaffold.coordinator.task_store import TaskStore
from scaffold.coordinator.test_circles import ROSE, _do, _join, _receipt, _run, _seed, clock


def view(tasks, pid):
    return c.view(tasks.for_intents(pid), pid)


def keep(tasks, pid, tid):
    return _do(tasks, pid, "keep", task_id=tid)["draft_id"]


def test_private_draft_has_no_group_no_payload_and_no_delegation(tmp_path, clock):
    with closing(TaskStore(tmp_path)) as ts:
        source = _receipt(ts, "origin")["id"]
        draft = keep(ts, "origin", source)
        assert keep(ts, "origin", source) == draft
        owner = view(ts, "origin")
        assert owner["items"] == owner["circles"] == []
        assert owner["shareable"][0]["kept_id"] == draft and owner["drafts"][0]["item_id"] == draft
        assert not owner["drafts"][0]["tried"] and owner["drafts"][0]["available"]
        data = json.dumps(ts.store.get(c.KEY))
        assert all(raw not in data for raw in (source, "private fixture", "private.png", "/home/private", "task_id"))
        other = view(ts, "other")
        assert other["drafts"] == other["shareable"] == [] and draft not in json.dumps(other)
        for cmd in ("prepare", "discard", "discover", "flag"):
            with pytest.raises(PermissionError):
                _do(ts, "other", cmd, item_id=draft, **({"circle_id": ""} if cmd == "prepare" else {}))
        with pytest.raises(ValueError):
            keep(ts, "other", source)
        cid = _do(ts, "origin", "create", name="Studio")["circle_id"]
        for cmd in ("extend", "prepare", "discover", "flag", "curate", "pause"):
            with pytest.raises(PermissionError):
                _do(ts, "origin", cmd, item_id=draft, **({"circle_id": cid} if cmd in ("extend", "prepare") else {}))
        shared = _do(ts, "origin", "share", task_id=source, circle_id=cid)["item_id"]
        assert shared != draft
        _join(ts, cid, "member")
        assert [row["item_id"] for row in view(ts, "member")["items"]] == [shared]
        assert draft not in json.dumps(view(ts, "member"))
        pending = _do(ts, "origin", "prepare", circle_id="", item_id=draft)
        _do(ts, "origin", "discard", item_id=draft)
        with pytest.raises(ValueError):
            c.verify_circle_use(ts, "origin", pending["use_id"], pending["recipe"])
        assert draft not in json.dumps(ts.store.get(c.KEY))
        assert view(ts, "member")["items"][0]["available"]
        assert ts.for_intents("origin").get_task(source)["state"] == "done"


def test_private_drafts_cannot_repackage_shared_runs_or_evade_a_hold(tmp_path, clock):
    with closing(TaskStore(tmp_path)) as ts:
        cid, iid, source = _seed(ts)
        copy = _run(ts, "recipient", cid, iid, clock)
        with pytest.raises(ValueError):
            keep(ts, "recipient", copy["id"])
        draft = keep(ts, "origin", source)
        pending = _do(ts, "origin", "prepare", item_id=draft, circle_id="")
        _do(ts, "recipient", "flag", item_id=iid)
        assert not view(ts, "origin")["drafts"][0]["available"]
        with pytest.raises(ValueError):
            keep(ts, "origin", source)
        with pytest.raises(PermissionError):
            _do(ts, "origin", "prepare", item_id=draft, circle_id="")
        _do(ts, "recipient", "unflag", item_id=iid)
        assert view(ts, "origin")["drafts"][0]["available"]
        with pytest.raises(ValueError):
            c.verify_circle_use(ts, "origin", pending["use_id"], pending["recipe"])
        # A second share still needs the intact, authenticated original output.
        ts.store.set("intent/output/" + source, "YQ==")
        with pytest.raises(HTTPException):
            _do(ts, "origin", "share", task_id=source, circle_id=cid)
        with pytest.raises(HTTPException):
            keep(ts, "origin", source)


def test_short_and_solo_trials_are_private_and_distinct_from_adoption(tmp_path, clock):
    with closing(TaskStore(tmp_path)) as ts:
        cid, iid, source = _seed(ts)
        draft = keep(ts, "origin", source)
        replay = _run(ts, "origin", "", draft, clock, 1)
        assert view(ts, "origin")["progress"] == {"tool": 1, "cosmetic": 0}
        assert view(ts, "origin")["drafts"][0]["tried"] and view(ts, "origin")["items"][0]["tried"]
        assert view(ts, "recipient")["progress"] == {"tool": 0, "cosmetic": 0}
        assert not view(ts, "recipient")["items"][0]["tried"]
        _run(ts, "origin", cid, iid, clock)
        assert view(ts, "origin")["progress"]["tool"] == 1
        with pytest.raises(ValueError):
            keep(ts, "origin", replay["id"])
        _run(ts, "recipient", cid, iid, clock, c.MIN_USE_MS - 1)
        assert view(ts, "recipient")["progress"]["tool"] == 1
        assert view(ts, "origin")["items"][0]["metrics"]["circle_adoptions"] == 0
        saved = ts.store.get(c.KEY)["progress"]
        for entry in saved.values():
            assert set(entry) == {"season", "seen"} and len(entry["seen"]) == 1
            assert all(key.startswith("sha256:") for key in entry["seen"])
        assert all(value not in json.dumps(saved) for value in (iid, cid, draft, replay["id"], "petal", "private"))
        _do(ts, "recipient", "leave", circle_id=cid)
        assert view(ts, "recipient")["progress"]["tool"] == 0
        assert view(ts, "origin")["progress"]["tool"] == 1
    with closing(TaskStore(tmp_path)) as ts:
        assert view(ts, "origin")["progress"]["tool"] == 1
        clock[0] += 100 * DAY
        assert view(ts, "origin")["progress"] == {"tool": 0, "cosmetic": 0}
        _do(ts, "origin", "refresh")
        assert ts.store.get(c.KEY)["progress"] == {}
        assert view(ts, "origin")["drafts"][0]["available"]


def test_idle_review_or_badge_never_produces_a_trial_or_promotion(tmp_path, clock):
    with closing(TaskStore(tmp_path)) as ts:
        cid, iid, _ = _seed(ts)
        style = _do(ts, "origin", "style", circle_id=cid, glyph="star", accent="#314D65")["item_id"]
        _do(ts, "recipient", "equip", circle_id=cid, item_id=style)
        idle = _do(ts, "recipient", "prepare", circle_id=cid, item_id=iid)
        clock[0] += c.MIN_USE_MS + 90_000
        _do(ts, "recipient", "refresh")
        assert view(ts, "recipient")["progress"] == {"tool": 0, "cosmetic": 0}
        assert all(not item["events"] for item in ts.store.get(c.KEY)["items"].values())
        clock[0] += c.TICKET_MS
        with pytest.raises(ValueError):
            c.verify_circle_use(ts, "recipient", idle["use_id"], idle["recipe"])
        _do(ts, "recipient", "refresh")
        assert not ts.store.get(c.KEY)["uses"]
        assert not any(view(ts, "recipient")["progress"].values())
        # Review duration is wall time from prepare. Only a finished job counts.
        _run(ts, "recipient", cid, iid, clock, c.MIN_USE_MS)
        assert view(ts, "recipient")["progress"] == {"tool": 1, "cosmetic": 1}
        assert all(item["events"][0]["duration_ms"] == c.MIN_USE_MS
                   for item in ts.store.get(c.KEY)["items"].values())


def test_community_free_tracks_link_both_kinds_without_fabricating_a_membership(tmp_path, clock):
    with closing(TaskStore(tmp_path)) as ts:
        cid, iid, _ = _seed(ts)
        style = _do(ts, "origin", "style", circle_id=cid, glyph="hexagon", accent="#CC3366")["item_id"]
        groups = [(cid, "recipient")]
        for i in range(4):
            extra = _do(ts, "origin", "create", name=f"Group {i}")["circle_id"]
            for key in (iid, style):
                _do(ts, "origin", "extend", circle_id=extra, item_id=key)
            _join(ts, extra, f"user{i}")
            groups.append((extra, f"user{i}"))
        for group, actor in groups:
            _do(ts, actor, "equip", circle_id=group, item_id=style)
            _run(ts, actor, group, iid, clock)
        clock[0] += 7 * DAY
        for group, actor in groups[:3]:
            _run(ts, actor, group, iid, clock)
        for key in (iid, style):
            _do(ts, "origin", "discover", item_id=key)
        public = view(ts, "other")
        assert public["tracks"] == {"tool": [iid], "cosmetic": [style]} and not public["circles"]
        assert not any(row["tried"] for row in public["items"])
        _do(ts, "other", "equip", item_id=style, circle_id="")
        _run(ts, "other", "", iid, clock)
        public = view(ts, "other")
        assert public["progress"] == {"tool": 1, "cosmetic": 1}
        assert public["equipped_circle"] == "" and all(row["tried"] for row in public["items"])
        assert all(row["metrics"]["circle_adoptions"] == 5 for row in view(ts, "origin")["items"])
        assert not view(ts, "origin")["progress"]["tool"]
        _do(ts, "other", "flag", item_id=style)
        assert view(ts, "other")["progress"]["cosmetic"] == 0
        assert not view(ts, "other")["tracks"]["cosmetic"]
        _do(ts, "other", "unflag", item_id=style)
        assert view(ts, "other")["progress"]["cosmetic"] == 1
        clock[0] += 100 * DAY
        public = view(ts, "other")
        assert public["tracks"] == {"tool": [iid], "cosmetic": [style]}
        assert all(row["returning"] and not row["tried"] for row in public["items"])
        assert not public["store_enabled"]


def test_more_than_twelve_eligible_versions_rotate_ties_and_retain_library(tmp_path, clock):
    # Ranking fixture. Promotion criteria are independently exercised above.
    with closing(TaskStore(tmp_path)) as ts:
        cid = _do(ts, "origin", "create", name="Studio")["circle_id"]
        for i in range(16):
            recipe = {**ROSE, "params": {**ROSE["params"], "petal_count": 10 + i}}
            tid = _receipt(ts, "origin", recipe)["id"]
            _do(ts, "origin", "share", circle_id=cid, task_id=tid)
        graph = ts.store.get(c.KEY)
        for item in graph["items"].values():
            item.update(discovery=True, communal_since=clock[0])
        ts.store.set(c.KEY, graph)
        first = view(ts, "other")
        assert len(first["tracks"]["tool"]) == 12 and len(first["items"]) == 16
        assert view(ts, "other")["tracks"] == first["tracks"]
        clock[0] += 100 * DAY
        later = view(ts, "other")
        assert later["tracks"]["tool"] != first["tracks"]["tool"]
        assert len(later["tracks"]["tool"]) == 12 and len(later["items"]) == 16
        assert all(row["tier"] == "communal" and row["available"] and row["returning"] for row in later["items"])


def test_solo_badge_stays_private_and_can_be_shared_separately(tmp_path, clock):
    with closing(TaskStore(tmp_path)) as ts:
        source = _receipt(ts, "origin")["id"]
        tool = keep(ts, "origin", source)
        style = {"glyph": "flower", "accent": "#3271af"}
        badge = _do(ts, "origin", "keep_badge", **style)["draft_id"]
        assert _do(ts, "origin", "keep_badge", **style)["draft_id"] == badge
        first = view(ts, "origin")
        assert first["items"] == first["circles"] == []
        assert [row["item_id"] for row in first["drafts"]] == [tool]
        assert first["private_badges"][0]["item_id"] == badge and first["private_badges"][0]["accent"] == "#3271AF"
        for bad in ({"glyph": "thing"}, {"accent": "#fffff"}, {"circle_id": "secret"}):
            with pytest.raises(ValueError):
                _do(ts, "origin", "keep_badge", **{**style, **bad})
        with pytest.raises(PermissionError):
            _do(ts, "other", "equip", circle_id="", item_id=badge)
        with pytest.raises(PermissionError):
            _do(ts, "origin", "prepare", circle_id="", item_id=badge)
        with pytest.raises(PermissionError):
            _do(ts, "origin", "equip", circle_id="", item_id=tool)
        _do(ts, "origin", "equip", circle_id="", item_id=badge)
        assert view(ts, "origin")["progress"] == {"tool": 0, "cosmetic": 0}
        _run(ts, "origin", "", tool, clock, 2)
        page = view(ts, "origin")
        assert page["progress"] == {"tool": 1, "cosmetic": 1}
        assert page["private_badges"][0]["tried"] and page["equipped"] == badge
        assert not view(ts, "other")["private_badges"] and badge not in json.dumps(view(ts, "other"))
        assert all(not row["events"] for row in ts.store.get(c.KEY)["items"].values())
        cid = _do(ts, "origin", "create", name="Studio")["circle_id"]
        _join(ts, cid, "other")
        assert view(ts, "other")["items"] == []
        shared = _do(ts, "origin", "style", circle_id=cid, **style)["item_id"]
        assert shared != badge and view(ts, "other")["items"][0]["item_id"] == shared
        assert view(ts, "origin")["progress"]["cosmetic"] == 1
        _do(ts, "origin", "discard", item_id=badge)
        owner = view(ts, "origin")
        assert owner["equipped"] is None and not owner["private_badges"]
        assert view(ts, "other")["items"][0]["available"]
