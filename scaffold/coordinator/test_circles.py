"""Routes, canonical receipts, cross-profile reuse, promotion and offline arithmetic."""
from __future__ import annotations

import base64
from contextlib import closing
from dataclasses import FrozenInstanceError
import hashlib
import json

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from scaffold.coordinator import circles as c
from scaffold.coordinator.community_packs import DAY, digest, preview_balance, preview_credits
from scaffold.coordinator.task_store import TaskStore


ROSE = {"version": 1, "action": "illustration", "params": {"petal_count": 14, "petal_color": "#C81D25"}}


def _receipt(tasks, pid, recipe=ROSE, *, ticket=None, output=True, stamp=None):
    """Synthetic canonical data for policy tests only. The browser journey exercises the real runner."""
    tid = c._id("task")
    data = b"private fixture"
    row = {"id": tid, "kind": "intent", "profile_id": pid, "state": "done",
           "created": c.now_ms() if stamp is None else stamp, "recipe": recipe, "circle_use_id": ticket,
           "goal": "Private draft in /home/private", "authorized": [],
           "outputs": [{"id": "file", "name": "private.png", "bytes": len(data),
                        "sha256": hashlib.sha256(data).hexdigest(), "type": "image/png"}] if output else []}
    if output:
        tasks.store.set("intent/output/" + tid, base64.b64encode(data).decode("ascii"))
    tasks.store.set("task/" + tid, row)
    key = "intent/index/" + pid
    tasks.store.set(key, tasks.store.get(key, []) + [tid])
    return row


def _do(tasks, pid, action, **values):
    tasks.for_intents(pid)
    tasks.store.db.execute("BEGIN IMMEDIATE")
    with tasks.store.db:
        return c.change(tasks, pid, {"action": action, **values})


def _join(tasks, cid, pid):
    code = _do(tasks, "origin", "invite", circle_id=cid)["code"]
    assert code not in json.dumps(tasks.store.get(c.KEY))
    _do(tasks, pid, "join", code=code)
    with pytest.raises(ValueError, match="invalid"):
        _do(tasks, "outsider", "join", code=code)


def _seed(tasks):
    cid = _do(tasks, "origin", "create", name="Workshop")["circle_id"]
    tid = _receipt(tasks, "origin")["id"]
    iid = _do(tasks, "origin", "share", circle_id=cid, task_id=tid)["item_id"]
    _join(tasks, cid, "recipient")
    return cid, iid, tid


def _run(tasks, pid, cid, iid, clock, duration=c.MIN_USE_MS):
    prep = _do(tasks, pid, "prepare", item_id=iid, circle_id=cid)
    uid = prep["use_id"]
    c.verify_circle_use(tasks, pid, uid, prep["recipe"])
    clock[0] += duration
    tasks.store.db.execute("BEGIN IMMEDIATE")
    with tasks.store.db:
        task = _receipt(tasks, pid, ticket=uid)
        c.finish_circle_use(tasks, pid, task)
    return task


@pytest.fixture
def clock(monkeypatch):
    clock = [1_790_000_000_000]
    monkeypatch.setattr(c, "now_ms", lambda: clock[0])
    return clock


