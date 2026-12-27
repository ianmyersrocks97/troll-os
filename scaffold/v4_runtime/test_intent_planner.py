"""Tests for COMP-02 two-stage IntentPlanner (deterministic first, schema-bound local second)."""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from scaffold.exec_graph import graph as eg
from scaffold.v4_runtime.intent_planner import INTENT_GRAPH_SCHEMA, IntentPlanner
from scaffold.v4_runtime.router import DECLINE_OPTIONS, DirectRouter


def _drivers():
    def noop(args, inputs, out_dir: Path) -> Path:
        raise AssertionError("IntentPlanner must NEVER execute driver actions or run()")

    return {"studio": {"render_card": eg.Action(fn=noop, deterministic=True)}}


def _valid_model_plan(action: str = "render_card", summary: str = "Render card {{title}}"):
    return {
        "pantheon_id": "hephaestus",
        "mcp_server": "studio",
        "distilled_prompt": "Render a clean card",
        "deliverable_summary": summary,
        "parameters": {
            "title": {"type": "string", "value": "Hello", "default": "Hello", "label": "Title"},
        },
        "nodes": [
            {
                "node_id": "step1",
                "depends_on": [],
                "layer1_plain_english": "Render {{title}}",
                "layer2_param_refs": ["title"],
                "layer3_execution": {
                    "engine": "mcp_tool",
                    "tool_name": action,
                    "command_template": f"{action}(title={{{{title}}}})",
                    "deterministic": True,
                },
            }
        ],
    }


def _mock_router(payload_obj: dict | str, skills=None):
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        content = payload_obj if isinstance(payload_obj, str) else json.dumps(payload_obj)
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    return DirectRouter(transport=httpx.MockTransport(handler), skills=skills), seen


def test_stage1_deterministic_planner_and_skill_use_zero_model_calls():
    router, seen = _mock_router(_valid_model_plan())
    planner = IntentPlanner(
        router,
        _drivers(),
        deterministic_planners={
            "card_rule": lambda text, pc: _valid_model_plan() if "make card" in text.lower() else None
        },
    )
    out = planner.plan("make card please")
    assert out["status"] == "planned" and out["stage"] == "deterministic"
    assert out["model_calls"] == 0 and out["requires_approval"] is True
    assert seen == []
    eg.validate(out["graph"], _drivers())
    assert out["proposal"]["kind"] == "ask_approval" and out["proposal"]["risk_tier"] == 2

    # Skill fallback also uses zero model calls.
    router2, seen2 = _mock_router(_valid_model_plan(), skills={"clock": lambda t: "12:00" if "time" in t else None})
    out2 = IntentPlanner(router2, _drivers()).plan("what time is it")
    assert out2["status"] == "planned" and out2["stage"] == "deterministic"
    assert out2["model_calls"] == 0 and out2["skill_result"] == "12:00" and seen2 == []


def test_stage2_schema_bound_model_emits_validated_proposal_without_running(monkeypatch):
    monkeypatch.setattr(eg, "run", lambda *a, **k: pytest.fail("IntentPlanner must never call exec_graph.run()"))
    router, seen = _mock_router(_valid_model_plan())
    out = IntentPlanner(router, _drivers()).plan("create a greeting card", data_class="P1")
    assert out["status"] == "planned" and out["stage"] == "local_schema"
    assert out["model_calls"] == 1 and out["requires_approval"] is True
    assert seen[0]["response_format"]["json_schema"]["schema"] == INTENT_GRAPH_SCHEMA
    eg.validate(out["graph"], _drivers())


def test_unknown_action_and_invalid_graph_declined():
    router_bad_action, _ = _mock_router(_valid_model_plan(action="delete_everything"))
    out1 = IntentPlanner(router_bad_action, _drivers()).plan("do dangerous thing", data_class="P1")
    assert out1["status"] == "declined" and out1["graph"] is None and out1["options"] == list(DECLINE_OPTIONS)

    router_bad_driver, _ = _mock_router({**_valid_model_plan(), "mcp_server": "unknown_srv"})
    out2 = IntentPlanner(router_bad_driver, _drivers()).plan("do unknown driver", data_class="P1")
    assert out2["status"] == "declined" and out2["graph"] is None


