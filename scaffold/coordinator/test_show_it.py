"""The read-only pages of Stage 4 through the real coordinator."""
from scaffold.coordinator.routes_show_it import work_map
from scaffold.coordinator.test_routes_comp import HIVE, USER, client, isolated_model_choice  # noqa: F401
from scaffold.coordinator.test_self_tune_coordinator import start  # noqa: F401
from scaffold.scout.test_scout_requests import approved, site  # noqa: F401
from scaffold.learning.self_tune import CUTOFF, JOB_ORDER


def show(c, what, **query):
    r = c.get("/api/show/" + what, headers=USER, params=query)
    assert r.status_code == 200, r.text
    return r.json()


def test_the_scout_page_and_its_stage_follow_the_signed_history(client, site):  # noqa: F811
    first = show(client, "scout")
    assert first["at"] is None and first["candidates"] == [] and len(first["needs"]) >= 13 and site.requests == []
    assert show(client, "stages")["stages"] == []
    stage = lambda: [s["stage"] for s in show(client, "stages")["stages"] if s["area"] == "scout"]
    approved(client, "look for new models")
    [found] = show(client, "scout")["candidates"]
    assert found["repo"] == "maker/punct" and found["licence"] == "MIT" and found["size"] and found["adds"] and not found["obstacle"]
    assert stage() == ["Suggest"]
    approved(client, "try number 1")
    tried = show(client, "scout")
    assert tried["trial"]["passed"] and tried["can_keep"] and stage() == ["Try"]
    approved(client, "keep it")
    kept = show(client, "scout")
    assert kept["can_remove"] == "maker/punct" and not kept["can_keep"] and stage() == ["Keep"]
    (site.desk.root / "findings.json").write_text("{}", encoding="utf-8")
    assert "was changed since the search" in show(client, "scout")["problem"] and stage() == ["Keep"]
    approved(client, "remove that model")
    assert stage() == []


def test_only_the_owner_reads_the_pages(client):  # noqa: F811
    paths = ["/api/show/scout", "/api/show/work-map", "/api/show/stages"]
    assert [client.get(p, headers=HIVE).status_code for p in paths] == [403] * 3
    assert client.post("/api/profiles/guest/enter", headers=USER, json={}).is_success
    assert [client.get(p, headers=USER).status_code for p in paths] == [403] * 3


def test_the_work_map_reads_the_real_plan(client):  # noqa: F811
    assert show(client, "work-map") == {"ok": True, "projects": [], "project": None}
    made = client.post("/api/planning/project", headers=USER, json={"goal": "Garden", "tasks": ["Dig", "Plant", "Water"]}).json()
    pid, (dig, plant, water) = made["project_id"], [t["id"] for t in made["tasks"]]
    seen = show(client, "work-map")
    assert [j["title"] for j in seen["next"]] == ["Dig"] and seen["path"] is None and "minutes" in seen["path_note"]
    assert [(j["title"], j["waits_for"]) for j in seen["blocked"]] == [("Plant", ["Dig"]), ("Water", ["Plant"])]
    hit = show(client, "work-map", project=pid, changed=dig)
    assert [(a["id"], a["because_of"]) for a in hit["affected"]] == [(plant, "Dig"), (water, "Plant")] or \
        {a["id"] for a in hit["affected"]} == {plant, water}
    assert client.post(f"/api/planning/project/{pid}/task/{dig}/status", headers=USER, json={"status": "done"}).is_success
    assert [j["title"] for j in show(client, "work-map")["next"]] == ["Plant"]
    assert client.get("/api/show/work-map", headers=USER, params={"changed": dig}).status_code == 404


def test_a_circle_and_your_own_block_are_named():
    task = lambda i, deps=(), status="todo": {"id": i, "title": i.upper(), "status": status, "depends_on": list(deps)}
    assert "circle" in work_map([task("a", "b"), task("b", "a")])["circle"]
    assert work_map([task("a", status="blocked")])["blocked"] == [{"id": "a", "title": "A", "waits_for": [], "by_you": True}]
    lost = work_map([task("a", "ghost"), task("b", "a")])   # waits for a job that was deleted
    assert lost["next"] == [] and lost["blocked"][0]["waits_for"] == ["a job that is no longer in this plan"]
    assert work_map([task("a", status="done"), task("b", "a")])["next"][0]["id"] == "b"


def test_undo_takes_back_only_the_change_that_was_shown(start):  # noqa: F811
    with start() as c:
        tuner = c.app.state.tuner
        tuner.tick()
        read = lambda: c.get("/api/self-tune/status", headers=USER).json()
        states = {s["key"]: s["state"] for s in read()["settings"]}
        assert states[JOB_ORDER] == "live" and states[CUTOFF] == "waiting" and list(states.values()).count("off") == 3
        assert read()["undo"] is None and show(c, "stages")["stages"] == []
        tuner._good, tuner._undo = {**tuner._good, JOB_ORDER: (30, 7)}, [(JOB_ORDER, 0, 7)]
        assert read()["undo"] == {"entry": "kept:7", "says": "Order of waiting background jobs goes back to: first come, first served."}
        assert show(c, "stages")["stages"] == [{"area": "jobs", "title": "Order of waiting jobs", "stage": "Keep"}]
        old = c.post("/api/self-tune/undo", headers=USER, json={"entry": "kept:6"})
        assert old.status_code == 409 and "nothing was rolled back" in old.text and tuner.value(JOB_ORDER) == 30
        done = c.post("/api/self-tune/undo", headers=USER, json={"entry": "kept:7"})
        assert done.status_code == 200 and "Rolled back" in done.text and tuner.value(JOB_ORDER) == 0