def test_no_shared_private_fields_unverified_sources_or_code(tmp_path, clock):
    with closing(TaskStore(tmp_path)) as tasks:
        cid, iid, tid = _seed(tasks)
        page = c.view(tasks.for_intents("recipient"), "recipient")
        assert page["items"][0]["item_id"] == iid
        assert page["shareable"] == []
        for value in ("private.png", "/home/private", "origin", hashlib.sha256(b"private fixture").hexdigest(), tid):
            assert value not in json.dumps(page)
        assert c.view(tasks.for_intents("outsider"), "outsider")["items"] == []
        with pytest.raises(ValueError):
            _do(tasks, "recipient", "share", task_id=tid, circle_id=cid)
        with pytest.raises(PermissionError):
            _do(tasks, "outsider", "prepare", circle_id=cid, item_id=iid)
        with pytest.raises(PermissionError):
            _do(tasks, "recipient", "invite", circle_id=cid)
        with pytest.raises(PermissionError):
            _do(tasks, "recipient", "discover", item_id=iid)
        for recipe in ({**ROSE, "path": "private"}, {**ROSE, "action": "shell"},
                       {**ROSE, "params": {**ROSE["params"], "petal_count": True}},
                       {**ROSE, "params": {**ROSE["params"], "petal_color": "url(file:///private)"}},
                       {"action": "prepare_brief", "version": 1, "params": {"text": "private"}}):
            with pytest.raises(ValueError):
                _do(tasks, "origin", "share", task_id=_receipt(tasks, "origin", recipe)["id"], circle_id=cid)
        with pytest.raises(ValueError):
            _do(tasks, "origin", "share", task_id=_receipt(tasks, "origin", output=False)["id"], circle_id=cid)
        altered = _receipt(tasks, "origin")["id"]
        tasks.store.set("intent/output/" + altered, "bm90LWl0")
        with pytest.raises(HTTPException) as err:
            _do(tasks, "origin", "share", task_id=altered, circle_id=cid)
        assert err.value.status_code == 409
        with pytest.raises(ValueError):
            _do(tasks, "origin", "share", circle_id=cid, task_id=tid, recipe=ROSE)
        with pytest.raises(ValueError):
            _do(tasks, "origin", "style", circle_id=cid, glyph="star", accent="expression(x)")
        assert len(c.view(tasks.for_intents("origin"), "origin")["shareable"]) == 1
    with closing(TaskStore(tmp_path)) as reloaded:
        assert c.view(reloaded.for_intents("recipient"), "recipient")["items"][0]["item_id"] == iid


def test_approval_revocation_timeout_and_provenance(tmp_path, clock):
    with closing(TaskStore(tmp_path)) as tasks:
        cid, iid, _ = _seed(tasks)
        def prepare():
            return _do(tasks, "recipient", "prepare", circle_id=cid, item_id=iid)["use_id"]

        uid = prepare()
        c.verify_circle_use(tasks, "recipient", uid, ROSE)
        for pid, ticket, recipe in [("origin", uid, ROSE), ("recipient", "anything", ROSE),
                                    ("recipient", uid, {**ROSE, "action": "game"})]:
            with pytest.raises(ValueError):
                c.verify_circle_use(tasks, pid, ticket, recipe)
        clock[0] += c.TICKET_MS
        with pytest.raises(ValueError):
            c.verify_circle_use(tasks, "recipient", uid, ROSE)
        uid = prepare()
        _do(tasks, "origin", "pause", item_id=iid)
        _do(tasks, "origin", "resume", item_id=iid)
        with pytest.raises(ValueError):
            c.verify_circle_use(tasks, "recipient", uid, ROSE)
        _do(tasks, "recipient", "flag", item_id=iid)
        with pytest.raises(PermissionError):
            prepare()
        _do(tasks, "origin", "unflag", item_id=iid)
        with pytest.raises(PermissionError):
            prepare()
        _do(tasks, "recipient", "unflag", item_id=iid)
        uid = prepare()
        _do(tasks, "recipient", "leave", circle_id=cid)
        _join(tasks, cid, "recipient")
        with pytest.raises(ValueError):
            c.verify_circle_use(tasks, "recipient", uid, ROSE)
        uid = prepare()
        graph = tasks.store.get(c.KEY)
        graph["items"][iid]["record"]["license_boundary"] = "open"
        tasks.store.set(c.KEY, graph)
        with pytest.raises(ValueError):
            c.verify_circle_use(tasks, "recipient", uid, ROSE)
        assert not c.view(tasks, "recipient")["items"][0]["available"]


