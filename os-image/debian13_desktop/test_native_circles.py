"""Private native Circles, drafts, settings, profile transitions and review boundaries."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
from types import SimpleNamespace

import pytest

from test_native_intent import CONFIRM, JOB, PLAN, api, job, writes
from kiosk_circles import Library
from kiosk_intent import IntentError, SessionChanged

GROUP = "/api/circles"
RECIPE = {"version": 1, "action": "mesh", "params": {"petal_count": 21, "petal_color": "#1122CC"}}
SEAL = "sha256:" + hashlib.sha256(json.dumps(RECIPE, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@pytest.fixture
def library(api):
    group = {"circle_id": "cir_private", "name": "Our group", "owner": True, "count": 2,
             "members": ["usr_member"], "invite_active": False}
    tool = {"item_id": "ast_rose", "type": "tool", "circles": ["cir_private"], "available": True,
            "content_hash": SEAL, "label": "Blue rose · 21 petals", "mine": False}
    badge = {"item_id": "ast_flower", "type": "cosmetic", "circles": ["cir_private"], "available": True,
             "glyph": "flower", "accent": "#3366CC", "mine": True}
    caller = {"ok": True, "data_class": "P0", "profile": "owner", "profile_generation": api.generation}
    state = SimpleNamespace(group=group, tool=tool, badge=badge, body={**caller, "circles": [group],
                            "items": [tool, badge], "equipped": None,
                            "shareable": [{"task_id": "genie-1", "label": "Blue rose"}]}, receipt={})

    def circles(method, path, body):
        if method == "GET":
            return 200, state.body
        assert body["profile"] == "owner" and body["profile_generation"] == api.generation
        assert path == GROUP
        return 200, {**caller, **state.receipt}

    api.replies[GROUP] = circles
    state.view = Library(api.client)
    state.view.load()
    return state


def review(view, action, text=""):
    section, choice = next((s, c) for s in view.sections for c in s.choices if c.action == action)
    return view.review(section, choice, text)


def test_group_membership_actions_are_separate_single_use_confirmations(library, api):
    before = review(library.view, "create", "Studio team")
    assert "Studio team" in before.summary
    assert not writes(api)
    for invalid in ("voice", "assistant", "script"):
        with pytest.raises(IntentError):
            library.view.apply(before, invalid)
    with pytest.raises(IntentError):
        library.view.apply(replace(before), "keyboard")
    assert not writes(api)
    library.receipt = {"circle_id": "cir_new"}
    assert library.view.apply(before, "pointer").section == "cir_new"
    with pytest.raises(IntentError):
        library.view.apply(before, "keyboard")
    assert writes(api) == [("POST", GROUP, {"action": "create", "profile": "owner", "profile_generation": 1,
                                            "name": "Studio team"})]


@pytest.mark.parametrize("invalid", ["a\nb", "A" * 41, " ", "../../private", "marker\u202e"])
def test_no_paths_commands_or_control_sequences_in_create(library, api, invalid):
    with pytest.raises(IntentError):
        review(library.view, "create", invalid)
    assert not writes(api)


def test_invite_code_displayed_once_and_never_read_back_in_full_on_join(library, api):
    ticket = "1B" * 10
    library.receipt = {"code": ticket}
    reply = library.view.apply(review(library.view, "invite"), "keyboard")
    assert ticket in reply.message and ticket not in repr(library.view.sections)
    accept = review(library.view, "join", ticket)
    assert ticket not in accept.summary and ticket[-4:] in accept.summary
    library.view.apply(accept, "pointer")
    assert writes(api)[-1][-1]["code"] == ticket.lower()


def test_selecting_a_tool_only_creates_a_review_even_for_saved_settings(library, api):
    saved = job("done")
    saved["task"]["recipe"] = RECIPE
    api.replies[JOB] = 200, saved
    receipt = library.view.apply(review(library.view, "reuse"), "keyboard")
    assert receipt.plan.review
    assert writes(api) == [("POST", PLAN, {"recipe": RECIPE, "parent_task_id": "genie-1", "data_class": "P0"})]
    with pytest.raises(IntentError):
        api.client.confirm(receipt.plan.review, "voice")
    api.client.confirm(receipt.plan.review, "pointer")
    assert writes(api)[-1][1] == CONFIRM


def test_shared_tool_is_sealed_and_permission_is_rechecked_before_t2(library, api):
    library.receipt = {"use_id": "use_fresh", "recipe": RECIPE}
    receipt = library.view.apply(review(library.view, "prepare"), "keyboard")
    assert receipt.plan.review
    assert writes(api)[0][2] == {"action": "prepare", "circle_id": "cir_private", "item_id": "ast_rose",
                                 "profile": "owner", "profile_generation": 1}
    assert writes(api)[1][2] == {"recipe": RECIPE, "circle_use_id": "use_fresh", "data_class": "P0"}
    api.replies[CONFIRM] = 409, {"detail": "changed"}
    with pytest.raises(IntentError):
        api.client.confirm(receipt.plan.review, "keyboard")
    with pytest.raises(IntentError):
        api.client.confirm(receipt.plan.review, "pointer")
    assert [p for _, p, _ in writes(api)] == [GROUP, PLAN, CONFIRM]


def test_shared_settings_must_match_the_listed_seal(library, api):
    library.receipt = {"use_id": "use_fresh", "recipe": {**RECIPE, "version": 9}}
    with pytest.raises(IntentError):
        library.view.apply(review(library.view, "prepare"), "keyboard")
    assert [p for _, p, _ in writes(api)] == [GROUP]


@pytest.mark.parametrize("field", ["profile", "generation", "guest", "membership", "paused", "renamed", "expired"])
def test_identity_or_availability_change_cannot_transfer_private_review(library, api, field):
    change = review(library.view, "prepare")
    if field == "generation":
        api.generation += 2
    elif field == "guest":
        api.guest = True
    elif field == "membership":
        library.body["circles"].clear()
    elif field == "paused":
        library.tool["available"] = False
    elif field == "renamed":
        library.group["name"] = "Another group"
    elif field == "expired":
        library.body["profile_generation"] += 2
    else:
        api.profile = "member"
    with pytest.raises(IntentError):
        library.view.apply(change, "keyboard")
    assert not writes(api)
    assert not library.view.sections or field in ("membership", "paused", "renamed")


def test_settings_share_has_no_content_or_paths_and_badge_persists(library, api):
    view = library.view
    view.apply(review(view, "share"), "keyboard")
    assert writes(api)[-1][2] == {"action": "share", "circle_id": "cir_private", "task_id": "genie-1",
                                  "profile": "owner", "profile_generation": 1}
    with pytest.raises(IntentError):
        review(view, "style", "red")
    change = review(view, "style", "#a0b1f2")
    assert "#A0B1F2" in change.summary
    view.apply(change, "pointer")
    library.body["equipped"] = library.badge["item_id"]
    view.apply(review(view, "equip"), "keyboard")
    assert writes(api)[-1][2]["item_id"] == library.badge["item_id"]
    assert "flower #3366CC" in view.badge


def test_separate_profile_picker_has_no_group_surfaces(api):
    view = Library(api.client, profiles=True)
    sections = view.load()
    assert len(sections) == 1 and all(c.action.startswith("profile_") for c in sections[0].choices)
    review_before_change = review(view, "profile_switch")
    view.cancel()
    with pytest.raises(IntentError):
        view.apply(review_before_change, "keyboard")
    assert not writes(api)

    def switch(method, path, body):
        assert body == {"profile_id": "member", "profile_generation": 1}
        api.generation += 1
        api.profile = "member"
        return 200, {"ok": True, "guest_active": False, "active_profile": api.profiles[1]}

    api.replies["/api/profiles/switch"] = switch
    assert view.apply(review(view, "profile_switch"), "keyboard").switched
    assert not view.sections and not view.identity
    with pytest.raises(SessionChanged):
        view.load()
    assert all(p != GROUP for _, p, _ in api.calls)
