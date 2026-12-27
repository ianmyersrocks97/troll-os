"""Native Circle picker safeguards. All file bytes come from the recipient test profile."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
import json
from types import SimpleNamespace

import pytest

from test_native_files import COMPOSE, PROFILE, context
from test_native_intent import CONFIRM, api, job, writes
from test_native_circles import GROUP, review
from kiosk_circles import Library
from kiosk_intent import IntentError

CSV = {"version": 1, "action": "circle_slot", "params": {
    "key": "HIVE-070", "options": {"format": "xlsx", "schema_mode": "preserve"}}}
SLOT = {"accept": ".csv", "min": 1, "max": 1}
SEAL = "sha256:" + sha256(json.dumps(CSV, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
RAW = b"Value\n00721\n"


@pytest.fixture
def shared(context):
    c = context
    caller = {"ok": True, "profile": PROFILE, "profile_generation": c.api.generation, "data_class": "P0"}
    group = {"circle_id": "cir_private", "name": "Our group", "owner": False, "count": 2}
    saved = {"task_id": "mine", "label": "Make a workbook", "input_slot": SLOT}
    tool = {"item_id": "ast_sheet", "type": "tool", "circles": ["cir_private"], "available": True,
            "content_hash": SEAL, "label": "CSV to Excel", "mine": False, "input_slot": SLOT}
    state = {**caller, "circles": [group], "items": [tool], "equipped": None,
             "shareable": [saved, {**saved, "task_id": "other", "circle_use_id": "use_copy"}]}
    grant = {**caller, "use_id": "use_new", "recipe": CSV}
    c.api.replies[GROUP] = lambda method, *_: (200, state if method == "GET" else grant)
    started = job("running")
    started["task"]["profile_id"] = PROFILE
    c.api.replies[CONFIRM] = (200, started)
    view = Library(c.api.client)
    view.load()
    c.files.inputs()
    for name in ("selected.csv", "second.CSV", "wrong.png"):
        (c.root / name).write_bytes(RAW)
    choices = {row.name: row for row in c.files.inputs()}
    return SimpleNamespace(view=view, item=tool, state=state, grant=grant, context=c, rows=choices,
                           selected=lambda *names: c.files.select([choices[name] for name in names], "pointer"))


def test_native_shared_operation_requires_picker_and_separate_approval(shared, api):
    s = shared
    options = [opt for section in s.view.sections for opt in section.choices]
    assert not any(opt.action == "reuse" for opt in options)
    assert [dict(opt.fields)["task_id"] for opt in options if opt.action == "share"] == ["mine"]
    selected = s.selected("selected.csv")
    (s.context.root / "selected.csv").write_bytes(b"Changed")
    change = review(s.view, "prepare")
    reply = s.view.apply(change, "keyboard", selected)
    assert reply.plan.review and "selected.csv" in reply.plan.message
    assert writes(api) == [("POST", GROUP, {
        "action": "prepare", "profile": PROFILE, "profile_generation": api.generation,
        "circle_id": "cir_private", "item_id": "ast_sheet"}),
        ("POST", COMPOSE, {"recipe": CSV, "data_class": "P0", "circle_use_id": "use_new",
                           "input_files": [{"name": "selected.csv", "b64": b64encode(RAW).decode()}]})]
    with pytest.raises(IntentError):
        api.client.confirm(reply.plan.review, "voice")
    with pytest.raises(IntentError):
        s.view.apply(change, "pointer", selected)
    api.client.confirm(reply.plan.review, "pointer")
    with pytest.raises(IntentError):
        api.client.confirm(reply.plan.review, "keyboard")
    assert [path for _, path, _ in writes(api)] == [GROUP, COMPOSE, CONFIRM]


@pytest.mark.parametrize("bad", [
    "missing", "object", "other_type", "second", "stop", "profile", "switched", "slot", "withdrawn", "cancel",
])
def test_no_grant_when_picker_or_session_changed(shared, api, bad):
    s = shared
    change = review(s.view, "prepare")
    selection = s.selected("selected.csv")
    if bad == "missing":
        selection = None
    if bad == "object":
        selection = object()
    if bad == "other_type":
        selection = s.selected("wrong.png")
    if bad == "second":
        selection = s.selected("selected.csv", "second.CSV")
    if bad == "stop":
        s.context.stop["stop_generation"] += 2
    if bad == "profile":
        api.generation += 2
    if bad == "switched":
        api.profile = "member"
    if bad == "slot":
        s.item["input_slot"] = {"accept": ".pdf", "min": 2, "max": 12}
    if bad == "withdrawn":
        s.state["items"].clear()
    if bad == "cancel":
        s.view.cancel()
    with pytest.raises(IntentError):
        s.view.apply(change, "keyboard", selection)
    assert not writes(api)


@pytest.mark.parametrize("invalid", [
    {"accept": "*"}, {**SLOT, "max": True}, {**SLOT, "accept": ".exe"}, {**SLOT, "max": 12},
    {**SLOT, "min": 0}, {**SLOT, "name": "a.csv"}, [], "text/csv",
])
def test_descriptor_must_be_closed_and_known(shared, api, invalid):
    shared.item["input_slot"] = invalid
    with pytest.raises(IntentError):
        shared.view.load()
    assert not writes(api)


def test_replaced_recipe_stops_before_upload(shared, api):
    shared.grant["recipe"] = {**CSV, "version": 2}
    with pytest.raises(IntentError):
        shared.view.apply(review(shared.view, "prepare"), "pointer", shared.selected("selected.csv"))
    assert [path for _, path, _ in writes(api)] == [GROUP]


def test_picker_revalidates_the_same_file_after_selection(shared, api):
    s = shared
    (s.context.root / "selected.csv").write_bytes(b"altered")
    with pytest.raises(IntentError):
        s.selected("selected.csv")
    assert not writes(api)


def test_only_valid_picker_names_survive(shared):
    choice = review(shared.view, "prepare").choice
    assert choice.slot.accepts("typed.CSV")
    assert not choice.slot.accepts("typed.csv.txt")
    assert not choice.slot.accepts(None)