def test_only_one_successful_approved_run_can_credit_a_tool_and_worn_badge(tmp_path, clock):
    with closing(TaskStore(tmp_path)) as tasks:
        cid, iid, _ = _seed(tasks)
        badge = _do(tasks, "origin", "style", circle_id=cid, glyph="star", accent="#ADD8E6")["item_id"]
        _do(tasks, "recipient", "equip", item_id=badge, circle_id=cid)
        _run(tasks, "recipient", cid, iid, clock, c.MIN_USE_MS - 1)
        _run(tasks, "origin", cid, iid, clock)
        assert all(not i["events"] for i in tasks.store.get(c.KEY)["items"].values())
        stale = _do(tasks, "recipient", "prepare", item_id=iid, circle_id=cid)
        for override in ({"output": False}, {"stamp": clock[0] - 1}, {"recipe": {**ROSE, "action": "film"}}):
            with pytest.raises(ValueError):
                tasks.store.db.execute("BEGIN IMMEDIATE")
                with tasks.store.db:
                    task = _receipt(tasks, "recipient", ticket=stale["use_id"], **override)
                    c.finish_circle_use(tasks, "recipient", task)
            with pytest.raises(KeyError):
                tasks.get_task(task["id"])
        task = _run(tasks, "recipient", cid, iid, clock)
        with pytest.raises(ValueError):
            tasks.store.db.execute("BEGIN IMMEDIATE")
            with tasks.store.db:
                c.finish_circle_use(tasks, "recipient", task)
        with pytest.raises(ValueError):
            _do(tasks, "recipient", "share", circle_id=cid, task_id=task["id"])
        _run(tasks, "recipient", cid, iid, clock)
        graph = tasks.store.get(c.KEY)
        for item in graph["items"].values():
            assert len(item["events"]) == 1
            assert set(item["events"][0]) == {"who", "circle", "at", "duration_ms"}
        assert task["id"] not in json.dumps(graph)
        _do(tasks, "origin", "curate", item_id=badge)
        with pytest.raises(ValueError):
            _do(tasks, "origin", "curate", item_id=iid)
        clock[0] += 14 * DAY
        _do(tasks, "origin", "refresh")
        assert all(not i["events"] for i in tasks.store.get(c.KEY)["items"].values())


def test_five_distinct_circles_retention_consent_holds_and_season(tmp_path, clock):
    with closing(TaskStore(tmp_path)) as tasks:
        root, iid, _ = _seed(tasks)
        pairs = [(root, "recipient")]
        for number in range(1, 5):
            cid = _do(tasks, "origin", "create", name="Club " + str(number))["circle_id"]
            _do(tasks, "origin", "extend", circle_id=cid, item_id=iid)
            pid = "member_" + str(number)
            _join(tasks, cid, pid)
            pairs.append((cid, pid))
        for cid, pid in pairs:
            _run(tasks, pid, cid, iid, clock)
        clock[0] += 7 * DAY
        for cid, pid in pairs[:3]:
            _run(tasks, pid, cid, iid, clock)
        def outsider():
            return c.view(tasks.for_intents("other"), "other")
        assert outsider()["items"] == []
        _do(tasks, "origin", "discover", item_id=iid)
        assert outsider()["tracks"] == {"tool": [iid], "cosmetic": []}
        assert not outsider()["store_enabled"]
        row = c.view(tasks.for_intents("origin"), "origin")["items"][0]
        assert row["metrics"]["independent_circles"] == 5
        assert row["metrics"]["retention_14d"] == .60
        assert row["metrics"]["active_promotion_score"] == 3
        assert not row["store_usage_met"]
        assert "Workshop" not in json.dumps(outsider())
        earned = row["communal_since"]
        # No recent events can qualify the version again. Clearing a temporary hold
        # must restore its already-earned date and visibility without requalifying.
        clock[0] += 30 * DAY
        _do(tasks, "other", "flag", item_id=iid)
        assert not outsider()["tracks"]["tool"] and outsider()["items"][0]["reported"]
        held = c.view(tasks.for_intents("origin"), "origin")["items"][0]
        assert held["tier"] == "communal" and held["communal_since"] == earned and not held["available"]
        assert not c.view(tasks.for_intents("another"), "another")["items"]
        _do(tasks, "other", "unflag", item_id=iid)
        assert outsider()["tracks"]["tool"] == [iid]
        assert c.view(tasks.for_intents("origin"), "origin")["items"][0]["communal_since"] == earned
        _do(tasks, "origin", "pause", item_id=iid)
        _do(tasks, "origin", "resume", item_id=iid)
        assert c.view(tasks.for_intents("origin"), "origin")["items"][0]["communal_since"] == earned
        clock[0] += 95 * DAY
        _do(tasks, "origin", "refresh")
        assert outsider()["items"][0]["tier"] == "communal"
        _do(tasks, "other", "flag", item_id=iid)
        _do(tasks, "origin", "private", item_id=iid)
        assert outsider()["items"] == []
        item = tasks.store.get(c.KEY)["items"][iid]
        assert item["communal_since"] is None and not item["reports"]


