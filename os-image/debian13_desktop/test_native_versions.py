"""Personal versions use the native file picker and a fresh, independent T2 approval."""
from copy import deepcopy
from dataclasses import replace
import hashlib
import json

import pytest

from test_native_files import PROFILE, ROUTE, TASK, api, context, files, job, planned, writes
from test_native_intent import PLAN, CONFIRM
from kiosk_contract import COMMITTED_URI
from kiosk_intent import IntentError, SessionChanged, parse_prefill
from kiosk_protocol import DocumentSession, ProtocolError

CHILD = "genie-" + "b" * 32
POLL = "/api/comp/intent/jobs/" + CHILD
ROSE = {"version": 1, "action": "rose", "params": {"petal_count": 21, "petal_color": "#AA1155"}}


def _photo(context):
    context.output.update(name="rose.glb", type="model/gltf-binary")
    context.task["recipe"] = deepcopy(ROSE)
    context.result, = context.files.history()
    return context


def _source(context):
    c = _photo(context)
    return c.files.choose_version(c.result, "keyboard")


def _plan(words, prior, profile=PROFILE):
    from scaffold.coordinator.genie_actions import recognize, studio_plan

    template = planned()
    recipe = recognize(words, prior)
    proposal = studio_plan(recipe, "1" * 64)
    graph = proposal["graph"]
    steps = [node["layer1_plain_english"] for node in graph["nodes"]]
    digest = hashlib.sha256(json.dumps(graph, sort_keys=True, ensure_ascii=False,
                                       separators=(",", ":")).encode("utf-8")).hexdigest()
    proposal.update(plan_sha256=digest, steps=steps, t2_proposal=template["t2_proposal"])
    proposal["t2_proposal"]["proposal"]["payload"].update(
        graph_id=graph["graph_id"], profile_id=profile, steps=steps, plan_sha256=digest)
    return proposal, recipe


def _child(state, digest, profile=PROFILE):
    row = job(state, CHILD)
    row["task"].update(kind="intent", profile_id=profile, parent_task_id=TASK, plan_sha256=digest)
    return row


@pytest.mark.parametrize(("words", "action"), [
    ("Make it blue", "rose"),
    ("Turn it into a film", "film"),
    ("Turn it into a game", "game"),
    ("Turn it into a 2D illustration", "illustration"),
])
def test_bound_personal_version_requires_fresh_review_and_preserves_original(context, words, action):
    c = context
    source = _source(c)
    saved = deepcopy(c.task)
    proposal, recipe = _plan(words, c.task["recipe"])
    assert recipe["action"] == action
    assert recipe["params"]["petal_count"] == 21
    assert (recipe["params"]["petal_color"] == "#AA1155") is (action != "rose")
    digest = proposal["plan_sha256"]
    c.api.replies[PLAN] = 200, proposal
    c.api.replies[CONFIRM] = 200, _child("running", digest)
    c.api.replies[POLL] = 200, _child("done", digest)
    assert not writes(c.api)
    result = c.api.client.plan(words, version=source)
    assert result.review.version is source and result.review.digest != c.result.plan
    assert "Based on rose.glb · aaaaaaaa · 21 petals · #AA1155" in result.message
    keeps, = [s for s in result.message.splitlines() if s.startswith("Keeps ")]
    assert "21 petals" in keeps and ("#AA1155" in keeps) is (action != "rose")
    for review, modality in ((result.review, "voice"), (replace(result.review), "keyboard")):
        with pytest.raises(IntentError):
            c.api.client.confirm(review, modality)
    assert writes(c.api) == [("POST", PLAN, {"text": words, "parent_task_id": TASK})]
    started = c.api.client.confirm(result.review, "pointer")
    assert started.pending_id == CHILD and "New version of rose.glb" in started.message
    with pytest.raises(IntentError):
        c.api.client.confirm(result.review, "keyboard")
    finished = c.api.client.refresh_job()
    assert finished.task_id == CHILD and finished.state == "done" and "original stays" in finished.message
    assert writes(c.api)[1:] == [("POST", CONFIRM, {
        "proposal_id": "prop-1", "plan_sha256": digest, "input_modality": "pointer"})]
    assert all(not path.endswith("/output") for _, path, _ in c.api.calls)
    assert c.task == saved and not c.root.exists()