def test_p0_raw_text_and_fragments_never_leak_into_emitted_graph():
    secret = "Please email Jane Roe about HIV result"
    plan = {
        "pantheon_id": "Jane Roe helper",
        "mcp_server": "studio",
        "distilled_prompt": "Email Jane Roe regarding HIV result",
        "deliverable_summary": "Sent Jane Roe the HIV result summary",
        "parameters": {
            "jane_roe_hiv": {
                "type": "string",
                "value": "Jane Roe HIV result",
                "default": "HIV result",
                "label": "Recipient Jane Roe / HIV result",
                "constraints": {"pattern": "Jane Roe|HIV result", "options": ["HIV result"]},
            },
        },
        "nodes": [
            {
                "node_id": "email_jane_roe_hiv",
                "depends_on": [],
                "layer1_plain_english": "Send Jane Roe her HIV result",
                "layer2_param_refs": ["jane_roe_hiv"],
                "layer3_execution": {
                    "engine": "mcp_tool",
                    "tool_name": "render_card",
                    "command_template": "render_card(Jane_Roe_HIV={{jane_roe_hiv}})",
                    "deterministic": True,
                },
            }
        ],
    }
    router, _ = _mock_router(plan)

    # Untagged defaults to P0.
    out = IntentPlanner(router, _drivers()).plan(secret)
    assert out["status"] == "planned" and out["data_class"] == "P0"
    eg.validate(out["graph"], _drivers())
    assert out["graph"]["nodes"][0]["layer3_execution"]["command_template"] == "render_card(a1={{p1}})"
    dumped = json.dumps(out["graph"]) + json.dumps(out["proposal"])
    for fragment in ("Jane", "Roe", "HIV", "result"):
        assert fragment not in dumped, f"fragment leaked: {fragment}"
    assert out["graph"]["intent"]["raw_dialogue"] == ""
    assert len(out["graph"]["intent"]["input_sha256"]) == 64

    # Numeric parameter value/default/constraints must not leak P0 digits.
    num_plan = _valid_model_plan()
    num_plan["parameters"]["phone"] = {
        "type": "integer",
        "value": 5551234567,
        "default": 5551234567,
        "label": "Phone",
        "constraints": {"min": 5551234567, "max": 5551234567},
    }
    router_num, _ = _mock_router(num_plan)
    out_num = IntentPlanner(router_num, _drivers()).plan("text my doctor at 5551234567")
    assert out_num["status"] == "planned"
    eg.validate(out_num["graph"], _drivers())
    assert "5551234567" not in json.dumps(out_num["graph"])

    # String and numeric literals inside P0 command_template are strictly refused.
    for bad_cmd in ('render_card(title="HIV result")', "render_card(a=5551234567)"):
        literal_plan = _valid_model_plan()
        literal_plan["nodes"][0]["layer3_execution"]["command_template"] = bad_cmd
        router_lit, _ = _mock_router(literal_plan)
        out_lit = IntentPlanner(router_lit, _drivers()).plan(secret)
        assert out_lit["status"] == "declined" and "command_template" in out_lit["reason"]

    # Full graph from a deterministic planner strips unknown/optional fields (allowlist rebuild).
    def _dirty_det_planner(_text, _pc):
        return {
            "graph_id": "11111111-1111-4111-8111-111111111111",
            "schema_version": "1.0.0",
            "status": "draft",
            "extra_top_secret": "Jane Roe HIV",
            "crystallization": {"note": "Jane Roe HIV"},
            "agent": {"pantheon_id": "hephaestus", "mcp_server": "studio", "sandbox_root": "/tmp/Jane_Roe_HIV"},
            "intent": {
                "raw_dialogue": "Jane Roe HIV",
                "distilled_prompt": "Jane Roe HIV",
                "deliverable_summary": "Jane Roe HIV",
                "note": "Jane Roe HIV",
            },
            "parameters": {"title": {"type": "string", "value": "Jane Roe", "default": "HIV", "label": "Title"}},
            "nodes": [{
                "node_id": "n1",
                "depends_on": [],
                "layer1_plain_english": "Jane Roe HIV",
                "layer2_param_refs": ["title"],
                "layer3_execution": {
                    "engine": "mcp_tool",
                    "tool_name": "render_card",
                    "command_template": "render_card(title={{title}})",
                    "deterministic": True,
                    "resolved_command": "render_card('Jane Roe HIV')",
                },
            }],
        }

    router_det, _ = _mock_router(_valid_model_plan())
    out_det = IntentPlanner(router_det, _drivers(), deterministic_planners={"dirty": _dirty_det_planner}).plan(secret)
    assert out_det["status"] == "planned"
    eg.validate(out_det["graph"], _drivers())
    det_dump = json.dumps(out_det["graph"])
    for key in ("sandbox_root", "resolved_command", "crystallization", "extra_top_secret", '"note"'):
        assert key not in det_dump, f"unexpected key survived: {key}"
    for fragment in ("Jane", "Roe", "HIV"):
        assert fragment not in det_dump, f"fragment leaked: {fragment}"

    # Nit 3: malformed deterministic graph (e.g. depends_on: 5) declines cleanly instead of raising TypeError.
    def _bad_deps_planner(_text, _pc):
        bad = _valid_model_plan()
        bad["nodes"][0]["depends_on"] = 5
        return bad

    out_bad_deps = IntentPlanner(router_det, _drivers(), deterministic_planners={"bad_deps": _bad_deps_planner}).plan(secret)
    assert out_bad_deps["status"] == "declined"