@pytest.mark.parametrize("operation", ["leave", "remove", "unshare"])
def test_orphaned_reports_never_leak_shares_or_permanently_freeze_creator(tmp_path, clock, operation):
    with closing(TaskStore(tmp_path)) as tasks:
        cid, iid, _ = _seed(tasks)
        _do(tasks, "recipient", "flag", item_id=iid)
        actor = tasks.store.get(c.KEY)["actors"]["recipient"]
        if operation == "leave":
            _do(tasks, "recipient", "leave", circle_id=cid)
        elif operation == "remove":
            _do(tasks, "origin", "remove", circle_id=cid, member=actor)
        else:
            _do(tasks, "origin", "unshare", circle_id=cid, item_id=iid)
        assert c.view(tasks.for_intents("recipient"), "recipient")["items"] == []
        with pytest.raises(PermissionError):
            _do(tasks, "recipient", "unflag", item_id=iid)
        assert not tasks.store.get(c.KEY)["items"][iid]["reports"]
        assert c.view(tasks.for_intents("origin"), "origin")["items"][0]["available"]


def test_community_discovery_cannot_substitute_for_a_circle_share(tmp_path, clock):
    with closing(TaskStore(tmp_path)) as tasks:
        cid, iid, _ = _seed(tasks)
        badge = _do(tasks, "origin", "style", circle_id=cid, glyph="star", accent="#ACDEFA")["item_id"]
        graph = tasks.store.get(c.KEY)
        for item in graph["items"].values():
            item.update(discovery=True, communal_since=clock[0] - 30 * DAY)
        tasks.store.set(c.KEY, graph)
        unrelated = _do(tasks, "recipient", "create", name="Unrelated")["circle_id"]
        for action, target in [("prepare", iid), ("equip", badge)]:
            with pytest.raises(PermissionError):
                _do(tasks, "recipient", action, item_id=target, circle_id=unrelated)
        ticket = _do(tasks, "recipient", "prepare", item_id=iid, circle_id=cid)["use_id"]
        _do(tasks, "recipient", "equip", item_id=badge, circle_id=cid)
        for target in (iid, badge):
            _do(tasks, "origin", "unshare", item_id=target, circle_id=cid)
        assert not tasks.store.get(c.KEY)["uses"] and not tasks.store.get(c.KEY)["equipped"]
        with pytest.raises(ValueError):
            c.verify_circle_use(tasks, "recipient", ticket, ROSE)
        with pytest.raises(PermissionError):
            _do(tasks, "recipient", "prepare", item_id=iid, circle_id=cid)
        fresh = _do(tasks, "recipient", "prepare", item_id=iid, circle_id="")["use_id"]
        c.verify_circle_use(tasks, "recipient", fresh, ROSE)