@pytest.mark.parametrize(("bad", "value"), [
    ("circle_use_id", "use_shared"), ("circle_use_id", None), ("circle_recipe", ROSE),
    ("recipe", None), ("recipe", {**ROSE, "source": "hidden"}),
    ("recipe", {**ROSE, "version": True}), ("recipe", {**ROSE, "action": "circle_slot"}),
    ("recipe", {**ROSE, "params": {**ROSE["params"], "petal_count": True}}),
    ("recipe", {**ROSE, "params": {**ROSE["params"], "petal_color": "blue\nPOST"}}),
    ("run", {"state": "failed"}), ("run", None),
])
def test_private_result_not_reusable_with_shared_or_invalid_recipe(context, bad, value):
    c = _photo(context)
    c.task[bad] = value
    result, = c.files.history()
    assert result.editable is None
    with pytest.raises(IntentError):
        c.files.choose_version(result, "keyboard")
    assert not writes(c.api)


@pytest.mark.parametrize("invalid", ("unrelated output", "missing", "wrong profile", "new session",
                                     "voice", "copied", "retired", "input files", "circle at selection"))
def test_no_cross_source_or_replayed_selection(context, invalid):
    c = _photo(context)
    with pytest.raises(IntentError):
        if invalid == "unrelated output":
            c.output.update(name="unrelated.txt", type="text/plain")
            result, = c.files.history()
            c.files.choose_version(result, "pointer")
        elif invalid == "voice":
            c.files.choose_version(c.result, "voice")
        elif invalid == "copied":
            c.files.choose_version(replace(c.result), "pointer")
        elif invalid == "circle at selection":
            c.task["circle_use_id"] = "new"
            c.files.choose_version(c.result, "keyboard")
        else:
            bound = c.files.choose_version(c.result, "pointer")
            if invalid == "missing":
                c.api.replies[ROUTE] = 404, {}
            elif invalid == "wrong profile":
                c.task["profile_id"] = "p_111111111111"
            elif invalid == "new session":
                c.api.token = "session-b"
            elif invalid == "retired":
                c.files.history()
            c.api.client.plan("make it blue", object() if invalid == "input files" else None, version=bound)
    assert not writes(c.api)


@pytest.mark.parametrize("change", ("generation", "profile", "guest", "latched", "epoch", "metadata",
                                    "settings", "circle", "review dismissed", "reselect"))
def test_change_during_review_retires_approval(context, change):
    c = context
    source = _source(c)
    c.api.replies[PLAN] = 200, _plan("Make it blue", ROSE)[0]
    review = c.api.client.plan("Make it blue", version=source).review
    if change == "generation":
        c.api.generation += 2
    elif change == "profile":
        c.api.profile = "member"
    elif change == "guest":
        c.api.guest = True
    elif change == "latched":
        c.stop["latched"] = True
    elif change == "epoch":
        c.stop["stop_generation"] += 2
    elif change == "metadata":
        c.output["sha256"] = "f" * 64
    elif change == "settings":
        c.task["recipe"]["params"]["petal_count"] = 22
    elif change == "circle":
        c.task["circle_use_id"] = "now-shared"
    elif change == "review dismissed":
        c.api.client.dismiss_review()
    elif change == "reselect":
        c.files.choose_version(c.result, "keyboard")
    with pytest.raises(IntentError):
        c.api.client.confirm(review, "keyboard")
    assert c.api.client._review is None and len(writes(c.api)) == 1