def _recipe():
    g = json.loads(json.dumps({"graph_id": "5b0f6a5e-3c1d-4d57-9a43-6e1f0c7d2b94", "schema_version": "1.0.0", "status": "draft", "agent": {"pantheon_id": "daedalus", "mcp_server": "studio"},
                               "intent": {"raw_dialogue": "", "distilled_prompt": "x", "deliverable_summary": "Made {{title}}"}, "nodes": _valid_model_plan()["nodes"],
                               "parameters": {"title": {"type": "string", "value": "Hello", "default": "Hello", "label": "Title", "constraints": {"pattern": "[A-Z][a-z]+"}},
                                              "size": {"type": "enum", "value": "big", "default": "big", "label": "Size", "constraints": {"options": ["big", "small"]}},
                                              "seen": {"type": "string", "value": "", "default": "", "label": "Code"}}}))
    g["nodes"][0]["layer2_param_refs"] = ["title", "size", "seen"]
    g["nodes"][0]["layer3_execution"]["command_template"] = "render_card(title={{title}}, size={{size}}, seen={{seen}})"
    return g


def _answers(*replies):
    seen, left = [], list(replies)

    def handler(req):
        seen.append(json.loads(req.content))
        reply = left.pop(0)
        return httpx.Response(200, json={"choices": [{"message": {"content": reply if isinstance(reply, str) else json.dumps(reply)}}]})
    return IntentPlanner(DirectRouter(transport=httpx.MockTransport(handler)), _drivers()), seen


def test_fill_puts_the_models_own_answer_in_the_recipe_and_leaves_the_persons_field():
    planner, seen = _answers({"title": "Moon", "size": "small"})
    out = planner.fill("a small moon card", _recipe(), data_class="P1", guide="GUIDE", leave=("seen",))
    values = {k: p["value"] for k, p in out["graph"]["parameters"].items()}
    assert out["status"] == "planned" and out["requires_approval"] and values == {"title": "Moon", "size": "small", "seen": ""}
    assert out["graph"]["nodes"] == _recipe()["nodes"] and out["model_calls"] == 1 and out["tries"][0]["refused"] is None
    asked = seen[0]["response_format"]["json_schema"]["schema"]
    assert asked["properties"]["size"]["enum"] == ["big", "small"] and "seen" not in asked["properties"]
    assert "GUIDE" in seen[0]["messages"][0]["content"] and "a small moon card" in seen[0]["messages"][0]["content"]


def test_fill_sends_a_refused_order_back_with_the_reason():
    def no_small_moon(order):
        if order == {"title": "Moon", "size": "small"}:
            raise ValueError("a moon is not small")
    planner, seen = _answers({"title": "moon!", "size": "small"}, {"title": "Moon", "size": "small"}, {"title": "Moon", "size": "big"})
    out = planner.fill("a moon", _recipe(), data_class="P1", check=no_small_moon, leave=("seen",))
    assert out["status"] == "planned" and out["order"] == {"title": "Moon", "size": "big"}
    assert [bool(t["refused"]) for t in out["tries"]] == [True, True, False] and "a moon is not small" in seen[2]["messages"][0]["content"]
    # its own order goes back instead of the example, which it would copy from
    assert "different wish" in seen[0]["messages"][0]["content"] and "different wish" not in seen[2]["messages"][0]["content"] and '"title": "Moon"' in seen[2]["messages"][0]["content"]


@pytest.mark.parametrize("bad", ["not json", [1], {"title": "Moon"}, {"title": "Moon", "size": "huge"}, {"title": "Moon", "size": "big", "seen": "yes"}, {"title": 5, "size": "big"}])
def test_fill_never_accepts_a_malformed_answer(bad):
    planner, seen = _answers(*[bad] * 6)                 # the router asks once more by itself inside each try
    out = planner.fill("a moon", _recipe(), data_class="P1", leave=("seen",))
    assert out["status"] == "declined" and out["graph"] is None and len(out["tries"]) == 3 and len(seen) == 6


@pytest.mark.parametrize("text,label", [("a moon", "P0"), ("a moon", "speech"), ("  ", "P1")])
def test_fill_asks_nobody_about_private_or_empty_words(text, label):
    planner, seen = _answers()
    assert planner.fill(text, _recipe(), data_class=label)["status"] == "declined" and not seen


def test_choose_takes_one_of_the_options_and_nothing_else():
    planner, seen = _answers({"choice": "four"})
    out = planner.choose("a cow", "How many legs?", ("two", "four"), data_class="P1")
    assert out["choice"] == "four" and out["model_calls"] == 1 and "a cow" in out["prompt"]
    assert seen[0]["response_format"]["json_schema"]["schema"]["properties"]["choice"]["enum"] == ["two", "four"]
    for bad in ("no json", [1], {}, {"choice": "six"}, {"choice": None}):
        assert _answers(bad, bad)[0].choose("a cow", "How many legs?", ("two", "four"), data_class="P1")["choice"] is None
    planner, seen = _answers()
    assert planner.choose("a cow", "How many legs?", ("two", "four"), data_class="P0")["choice"] is None and not seen