def test_overlapping_clones_and_shared_users_cannot_promote(tmp_path, clock):
    with closing(TaskStore(tmp_path)) as tasks:
        root, iid, _ = _seed(tasks)
        _do(tasks, "origin", "discover", item_id=iid)
        groups = [root]
        for number in range(5):
            cid = _do(tasks, "origin", "create", name="Clone")["circle_id"]
            _do(tasks, "origin", "extend", circle_id=cid, item_id=iid)
            _join(tasks, cid, "recipient")
            _join(tasks, cid, "user" + str(number))
            groups.append(cid)
        for _ in range(2):
            for cid in groups:
                _run(tasks, "recipient", cid, iid, clock)
            for n, cid in enumerate(groups[1:]):
                _run(tasks, "user" + str(n), cid, iid, clock)
            if _ == 0:
                clock[0] += 7 * DAY
        row = c.view(tasks.for_intents("origin"), "origin")["items"][0]
        assert row["metrics"]["distinct_circles_reached"] == 6
        assert row["metrics"]["independent_circles"] == 1
        assert row["metrics"]["active_promotion_score"] == 0
        assert row["tier"] == "circle"


def test_local_pack_projection_exact_roll_rounding_chargeback_and_hold():
    def asset(iid, creator, weight=1, kind="cosmetic"):
        return {"type": kind, "item_id": iid, "version": "1.0.0", "creator_id": creator,
                "tier": "store", "content_hash": digest(iid), "vetted": True,
                "payout_verified": True, "opted_in": True, "license_verified": True, "rarity_weight": weight}

    pool = [asset("a", "origin"), asset("b", "other", 3), asset("c", "unawarded", 9)]
    opts = dict(bundle_id="pack", bundle_type="rng_pack", items=pool, purchase_id="preview", gross_cents=499,
                processor_fee_cents=45, mandatory_taxes_cents=1, awarded=("a", "b"), roll_count=2, purchased_at=0)
    credits = preview_credits(**opts)
    assert {r.creator_id: r.creator_share_cents for r in credits} == {"origin": 113, "other": 340}
    assert preview_balance(credits * 2, "origin", 14 * DAY - 1, 100)["pending"] == 113
    assert preview_balance(credits, "origin", 14 * DAY, 113)["above_minimum"] is False
    assert preview_balance(credits, "origin", 14 * DAY, 112)["above_minimum"] is True
    assert preview_balance(credits, "origin", 14 * DAY, 0, {credits[0].snapshot})["reversed"] == 113
    with pytest.raises(FrozenInstanceError):
        credits[0].creator_id = "another"
    tool = asset("a", "origin", kind="tool")
    for bad in ({"items": [tool, pool[1]]}, {"items": [{**pool[0], "vetted": False}, pool[1]]},
                {"items": [{**pool[0], "license_verified": False}, pool[1]]}, {"roll_count": 1},
                {"awarded": ("a", "missing")}, {"gross_cents": True}, {"mandatory_taxes_cents": 999}):
        with pytest.raises(ValueError):
            preview_credits(**{**opts, **bad})
    fixed = {**opts, "bundle_type": "set_style", "roll_count": 0, "awarded": (), "items": pool[:2]}
    with pytest.raises(ValueError):
        preview_credits(**fixed, payout_split_bps={"origin": 9998, "other": 1})
    half = preview_credits(**fixed, payout_split_bps={"origin": 5000, "other": 5000})
    assert [r.creator_share_cents for r in half] == [227, 226]
    assert preview_credits(**{**fixed, "bundle_type": "tool_bundle", "items": [tool]})[0].creator_share_cents == 453