@pytest.mark.parametrize("during", (PLAN, CONFIRM, POLL))
def test_epoch_change_during_io_hides_reply_without_retry(context, during):
    c = context
    source = _source(c)
    proposal, _ = _plan("Make it blue", ROSE)
    c.api.replies[PLAN] = 200, proposal
    c.api.replies[CONFIRM] = 200, _child("queued", proposal["plan_sha256"])
    c.api.replies[POLL] = 200, _child("done", proposal["plan_sha256"])
    before = c.api.replies[during]

    def changed(*_):
        c.stop["stop_generation"] += 2
        return before

    c.api.replies[during] = changed
    with pytest.raises(SessionChanged):
        review = c.api.client.plan("Make it blue", version=source).review
        c.api.client.confirm(review, "keyboard")
        c.api.client.refresh_job()
    assert c.api.client._review is None and len(writes(c.api)) == (1 if during == PLAN else 2)


@pytest.mark.parametrize("change", ("same task", "wrong parent", "shared", "wrong kind", "bad id"))
@pytest.mark.parametrize("at", (CONFIRM, POLL))
def test_child_identity_bound_on_start_and_poll(context, at, change):
    c = context
    source = _source(c)
    proposal, _ = _plan("Make it blue", ROSE)
    c.api.replies[PLAN] = 200, proposal
    review = c.api.client.plan("Make it blue", version=source).review
    c.api.replies[CONFIRM] = 200, _child("running", review.digest)
    c.api.replies[POLL] = 200, _child("done", review.digest)
    row = c.api.replies[at][1]
    if change in ("same task", "bad id"):
        row["task_id"] = row["task"]["id"] = TASK if change == "same task" else "untrusted"
    elif change == "wrong parent":
        row["task"]["parent_task_id"] = CHILD
    elif change == "shared":
        row["task"]["circle_use_id"] = "use_unknown"
    else:
        row["task"]["kind"] = "photo"
    with pytest.raises(IntentError):
        c.api.client.confirm(review, "keyboard")
        c.api.client.refresh_job()
    assert len(writes(c.api)) == 2


def test_decline_leaves_draft_editable_and_stale_graph_cannot_be_approved(context):
    c = context
    source = _source(c)
    c.api.replies[PLAN] = 400, {"detail": "do not display untrusted errors"}
    result = c.api.client.plan("unsupported", version=source)
    assert "Start fresh" in result.message and "untrusted" not in result.message and result.review is None
    proposal = planned()
    proposal["t2_proposal"]["proposal"]["payload"]["profile_id"] = PROFILE
    c.api.replies[PLAN] = 200, proposal
    with pytest.raises(IntentError):
        c.api.client.plan("change it", version=source)
    assert c.api.client._review is None
    c.api.replies[PLAN] = 200, _plan("Make it blue", ROSE)[0]
    assert c.api.client.plan("Make it blue", version=source).review
    assert [p for _, p, _ in writes(c.api)] == [PLAN] * 3


def test_browser_cannot_supply_parent_or_recipe():
    doc = DocumentSession(COMMITTED_URI)
    cap = doc.mint(COMMITTED_URI)
    for extra in ({"parent_task_id": TASK}, {"recipe": ROSE}, {"version": ROSE}):
        raw = json.dumps({"v": 1, "cap": cap, "text": "Make it blue", **extra})
        with pytest.raises(ProtocolError):
            parse_prefill(raw, doc, COMMITTED_URI)


def test_music_and_sculta_readbacks_use_only_typed_values(context):
    from scaffold.coordinator.genie_actions import describe, portable_recipe
    from scaffold.creative.sculta.model import DEFAULTS

    for action, ext, settings in [
        ("music", ".wav", dict(bpm=100, mood="gentle", seconds=5)),
        *(("sculta", ".glb", dict(shape=s, color="#BB2288", format="glb", **params))
          for s, params in DEFAULTS.items())
    ]:
        context.output.update(name="result" + ext, type=files._TYPES[ext])
        context.task["recipe"] = portable_recipe(dict(version=1, action=action, params=settings))
        item, = context.files.history()
        source = context.files.choose_version(item, "pointer")
        message = source.retained([describe(context.task["recipe"])])
        assert all(token in message.split("Keeps ")[-1] for token in item.editable[1])
        assert not writes(context.api)
