"""Native private drafts, creator links and personal free-track reviews."""
from __future__ import annotations

from copy import deepcopy

import pytest

from test_native_intent import PLAN, api, writes
from test_native_circles import GROUP, RECIPE, SEAL, library, review
from kiosk_circles import IntentError, badge_preview


def _choice(view, section, action):
    s = next(s for s in view.sections if s.key == section)
    return view.review(s, next(c for c in s.choices if c.action == action))


def _season(state):
    state.tool.update(tier="communal", creator_id="usr_maker", tried=True, reported=False, circles=[])
    state.badge.update(tier="communal", creator_id="usr_maker", tried=False, reported=False, circles=[], mine=False)
    state.body.update(actor="usr_owner", season="2026 Q4", drafts=[], progress={"tool": 1, "cosmetic": 0},
                      tracks={"tool": ["ast_rose"], "cosmetic": ["ast_flower"]})
    state.view.load()


def test_native_free_slots_are_open_and_maker_link_never_posts(library, api):
    _season(library)
    view = library.view
    change = _choice(view, "free-tool", "creator")
    assert "@sr_maker" in change.summary
    assert view.apply(change, "pointer").section == "maker"
    assert not writes(api)
    work = next(s for s in view.sections if s.key == "maker")
    assert "2026 Q4" in work.info and "1 tool tried" in work.info
    assert sum(c.action in ("prepare", "equip") for c in work.choices) == 2
    tool = _choice(view, "free-tool", "prepare")
    assert "Tier 1" in tool.summary and "Tried" in tool.summary and "@sr_maker" in tool.summary
    library.receipt = {"use_id": "use_fresh", "recipe": RECIPE}
    plan = view.apply(tool, "keyboard")
    assert plan.plan.review
    assert writes(api)[0][1] == GROUP and writes(api)[0][2]["circle_id"] == ""
    assert writes(api)[1][1] == PLAN and writes(api)[1][2]["circle_use_id"] == "use_fresh"
    mark = _choice(view, "free-cosmetic", "equip")
    assert mark.choice.preview == ("flower", "#3366CC")
    view.apply(mark, "pointer")
    assert writes(api)[-1][2]["circle_id"] == ""


def test_native_withdraw_report_and_recheck_access_after_creator_link(library, api):
    _season(library)
    view = library.view
    view.apply(_choice(view, "free-tool", "creator"), "pointer")
    pending = _choice(view, "maker", "prepare")
    library.body["tracks"]["tool"].clear()
    library.tool.update(reported=True, available=False)
    with pytest.raises(IntentError):
        view.apply(pending, "pointer")
    assert not writes(api)
    assert all(c.action != "prepare" for s in view.sections for c in s.choices)
    hold = _choice(view, "reports", "unflag")
    view.apply(hold, "keyboard")
    assert writes(api)[-1][1:] == (GROUP, {"action": "unflag", "item_id": "ast_rose", "profile": "owner",
                                           "profile_generation": 1})


def test_native_creator_controls_use_only_the_sealed_item(library, api):
    _season(library)
    state = library
    state.badge.update(mine=True, creator_id=state.body["actor"], paused=False, discovery=True, in_set=False,
                       metrics={"circle_adoptions": 6, "independent_circles": 5, "retention_14d": .6})
    state.view.load()
    for name in ("private", "curate", "pause"):
        trial = _choice(state.view, "creations", name)
        assert "60%" in trial.choice.info and "slot 1" in trial.choice.info
        state.view.apply(trial, "keyboard")
        assert writes(api)[-1][2] == {"action": name, "profile": "owner", "profile_generation": 1,
                                       "item_id": "ast_flower"}
    state.badge.update(paused=True, discovery=False, in_set=True, available=False)
    state.body["tracks"]["cosmetic"].clear()
    state.view.load()
    release = _choice(state.view, "creations", "uncurate")
    assert "On hold" in release.section.info and not release.choice.preview
    assert {c.action for c in release.section.choices} == {"uncurate", "resume"}


def test_native_keep_requires_separate_confirmation_and_preserves_private_draft(library, api):
    _season(library)
    state = library
    view = state.view
    keep = review(view, "keep")
    assert "without sharing" in keep.summary and not writes(api)
    original = api.replies[GROUP]
    draft = {"item_id": "ast_only", "label": "Blue rose", "creator_id": "usr_owner", "type": "tool",
             "tried": False, "available": True, "content_hash": SEAL}

    def respond(method, path, body):
        if method == "POST" and body["action"] == "keep":
            state.receipt = {"draft_id": draft["item_id"]}
            state.body["drafts"] = [deepcopy(draft)]
            state.body["shareable"][0]["kept_id"] = draft["item_id"]
        return original(method, path, body)

    api.replies[GROUP] = respond
    receipt = view.apply(keep, "pointer")
    assert receipt.section == "drafts"
    assert writes(api) == [("POST", GROUP, {"action": "keep", "profile": "owner", "profile_generation": 1,
                                             "task_id": "genie-1"})]
    assert not any(c.action == "keep" for s in view.sections for c in s.choices)
    fresh = _choice(view, "drafts", "prepare")
    assert dict(fresh.choice.fields) == {"circle_id": "", "item_id": "ast_only"}
    state.body["drafts"].clear()
    with pytest.raises(IntentError):
        view.apply(fresh, "keyboard")
    assert len(writes(api)) == 1


def test_no_creator_injection_or_cross_profile_draft(library, api):
    _season(library)
    library.body["drafts"] = [{"item_id": "ast_bad", "creator_id": "usr_other", "type": "tool"}]
    with pytest.raises(IntentError):
        library.view.load()
    library.body["drafts"] = []
    library.body["tracks"]["tool"] = ["ast_flower"]
    with pytest.raises(IntentError):
        library.view.load()
    assert not writes(api)
    for icon, color in (("flower", "<span>"), ("<b>", "#111111"), ("star", "#aa7733\n"), ("star", "red")):
        assert badge_preview(icon, color) == ""
    mark = badge_preview("flower", "#d32341")
    assert "✿" in mark and "#D32341" in mark


def test_private_badge_design_and_equipment_are_separate_native_reviews(library, api):
    _season(library)
    state = library
    state.body["private_badges"] = []
    state.view.load()
    original = api.replies[GROUP]

    def respond(method, path, body):
        if method == "POST" and body["action"] == "keep_badge":
            state.receipt = {"draft_id": "ast_only"}
            state.body["private_badges"] = [{"item_id": "ast_only", "type": "cosmetic", "creator_id": "usr_owner",
                                              "glyph": body["glyph"], "accent": body["accent"],
                                              "tried": False, "available": True}]
        if method == "POST" and body["action"] == "equip":
            state.body["equipped"] = "ast_only"
        return original(method, path, body)

    api.replies[GROUP] = respond
    with pytest.raises(IntentError):
        review(state.view, "keep_badge", "red")
    keep = review(state.view, "keep_badge", "#3456aB")
    assert "#3456AB" in keep.summary and not writes(api)
    assert state.view.apply(keep, "keyboard").section == "drafts"
    assert writes(api)[0][2] == {"action": "keep_badge", "profile": "owner", "profile_generation": 1,
                                 "glyph": "star", "accent": "#3456AB"}
    assert not state.view.badge
    trial = _choice(state.view, "drafts", "equip")
    assert trial.choice.preview == ("star", "#3456AB")
    state.view.apply(trial, "pointer")
    assert writes(api)[-1][2]["circle_id"] == "" and "#3456AB" in state.view.badge
    assert all(body["action"] not in ("share", "style", "prepare") for _, _, body in writes(api))