def test_mounted_routes_private_auth_guest_replay_and_rollback(tmp_path, monkeypatch):
    from scaffold.coordinator.server import create_app
    html = tmp_path / "desk.html"
    html.write_text("<title>Circles</title>", encoding="utf-8")
    state = tmp_path / "state"
    app = create_app(state, token="circles-user", hive_token="worker", boot_token="boot",
                     html_path=html, use_dbos=False)
    path = "/api/circles"
    user = {"X-HG-Token": "circles-user"}

    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        assert client.get(path).status_code in (401, 403)
        assert client.get(path, headers={"X-HG-Token": "worker"}).status_code == 403
        assert client.get(path, headers={**user, "Origin": "http://other.invalid"}).status_code in (400, 403)
        client.headers.update(user)
        page = client.get(path)
        assert page.status_code == 200, page.text
        assert page.headers["cache-control"] == "no-store" and page.json()["data_class"] == "P0"
        pid = page.json()["profile"]
        generation = page.json()["profile_generation"]
        assert type(generation) is int
        create = {"profile": pid, "action": "create", "name": "Workshop"}
        for invalid in (True, None, 0.0, "0"):
            assert client.post(path, json={**create, "profile_generation": invalid}).status_code == 400
        assert client.post(path, json={**create, "profile": "other"}).status_code == 409
        assert client.post(path, json={**create, "creator_id": "spoofed"}).status_code == 400
        assert client.post(path, json={**create, "action": "finish"}).status_code == 400
        assert client.post(path, json={**create, "name": "../private"}).status_code == 400
        assert client.post(path, content='{"profile":1,"profile":1,"action":"create"}').status_code == 400
        assert client.post(path, content=" " * 2049).status_code == 413
        with monkeypatch.context() as patch:
            from scaffold.coordinator import routes_circles
            real_read = routes_circles.read_json
            async def stopped_while_reading(*args, **kwargs):
                value = await real_read(*args, **kwargs)
                # A transient stop has cleared by the time the command reaches the store.
                app.state.f17_gates.close_motion("stop")
                return value
            patch.setattr(routes_circles, "read_json", stopped_while_reading)
            err = client.post(path, json={**create, "profile_generation": generation})
            assert err.status_code == 423 and err.headers["cache-control"] == "no-store"
            after = client.get(path).json()
            assert after["circles"] == [] and after["profile_generation"] == generation
        with monkeypatch.context() as patch:
            real = c.change
            def switch(*args):
                result = real(*args)
                app.state.f17_gates.profile_changing("test")
                return result
            patch.setattr(c, "change", switch)
            err = client.post(path, json=create)
            assert err.status_code == 409 and err.headers["cache-control"] == "no-store"
            assert client.get(path).json()["circles"] == []
        assert client.post(path, json={**create, "profile_generation": generation}).status_code == 409
        fresh = client.get(path).json()["profile_generation"]
        assert fresh != generation
        created = client.post(path, json={**create, "profile_generation": fresh})
        assert created.status_code == 200, created.text
        cid = created.json()["circle_id"]
        invite = {"action": "invite", "profile": pid, "circle_id": cid}
        code = client.post(path, json=invite).json()["code"]
        assert code not in client.get(path).text
        other = client.post("/api/profiles", json={"name": "Test member"}).json()["profile"]["id"]
        assert client.post("/api/profiles/switch", json={"profile_id": other}).is_success
        assert client.get(path).json()["circles"] == []
        assert client.post(path, json=invite).status_code == 409
        join = {"action": "join", "profile": other, "code": code}
        assert client.post(path, json=join).is_success
        assert client.post(path, json=join).status_code == 400
        assert client.post(path, json={**invite, "profile": other}).status_code == 403
        assert client.get(path).json()["circles"][0]["name"] == "Workshop"
        assert client.post("/api/profiles/guest/enter", json={}).is_success
        assert client.get(path).status_code == 403
        assert client.post(path, json=join).status_code == 403
        assert client.post("/api/profiles/guest/exit", json={}).is_success
        from scaffold.harmonia.membrane import Membrane
        with closing(Membrane(state / "harmonia.sqlite", state / "notes")) as membrane:
            membrane.latch_stop_isolated()
        assert client.post(path, json=join).status_code == 423
