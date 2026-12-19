"""Tests for U04 / W06b / T08 / T42 Recipe Component-Graph & Requalification Engine."""
from __future__ import annotations

import ast
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scaffold.learning import recipe_graph as rg  # noqa: E402
from scaffold.learning.recipe_graph import (  # noqa: E402
    DATA_CLASS_MAX,
    HANDSFREE_LEVEL,
    VALID_LOCKS,
    VALID_NODE_KINDS,
    VALID_RECIPE_STATES,
    ComponentNode,
    CyclicGraphError,
    LockedPositionViolation,
    RecipeGraph,
    RecipeGraphRegistry,
    RecipeNotFoundError,
    StaleRecipeError,
    diff_recipes,
)


def _hex(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def _sample_nodes() -> list[ComponentNode]:
    return [
        ComponentNode(
            node_id="op.ingest",
            kind="operator",
            version="1.0.0",
            digest_sha256=_hex("op.ingest:1.0.0"),
            lock="locked",
            metadata={"stage": "ingest", "deterministic": True},
        ),
        ComponentNode(
            node_id="skill.plan:v1",
            kind="skill",
            version="1.2.0",
            digest_sha256=_hex("skill.plan:1.2.0"),
            lock="open",
            metadata={"domain": "coding"},
        ),
        ComponentNode(
            node_id="seat.coder-primary",
            kind="model_seat",
            version="qwen-32b-q4",
            digest_sha256=_hex("seat.coder-primary:q4"),
            seat_id="local_coder_a",
            lock="open",
            metadata={"ctx": 32768},
        ),
        ComponentNode(
            node_id="adapter.lora_py",
            kind="adapter",
            version="0.4.1",
            digest_sha256=_hex("adapter.lora_py:0.4.1"),
            seat_id="local_coder_a",
            lock="split",
            metadata={"rank": 16},
        ),
        ComponentNode(
            node_id="ver.pytest_exact",
            kind="verifier",
            version="2.0.0",
            digest_sha256=_hex("ver.pytest_exact:2.0.0"),
            lock="locked",
            metadata={"exact": True},
        ),
        ComponentNode(
            node_id="cfg.budget",
            kind="config",
            version="4.0",
            digest_sha256=_hex("cfg.budget:4.0"),
            lock="locked",
        ),
    ]


def _sample_edges() -> list[tuple[str, str]]:
    return [
        ("cfg.budget", "op.ingest"),
        ("op.ingest", "skill.plan:v1"),
        ("skill.plan:v1", "seat.coder-primary"),
        ("adapter.lora_py", "seat.coder-primary"),
        ("seat.coder-primary", "ver.pytest_exact"),
    ]


def _make_graph(
    recipe_id: str = "recipe.code_fix.v1",
    template_id: str = "tpl.code_fix",
    policy_epoch: str = "v4",
    hardware_regime: str = "rtx5070ti-16gb",
    nodes: list[ComponentNode] | None = None,
    edges: list[tuple[str, str]] | None = None,
) -> RecipeGraph:
    return RecipeGraph(
        recipe_id=recipe_id,
        template_id=template_id,
        nodes=_sample_nodes() if nodes is None else nodes,
        edges=_sample_edges() if edges is None else edges,
        policy_epoch=policy_epoch,
        hardware_regime=hardware_regime,
    )


def test_module_metadata_and_vocabularies():
    assert HANDSFREE_LEVEL == "H0"
    assert DATA_CLASS_MAX == "P0"
    assert VALID_NODE_KINDS == ("operator", "skill", "model_seat", "adapter", "verifier", "config")
    assert VALID_LOCKS == ("locked", "split", "open")
    assert VALID_RECIPE_STATES == (
        "UNKNOWN",
        "SMOKE_PASSED",
        "QUALIFIED_SCOPED",
        "NEEDS_REQUALIFICATION",
        "REVOKED",
    )


def test_dec08_locked_position_refusal_for_model_seat_and_adapter():
    for prohibited_kind in ("model_seat", "adapter"):
        with pytest.raises(LockedPositionViolation) as exc_info:
            ComponentNode(
                node_id=f"bad.{prohibited_kind}",
                kind=prohibited_kind,
                version="1.0",
                digest_sha256=_hex(prohibited_kind),
                seat_id="seat-1",
                lock="locked",
            )
        assert isinstance(exc_info.value, PermissionError)

        # split and open remain valid for model_seat and adapter
        for ok_lock in ("split", "open"):
            node = ComponentNode(
                node_id=f"ok.{prohibited_kind}.{ok_lock}",
                kind=prohibited_kind,
                version="1.0",
                digest_sha256=_hex(f"{prohibited_kind}:{ok_lock}"),
                seat_id="seat-1",
                lock=ok_lock,
            )
            assert node.lock == ok_lock

    # Deterministic/non-model kinds are allowed on locked positions
    for allowed_kind in ("operator", "skill", "verifier", "config"):
        node = ComponentNode(
            node_id=f"locked.{allowed_kind}",
            kind=allowed_kind,
            version="1.0",
            digest_sha256=_hex(allowed_kind),
            lock="locked",
        )
        assert node.lock == "locked"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"node_id": "", "kind": "operator", "version": "1", "digest_sha256": _hex("a")},
        {"node_id": "bad/id", "kind": "operator", "version": "1", "digest_sha256": _hex("a")},
        {"node_id": "has space", "kind": "operator", "version": "1", "digest_sha256": _hex("a")},
        {"node_id": "ok_id", "kind": "unknown_kind", "version": "1", "digest_sha256": _hex("a")},
        {"node_id": "ok_id", "kind": "operator", "version": "1", "digest_sha256": "abc123"},
        {"node_id": "ok_id", "kind": "operator", "version": "1", "digest_sha256": _hex("a").upper()},
        {"node_id": "ok_id", "kind": "operator", "version": " ", "digest_sha256": _hex("a")},
        {"node_id": "ok_id", "kind": "operator", "version": "1", "digest_sha256": _hex("a"), "lock": "sealed"},
        {"node_id": "ok_id", "kind": "operator", "version": "1", "digest_sha256": _hex("a"), "seat_id": "  "},
        {"node_id": "ok_id", "kind": "operator", "version": "1", "digest_sha256": _hex("a"), "metadata": ["not-dict"]},
    ],
)
def test_component_node_input_validation(kwargs):
    with pytest.raises(ValueError):
        ComponentNode(**kwargs)


def test_dag_validation_and_kahn_cycle_detection():
    a = ComponentNode("n.a", "operator", "1", _hex("a"))
    b = ComponentNode("n.b", "skill", "1", _hex("b"))
    c = ComponentNode("n.c", "model_seat", "1", _hex("c"))
    d = ComponentNode("n.d", "verifier", "1", _hex("d"))

    # Valid diamond DAG
    g = RecipeGraph("r.dag", "tpl.dag", [a, b, c, d], [("n.a", "n.b"), ("n.a", "n.c"), ("n.b", "n.d"), ("n.c", "n.d")])
    assert g.topological_order == ("n.a", "n.b", "n.c", "n.d")

    # Self-loop refused
    with pytest.raises(CyclicGraphError):
        RecipeGraph("r.self", "tpl.dag", [a], [("n.a", "n.a")])

    # Direct 2-cycle refused
    with pytest.raises(CyclicGraphError):
        RecipeGraph("r.cyc2", "tpl.dag", [a, b], [("n.a", "n.b"), ("n.b", "n.a")])

    # 3-cycle with incoming tail refused
    with pytest.raises(CyclicGraphError):
        RecipeGraph(
            "r.cyc3",
            "tpl.dag",
            [a, b, c, d],
            [("n.a", "n.b"), ("n.b", "n.c"), ("n.c", "n.d"), ("n.d", "n.b")],
        )

    # Empty nodes, duplicate node_id, missing edge endpoint refused
    with pytest.raises(ValueError):
        RecipeGraph("r.empty", "tpl.dag", [], [])
    with pytest.raises(ValueError):
        RecipeGraph("r.dup", "tpl.dag", [a, ComponentNode("n.a", "operator", "2", _hex("a2"))], [])
    with pytest.raises(ValueError):
        RecipeGraph("r.missing", "tpl.dag", [a, b], [("n.a", "n.nonexistent")])


def test_qualification_fingerprint_insertion_order_invariance_and_sensitivity():
    nodes_a = _sample_nodes()
    edges_a = _sample_edges()
    g1 = _make_graph(nodes=nodes_a, edges=edges_a)

    # Reverse nodes, reverse edges, and flip metadata dict key order
    nodes_b = [
        ComponentNode(
            node_id=n.node_id,
            kind=n.kind,
            version=n.version,
            digest_sha256=n.digest_sha256,
            seat_id=n.seat_id,
            lock=n.lock,
            metadata=dict(reversed(list((n.metadata or {}).items()))),
        )
        for n in reversed(nodes_a)
    ]
    edges_b = list(reversed(edges_a))
    g2 = _make_graph(nodes=nodes_b, edges=edges_b)

    assert len(g1.qualification_fingerprint) == 64
    assert g1.qualification_fingerprint == g2.qualification_fingerprint

    # Changing policy_epoch, hardware_regime, template_id, edge, or node digest changes fingerprint
    assert g1.qualification_fingerprint != _make_graph(policy_epoch="v5").qualification_fingerprint
    assert g1.qualification_fingerprint != _make_graph(hardware_regime="rtx5090-32gb").qualification_fingerprint
    assert g1.qualification_fingerprint != _make_graph(template_id="tpl.other").qualification_fingerprint
    assert g1.qualification_fingerprint != _make_graph(edges=edges_a[:-1]).qualification_fingerprint

    mutated = list(nodes_a)
    mutated[2] = ComponentNode(
        node_id="seat.coder-primary",
        kind="model_seat",
        version="qwen-32b-q4",
        digest_sha256=_hex("seat.coder-primary:q4-v2"),
        seat_id="local_coder_a",
        lock="open",
        metadata={"ctx": 32768},
    )
    assert g1.qualification_fingerprint != _make_graph(nodes=mutated).qualification_fingerprint


def test_run_fingerprint_determinism_and_binding():
    g = _make_graph()
    in_digest_1 = _hex("input:case-1")
    in_digest_2 = _hex("input:case-2")

    fp1 = g.run_fingerprint(in_digest_1)
    fp1_explicit = g.run_fingerprint(in_digest_1, mode="duty")
    fp2 = g.run_fingerprint(in_digest_2, mode="duty")
    fp_practice = g.run_fingerprint(in_digest_1, mode="practice")

    assert len(fp1) == 64
    assert fp1 == fp1_explicit
    assert fp1 != fp2
    assert fp1 != fp_practice

    # Changing graph qualification_fingerprint changes run_fingerprint for identical input+mode
    g_v5 = _make_graph(policy_epoch="v5")
    assert g.run_fingerprint(in_digest_1, mode="duty") != g_v5.run_fingerprint(in_digest_1, mode="duty")

    with pytest.raises(ValueError):
        g.run_fingerprint("not-a-sha256")
    with pytest.raises(ValueError):
        g.run_fingerprint(in_digest_1, mode=" ")


def test_automatic_invalidation_on_component_and_regime_changes_t08_t42(tmp_path: Path):
    db = tmp_path / "v4_recipe_graph.sqlite"
    reg = RecipeGraphRegistry(db)

    g_primary = _make_graph(recipe_id="recipe.primary")
    g_secondary = _make_graph(recipe_id="recipe.secondary", template_id="tpl.secondary")
    # Unrelated recipe sharing NO nodes and already on policy v5 + rtx5090
    unrelated_node = ComponentNode("op.solo", "operator", "1.0", _hex("op.solo:1.0"), lock="locked")
    g_unrelated = RecipeGraph(
        recipe_id="recipe.unrelated",
        template_id="tpl.unrelated",
        nodes=[unrelated_node],
        edges=[],
        policy_epoch="v5",
        hardware_regime="rtx5090-32gb",
    )

    for g in (g_primary, g_secondary, g_unrelated):
        reg.register_recipe(g)
        reg.mark_qualified(g.recipe_id, verifier_id="ver.pytest_exact", receipt_sha256=_hex(f"rcpt:{g.recipe_id}"), scope="duty:repo")
        assert reg.assert_executable(g.recipe_id)["executable"] is True

    # Same-digest update is a no-op
    noop = reg.record_component_update("seat.coder-primary", _hex("seat.coder-primary:q4"))
    assert noop == {"ok": True, "invalidated": [], "count": 0}
    assert reg.assert_executable("recipe.primary")["executable"] is True

    # Upstream model_seat digest change invalidates both referencing recipes, spares unrelated
    res_model = reg.record_component_update(
        "seat.coder-primary",
        _hex("seat.coder-primary:q4-new"),
        new_version="qwen-32b-q4-r2",
        reason="model_weights_updated",
    )
    assert res_model == {"ok": True, "invalidated": ["recipe.primary", "recipe.secondary"], "count": 2}
    assert reg.assert_executable("recipe.unrelated")["executable"] is True

    with pytest.raises(StaleRecipeError) as err:
        reg.assert_executable("recipe.primary")
    assert err.value.state == "NEEDS_REQUALIFICATION"
    assert len(err.value.invalidation_reasons) == 1
    reason_entry = err.value.invalidation_reasons[0]
    assert reason_entry["node_id"] == "seat.coder-primary"
    assert reason_entry["old_digest"] == _hex("seat.coder-primary:q4")
    assert reason_entry["new_digest"] == _hex("seat.coder-primary:q4-new")
    assert reason_entry["reason"] == "model_weights_updated"
    assert isinstance(reason_entry["ts_utc"], float)

    # Helper to clone a graph with one node digest or regime updated
    def _update_node(base: RecipeGraph, nid: str, new_digest: str, new_ver: str) -> RecipeGraph:
        new_nodes = []
        for n in base.nodes:
            if n.node_id == nid:
                new_nodes.append(
                    ComponentNode(
                        node_id=n.node_id,
                        kind=n.kind,
                        version=new_ver,
                        digest_sha256=new_digest,
                        seat_id=n.seat_id,
                        lock=n.lock,
                        metadata=n.metadata,
                    )
                )
            else:
                new_nodes.append(n)
        return RecipeGraph(
            recipe_id=base.recipe_id,
            template_id=base.template_id,
            nodes=new_nodes,
            edges=base.edges,
            policy_epoch=base.policy_epoch,
            hardware_regime=base.hardware_regime,
        )

    # Stale recipe cannot be re-qualified via mark_qualified; must use requalify() with updated graph
    with pytest.raises(StaleRecipeError):
        reg.mark_qualified("recipe.primary", "ver.pytest_exact", _hex("rcpt:stale-bypass"), "duty:repo")

    g_curr = _update_node(g_primary, "seat.coder-primary", _hex("seat.coder-primary:q4-new"), "qwen-32b-q4-r2")
    reg.requalify("recipe.primary", g_curr, "ver.pytest_exact", _hex("rcpt:seat-upd"), "duty:repo")
    assert reg.assert_executable("recipe.primary")["executable"] is True

    # Test adapter, verifier, and operator updates individually, requalifying with updated graph each time
    for node_id, new_digest, new_ver, label in (
        ("adapter.lora_py", _hex("adapter.lora_py:0.5.0"), "0.5.0", "adapter_updated"),
        ("ver.pytest_exact", _hex("ver.pytest_exact:2.1.0"), "2.1.0", "verifier_updated"),
        ("op.ingest", _hex("op.ingest:1.1.0"), "1.1.0", "operator_updated"),
    ):
        upd = reg.record_component_update(node_id, new_digest, new_version=new_ver, reason=label)
        assert "recipe.primary" in upd["invalidated"]
        with pytest.raises(StaleRecipeError):
            reg.assert_executable("recipe.primary")
        g_curr = _update_node(g_curr, node_id, new_digest, new_ver)
        reg.requalify("recipe.primary", g_curr, "ver.pytest_exact", _hex(f"rcpt:{label}"), "duty:repo")
        assert reg.assert_executable("recipe.primary")["executable"] is True

    # Regime change tests: policy_epoch and hardware_regime
    pol = reg.record_regime_change(new_policy_epoch="v5", reason="policy_v5_rollout")
    assert pol == {"ok": True, "invalidated": ["recipe.primary", "recipe.secondary"], "count": 2}
    assert reg.assert_executable("recipe.unrelated")["executable"] is True
    with pytest.raises(StaleRecipeError):
        reg.assert_executable("recipe.primary")

    g_curr = RecipeGraph(
        recipe_id=g_curr.recipe_id,
        template_id=g_curr.template_id,
        nodes=g_curr.nodes,
        edges=g_curr.edges,
        policy_epoch="v5",
        hardware_regime=g_curr.hardware_regime,
    )
    reg.requalify("recipe.primary", g_curr, "ver.pytest_exact", _hex("rcpt:post-policy"), "duty:repo")
    assert reg.assert_executable("recipe.primary")["executable"] is True

    hw = reg.record_regime_change(new_hardware_regime="rtx5090-32gb", reason="gpu_swap")
    assert hw == {"ok": True, "invalidated": ["recipe.primary", "recipe.secondary"], "count": 2}
    assert reg.assert_executable("recipe.unrelated")["executable"] is True
    with pytest.raises(StaleRecipeError):
        reg.assert_executable("recipe.primary")

    with pytest.raises(ValueError):
        reg.record_regime_change()


def test_fail_closed_execution_guard_all_non_executable_and_tampered_states(tmp_path: Path):
    db = tmp_path / "v4_recipe_graph.sqlite"
    reg = RecipeGraphRegistry(db)

    # Missing recipe
    with pytest.raises(RecipeNotFoundError):
        reg.assert_executable("recipe.missing")

    # UNKNOWN
    g = _make_graph(recipe_id="recipe.guard")
    reg.register_recipe(g, initial_state="UNKNOWN")
    with pytest.raises(StaleRecipeError):
        reg.assert_executable("recipe.guard")

    # SMOKE_PASSED
    reg.register_recipe(g, initial_state="SMOKE_PASSED")
    with pytest.raises(StaleRecipeError):
        reg.assert_executable("recipe.guard")

    # Registering with initial_state='QUALIFIED_SCOPED' is explicitly refused (must use mark_qualified)
    with pytest.raises(ValueError):
        reg.register_recipe(g, initial_state="QUALIFIED_SCOPED")
    with pytest.raises(StaleRecipeError):
        reg.assert_executable("recipe.guard")

    # Invalid mark_qualified arguments rejected
    with pytest.raises(ValueError):
        reg.mark_qualified("recipe.guard", "", _hex("rcpt"), "duty")
    with pytest.raises(ValueError):
        reg.mark_qualified("recipe.guard", "ver.1", "short-hex", "duty")
    with pytest.raises(ValueError):
        reg.mark_qualified("recipe.guard", "ver.1", _hex("rcpt"), " ")

    # Properly qualified passes
    reg.mark_qualified("recipe.guard", "ver.pytest_exact", _hex("rcpt:ok"), "duty:unit")
    assert reg.assert_executable("recipe.guard")["executable"] is True

    # Tampering qualified_fingerprint directly in SQLite triggers StaleRecipeError
    conn = sqlite3.connect(str(db))
    try:
        conn.execute(
            "UPDATE recipes SET qualified_fingerprint = ? WHERE recipe_id = ?",
            (_hex("tampered-fp"), "recipe.guard"),
        )
        conn.commit()
    finally:
        conn.close()
    with pytest.raises(StaleRecipeError):
        reg.assert_executable("recipe.guard")

    # Re-qualify, then revoke -> StaleRecipeError, and component update does not un-revoke
    reg.mark_qualified("recipe.guard", "ver.pytest_exact", _hex("rcpt:ok2"), "duty:unit")
    rev = reg.revoke_recipe("recipe.guard", reason="security_advisory")
    assert rev["lineage"][-1]["event"] == "revoked"
    assert rev["lineage"][-1]["reason"] == "security_advisory"
    with pytest.raises(StaleRecipeError) as rev_err:
        reg.assert_executable("recipe.guard")
    assert rev_err.value.state == "REVOKED"
    with pytest.raises(StaleRecipeError):
        reg.mark_qualified("recipe.guard", "ver.pytest_exact", _hex("rcpt:bypass"), "duty:unit")
    upd = reg.record_component_update("seat.coder-primary", _hex("seat.new"))
    assert "recipe.guard" not in upd["invalidated"]
    assert reg.get_recipe("recipe.guard")["state"] == "REVOKED"


def test_full_requalification_lineage_and_diff_recipes(tmp_path: Path):
    db = tmp_path / "v4_recipe_graph.sqlite"
    reg = RecipeGraphRegistry(db)

    g1 = _make_graph(recipe_id="recipe.lin")
    reg.register_recipe(g1)
    q1 = reg.mark_qualified("recipe.lin", "ver.pytest_exact", _hex("rcpt:1"), "duty:coding")
    assert q1["qualified_fingerprint"] == g1.qualification_fingerprint

    # Invalidate due to model update
    new_seat_digest = _hex("seat.coder-primary:q4-v2")
    inv = reg.record_component_update("seat.coder-primary", new_seat_digest, new_version="qwen-32b-q4-v2")
    assert inv["invalidated"] == ["recipe.lin"]
    assert reg.list_recipes()["stale_count"] == 1

    # Construct updated graph: update seat, drop config, add post-verifier skill, update edges
    nodes_v2 = [n for n in _sample_nodes() if n.node_id not in ("seat.coder-primary", "cfg.budget")]
    nodes_v2.append(
        ComponentNode(
            node_id="seat.coder-primary",
            kind="model_seat",
            version="qwen-32b-q4-v2",
            digest_sha256=new_seat_digest,
            seat_id="local_coder_a",
            lock="open",
            metadata={"ctx": 32768},
        )
    )
    nodes_v2.append(
        ComponentNode(
            node_id="skill.lint",
            kind="skill",
            version="1.0.0",
            digest_sha256=_hex("skill.lint:1.0.0"),
            lock="open",
        )
    )
    edges_v2 = [
        ("op.ingest", "skill.plan:v1"),
        ("skill.plan:v1", "seat.coder-primary"),
        ("adapter.lora_py", "seat.coder-primary"),
        ("seat.coder-primary", "skill.lint"),
        ("skill.lint", "ver.pytest_exact"),
    ]
    g2 = RecipeGraph(
        recipe_id="recipe.lin",
        template_id="tpl.code_fix",
        nodes=nodes_v2,
        edges=edges_v2,
        policy_epoch="v4",
        hardware_regime="rtx5070ti-16gb",
    )

    # Structural diff via both module function and registry staticmethod
    diff = diff_recipes(g1, g2)
    assert diff == reg.diff_recipes(g1, g2)
    assert diff["added_nodes"] == ["skill.lint"]
    assert diff["removed_nodes"] == ["cfg.budget"]
    assert len(diff["changed_nodes"]) == 1
    assert diff["changed_nodes"][0]["node_id"] == "seat.coder-primary"
    assert diff["changed_nodes"][0]["old_digest"] == _hex("seat.coder-primary:q4")
    assert diff["changed_nodes"][0]["new_digest"] == new_seat_digest
    assert diff["changed_nodes"][0]["old_version"] == "qwen-32b-q4"
    assert diff["changed_nodes"][0]["new_version"] == "qwen-32b-q4-v2"
    assert ("seat.coder-primary", "skill.lint") in diff["added_edges"]
    assert ("skill.lint", "ver.pytest_exact") in diff["added_edges"]
    assert ("cfg.budget", "op.ingest") in diff["removed_edges"]
    assert ("seat.coder-primary", "ver.pytest_exact") in diff["removed_edges"]
    assert diff["fingerprint_changed"] is True

    # Identical graph diff reports no change
    same_diff = diff_recipes(g1, _make_graph(recipe_id="recipe.lin", nodes=list(reversed(_sample_nodes())), edges=list(reversed(_sample_edges()))))
    assert same_diff["fingerprint_changed"] is False
    assert same_diff["added_nodes"] == []
    assert same_diff["removed_nodes"] == []
    assert same_diff["changed_nodes"] == []
    assert same_diff["added_edges"] == []
    assert same_diff["removed_edges"] == []

    # Requalify with mismatched recipe_id fails
    with pytest.raises(ValueError):
        reg.requalify("recipe.lin", _make_graph(recipe_id="recipe.other"), "ver.pytest_exact", _hex("rcpt:2"), "duty:coding")

    # Full requalification restores QUALIFIED_SCOPED with lineage link to previous_qualification_fingerprint
    q2 = reg.requalify("recipe.lin", g2, "ver.pytest_exact", _hex("rcpt:2"), "duty:coding-v2")
    assert q2["ok"] is True
    assert q2["state"] == "QUALIFIED_SCOPED"
    assert q2["qualification_fingerprint"] == g2.qualification_fingerprint
    assert q2["qualified_fingerprint"] == g2.qualification_fingerprint
    assert q2["previous_qualification_fingerprint"] == g1.qualification_fingerprint
    assert q2["invalidation_reasons"] == []
    assert len(q2["lineage"]) == 2
    assert q2["lineage"][-1]["event"] == "requalified"
    assert q2["lineage"][-1]["previous_qualification_fingerprint"] == g1.qualification_fingerprint
    assert reg.assert_executable("recipe.lin")["executable"] is True
    assert reg.list_recipes()["stale_count"] == 0

    # Updated component table reflects new digest (same new digest -> no-op; deleted cfg.budget -> no-op)
    assert reg.record_component_update("seat.coder-primary", new_seat_digest)["count"] == 0
    assert reg.record_component_update("cfg.budget", _hex("cfg.budget:5.0"))["count"] == 0


def test_sqlite_wal_reload_persistence(tmp_path: Path):
    db = tmp_path / "v4_recipe_graph.sqlite"
    reg1 = RecipeGraphRegistry(db)

    # Confirm WAL mode is active on disk
    conn = sqlite3.connect(str(db))
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        conn.close()
    assert str(mode).lower() == "wal"

    g1 = _make_graph(recipe_id="recipe.persist.a")
    g2 = _make_graph(recipe_id="recipe.persist.b", template_id="tpl.b")
    reg1.register_recipe(g1)
    reg1.mark_qualified("recipe.persist.a", "ver.pytest_exact", _hex("rcpt:a"), "duty:a")
    reg1.register_recipe(g2)
    reg1.mark_qualified("recipe.persist.b", "ver.pytest_exact", _hex("rcpt:b"), "duty:b")
    reg1.record_component_update("adapter.lora_py", _hex("adapter:v2"), reason="adapter_refresh")

    # Reload from fresh registry instance
    reg2 = RecipeGraphRegistry(db)
    listed = reg2.list_recipes()
    assert listed["ok"] is True
    assert len(listed["recipes"]) == 2
    assert listed["stale_count"] == 2
    reloaded_g1 = reg2.get_graph("recipe.persist.a")
    assert reloaded_g1.qualification_fingerprint == g1.qualification_fingerprint
    with pytest.raises(StaleRecipeError):
        reg2.assert_executable("recipe.persist.a")


def test_symlink_and_unsafe_db_path_refusal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # :memory:, URI, and directory paths refused
    with pytest.raises(ValueError):
        RecipeGraphRegistry(":memory:")
    with pytest.raises(ValueError):
        RecipeGraphRegistry("file:test.sqlite?mode=memory")
    with pytest.raises(ValueError):
        RecipeGraphRegistry(tmp_path)

    # Symlink DB file refused
    real_db = tmp_path / "real.sqlite"
    real_db.write_bytes(b"")
    link_db = tmp_path / "link.sqlite"
    try:
        os.symlink(real_db, link_db)
        created_real_symlink = True
    except OSError:
        created_real_symlink = False

    if not created_real_symlink:
        orig_islink = os.path.islink
        monkeypatch.setattr(os.path, "islink", lambda p: Path(p) == link_db or orig_islink(p))

    with pytest.raises(PermissionError):
        RecipeGraphRegistry(link_db)

    # Symlink parent directory refused
    real_dir = tmp_path / "real_dir"
    real_dir.mkdir()
    link_dir = tmp_path / "link_dir"
    try:
        os.symlink(real_dir, link_dir, target_is_directory=True)
        created_dir_symlink = True
    except OSError:
        created_dir_symlink = False

    if not created_dir_symlink:
        orig_islink2 = os.path.islink
        monkeypatch.setattr(os.path, "islink", lambda p: Path(p) == link_dir or orig_islink2(p))

    with pytest.raises(PermissionError):
        RecipeGraphRegistry(link_dir / "v4_recipe_graph.sqlite")

    # Symlink WAL sidecar refused
    wal_db = tmp_path / "sidecar_test.sqlite"
    wal_sidecar = Path(f"{wal_db}-wal")
    orig_islink3 = os.path.islink
    monkeypatch.setattr(os.path, "islink", lambda p: Path(p) == wal_sidecar or orig_islink3(p))
    with pytest.raises(PermissionError):
        RecipeGraphRegistry(wal_db)


def test_tampered_graph_json_fails_closed(tmp_path: Path):
    db = tmp_path / "v4_recipe_graph.sqlite"
    reg = RecipeGraphRegistry(db)
    g = _make_graph(recipe_id="recipe.tamper")
    reg.register_recipe(g)
    reg.mark_qualified("recipe.tamper", "ver.pytest_exact", _hex("rcpt:tamper"), "duty:repo")
    assert reg.assert_executable("recipe.tamper")["executable"] is True

    # Mutate stored graph_json directly while keeping qualification_fingerprint == qualified_fingerprint
    tampered = g.to_dict()
    tampered["policy_epoch"] = "v999-tampered"
    conn = sqlite3.connect(str(db))
    try:
        conn.execute(
            "UPDATE recipes SET graph_json = ? WHERE recipe_id = ?",
            (json.dumps(tampered, sort_keys=True), "recipe.tamper"),
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(StaleRecipeError):
        reg.assert_executable("recipe.tamper")


def test_stdlib_only_and_zero_forbidden_imports():
    src = Path(rg.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    stdlib = sys.stdlib_module_names
    forbidden_network = {"socket", "urllib", "http", "ftplib", "smtplib", "xmlrpc", "ssl"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                assert top in stdlib or top == "scaffold", f"non-stdlib import: {top}"
                assert top not in forbidden_network, f"network import forbidden: {top}"
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                top = node.module.split(".")[0]
                assert top in stdlib or top == "scaffold", f"non-stdlib import: {top}"
                assert top not in forbidden_network, f"network import forbidden: {top}"
    low = src.lower()
    for banned in ("litellm", "mellow", "pickle"):
        assert banned not in low, f"banned token found: {banned}"


# ---------------------------------------------------------------------------
# Wave 3 Opus Rev 1 Regression Probes (U1 - U8 + UNC/container path refusal)
# ---------------------------------------------------------------------------


def test_u1_mark_qualified_refuses_stale_recipe(tmp_path: Path):
    """U1: mark_qualified() must refuse NEEDS_REQUALIFICATION and superseded digests/regimes."""
    db = tmp_path / "v4_recipe_graph.sqlite"
    reg = RecipeGraphRegistry(db)
    g = _make_graph(recipe_id="recipe.u1")
    reg.register_recipe(g)
    reg.mark_qualified("recipe.u1", "ver.pytest_exact", _hex("rcpt:u1-init"), "duty:repo")

    # Component update moves recipe to NEEDS_REQUALIFICATION
    reg.record_component_update("seat.coder-primary", _hex("seat.coder-primary:v2"), new_version="q4-v2")
    assert reg.get_recipe("recipe.u1")["state"] == "NEEDS_REQUALIFICATION"

    # mark_qualified on NEEDS_REQUALIFICATION must fail closed
    with pytest.raises(StaleRecipeError) as err:
        reg.mark_qualified("recipe.u1", "ver.pytest_exact", _hex("rcpt:u1-stale"), "duty:repo")
    assert err.value.state == "NEEDS_REQUALIFICATION"
    assert reg.get_recipe("recipe.u1")["state"] == "NEEDS_REQUALIFICATION"
    with pytest.raises(StaleRecipeError):
        reg.assert_executable("recipe.u1")

    # Even if DB state were tampered back to UNKNOWN, component_registry check still blocks mark_qualified
    conn = sqlite3.connect(str(db))
    try:
        conn.execute("UPDATE recipes SET state = 'UNKNOWN', invalidation_reasons_json = '[]' WHERE recipe_id = 'recipe.u1'")
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(StaleRecipeError) as err2:
        reg.mark_qualified("recipe.u1", "ver.pytest_exact", _hex("rcpt:u1-tampered"), "duty:repo")
    assert any(r.get("node_id") == "seat.coder-primary" for r in err2.value.invalidation_reasons)


def test_u2_requalify_refuses_superseded_digest_and_old_regime(tmp_path: Path):
    """U2: requalify() with superseded digest or old regime must be refused even if another node changed."""
    db = tmp_path / "v4_recipe_graph.sqlite"
    reg = RecipeGraphRegistry(db)
    g1 = _make_graph(recipe_id="recipe.u2")
    reg.register_recipe(g1)
    reg.mark_qualified("recipe.u2", "ver.pytest_exact", _hex("rcpt:u2-1"), "duty:repo")

    new_seat_digest = _hex("seat.coder-primary:v2")
    reg.record_component_update("seat.coder-primary", new_seat_digest, new_version="v2")

    # Unchanged graph refused
    with pytest.raises(StaleRecipeError):
        reg.requalify("recipe.u2", g1, "ver.pytest_exact", _hex("rcpt:u2-same"), "duty:repo")

    # Graph with a different node changed (new fingerprint) but STILL old seat digest -> refused!
    nodes_still_stale = [n for n in _sample_nodes() if n.node_id != "cfg.budget"]
    nodes_still_stale.append(
        ComponentNode("cfg.budget", "config", "4.1", _hex("cfg.budget:4.1"), lock="locked")
    )
    g_still_stale = _make_graph(recipe_id="recipe.u2", nodes=nodes_still_stale)
    assert g_still_stale.qualification_fingerprint != g1.qualification_fingerprint
    with pytest.raises(StaleRecipeError) as err:
        reg.requalify("recipe.u2", g_still_stale, "ver.pytest_exact", _hex("rcpt:u2-stale"), "duty:repo")
    assert any(r.get("node_id") == "seat.coder-primary" for r in err.value.invalidation_reasons)

    # Also record a regime change; graph with updated seat but old policy_epoch must be refused
    reg.record_regime_change(new_policy_epoch="v5", new_hardware_regime="rtx5090-32gb")
    nodes_fresh_seat = [n for n in _sample_nodes() if n.node_id != "seat.coder-primary"]
    nodes_fresh_seat.append(
        ComponentNode(
            "seat.coder-primary",
            "model_seat",
            "v2",
            new_seat_digest,
            seat_id="local_coder_a",
            lock="open",
            metadata={"ctx": 32768},
        )
    )
    g_old_regime = _make_graph(recipe_id="recipe.u2", nodes=nodes_fresh_seat, policy_epoch="v4", hardware_regime="rtx5070ti-16gb")
    with pytest.raises(StaleRecipeError) as reg_err:
        reg.requalify("recipe.u2", g_old_regime, "ver.pytest_exact", _hex("rcpt:u2-old-reg"), "duty:repo")
    reasons = {r.get("reason") for r in reg_err.value.invalidation_reasons}
    assert "policy_epoch_mismatch" in reasons
    assert "hardware_regime_mismatch" in reasons

    # Fully updated graph (fresh seat + v5 + rtx5090-32gb) succeeds
    g_fresh = _make_graph(recipe_id="recipe.u2", nodes=nodes_fresh_seat, policy_epoch="v5", hardware_regime="rtx5090-32gb")
    rec = reg.requalify("recipe.u2", g_fresh, "ver.pytest_exact", _hex("rcpt:u2-ok"), "duty:repo")
    assert rec["state"] == "QUALIFIED_SCOPED"
    assert reg.assert_executable("recipe.u2")["executable"] is True


def test_u3_register_recipe_with_superseded_digest_or_regime_marked_stale_and_blocked(tmp_path: Path):
    """U3: register_recipe() after component/regime update marks stale recipe NEEDS_REQUALIFICATION and refuses qualification & execution."""
    db = tmp_path / "v4_recipe_graph.sqlite"
    reg = RecipeGraphRegistry(db)

    # Record component digest and regime BEFORE any recipe is registered
    reg.record_component_update("seat.coder-primary", _hex("seat.coder-primary:v9"), new_version="v9")
    reg.record_regime_change(new_policy_epoch="v6")

    # Reload from disk to verify durable persistence of component_registry & regime_state
    reg2 = RecipeGraphRegistry(db)
    g_old = _make_graph(recipe_id="recipe.u3", policy_epoch="v4")
    rec = reg2.register_recipe(g_old, initial_state="SMOKE_PASSED")
    assert rec["state"] == "NEEDS_REQUALIFICATION"
    assert len(rec["invalidation_reasons"]) == 2
    assert any(r.get("node_id") == "seat.coder-primary" for r in rec["invalidation_reasons"])
    assert any(r.get("reason") == "policy_epoch_mismatch" for r in rec["invalidation_reasons"])

    with pytest.raises(StaleRecipeError):
        reg2.mark_qualified("recipe.u3", "ver.pytest_exact", _hex("rcpt:u3-deny"), "duty:repo")
    with pytest.raises(StaleRecipeError):
        reg2.assert_executable("recipe.u3")

    # Even if a SQL tamper sets state=QUALIFIED_SCOPED & qualified_fingerprint=qualification_fingerprint,
    # assert_executable() still runs _check_graph_against_current_state and refuses!
    conn = sqlite3.connect(str(db))
    try:
        conn.execute(
            """
            UPDATE recipes
            SET state = 'QUALIFIED_SCOPED',
                qualified_fingerprint = qualification_fingerprint,
                invalidation_reasons_json = '[]'
            WHERE recipe_id = 'recipe.u3'
            """
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(StaleRecipeError) as exec_err:
        reg2.assert_executable("recipe.u3")
    assert any(r.get("node_id") == "seat.coder-primary" for r in exec_err.value.invalidation_reasons)
    assert reg2.list_recipes()["stale_count"] == 1


def test_u4_revocation_cannot_be_erased_and_records_lineage(tmp_path: Path):
    """U4: REVOKED recipe cannot be overwritten by register_recipe or unchanged requalify; valid requalify logs lineage."""
    db = tmp_path / "v4_recipe_graph.sqlite"
    reg = RecipeGraphRegistry(db)
    g1 = _make_graph(recipe_id="recipe.u4")
    reg.register_recipe(g1)
    reg.mark_qualified("recipe.u4", "ver.pytest_exact", _hex("rcpt:u4-1"), "duty:repo")
    rev = reg.revoke_recipe("recipe.u4", reason="cve_2026_001")
    assert rev["state"] == "REVOKED"
    assert [e["event"] for e in rev["lineage"]] == ["qualified", "revoked"]

    # register_recipe cannot erase REVOKED (neither with same graph nor with a new graph)
    with pytest.raises(StaleRecipeError) as reg_err:
        reg.register_recipe(g1)
    assert reg_err.value.state == "REVOKED"

    g2_nodes = [n for n in _sample_nodes() if n.node_id != "op.ingest"]
    g2_nodes.append(
        ComponentNode("op.ingest", "operator", "1.0.1", _hex("op.ingest:1.0.1"), lock="locked")
    )
    g2 = _make_graph(recipe_id="recipe.u4", nodes=g2_nodes)
    with pytest.raises(StaleRecipeError):
        reg.register_recipe(g2)
    # State and invalidation reasons remain intact
    still_rev = reg.get_recipe("recipe.u4")
    assert still_rev["state"] == "REVOKED"
    assert any(r.get("reason") == "cve_2026_001" for r in still_rev["invalidation_reasons"])

    # requalify with unchanged graph is refused
    with pytest.raises(StaleRecipeError):
        reg.requalify("recipe.u4", g1, "ver.pytest_exact", _hex("rcpt:u4-unchanged"), "duty:repo")

    # requalify with genuinely updated graph succeeds and records explicit requalified_from_revoked lineage
    q2 = reg.requalify("recipe.u4", g2, "ver.pytest_exact", _hex("rcpt:u4-2"), "duty:repo")
    assert q2["state"] == "QUALIFIED_SCOPED"
    assert q2["previous_qualification_fingerprint"] == g1.qualification_fingerprint
    assert [e["event"] for e in q2["lineage"]] == ["qualified", "revoked", "requalified_from_revoked"]
    assert q2["lineage"][-1]["previous_qualification_fingerprint"] == g1.qualification_fingerprint
    assert q2["lineage"][-1]["previous_state"] == "REVOKED"
    assert reg.assert_executable("recipe.u4")["executable"] is True


def test_u5_record_regime_change_invalidates_unknown_and_smoke_passed(tmp_path: Path):
    """U5: record_regime_change() must invalidate UNKNOWN and SMOKE_PASSED recipes too, while sparing REVOKED."""
    db = tmp_path / "v4_recipe_graph.sqlite"
    reg = RecipeGraphRegistry(db)

    g_unk = _make_graph(recipe_id="recipe.u5.unknown", policy_epoch="v4")
    g_smoke = _make_graph(recipe_id="recipe.u5.smoke", policy_epoch="v4")
    g_rev = _make_graph(recipe_id="recipe.u5.revoked", policy_epoch="v4")
    g_v5 = _make_graph(recipe_id="recipe.u5.already_v5", policy_epoch="v5")

    reg.register_recipe(g_unk, initial_state="UNKNOWN")
    reg.register_recipe(g_smoke, initial_state="SMOKE_PASSED")
    reg.register_recipe(g_rev, initial_state="UNKNOWN")
    reg.revoke_recipe("recipe.u5.revoked", reason="retired")
    reg.register_recipe(g_v5, initial_state="UNKNOWN")

    res = reg.record_regime_change(new_policy_epoch="v5", reason="policy_v5")
    assert res["invalidated"] == ["recipe.u5.smoke", "recipe.u5.unknown"]
    assert res["count"] == 2
    assert reg.get_recipe("recipe.u5.unknown")["state"] == "NEEDS_REQUALIFICATION"
    assert reg.get_recipe("recipe.u5.smoke")["state"] == "NEEDS_REQUALIFICATION"
    assert reg.get_recipe("recipe.u5.revoked")["state"] == "REVOKED"
    assert reg.get_recipe("recipe.u5.already_v5")["state"] == "UNKNOWN"

    # Invalidated UNKNOWN / SMOKE_PASSED recipes cannot qualify via mark_qualified
    for rid in ("recipe.u5.unknown", "recipe.u5.smoke"):
        with pytest.raises(StaleRecipeError):
            reg.mark_qualified(rid, "ver.pytest_exact", _hex(f"rcpt:{rid}"), "duty:repo")

    # Already-v5 recipe can still qualify cleanly
    q = reg.mark_qualified("recipe.u5.already_v5", "ver.pytest_exact", _hex("rcpt:v5"), "duty:repo")
    assert q["state"] == "QUALIFIED_SCOPED"


def test_u6_component_node_metadata_is_deeply_immutable():
    """U6: Mutating caller dict or ComponentNode.metadata cannot corrupt node or fingerprint."""
    caller_meta = {"nested": {"k": 1}, "tags": ["a", "b"]}
    node = ComponentNode(
        node_id="op.immut",
        kind="operator",
        version="1.0",
        digest_sha256=_hex("op.immut:1.0"),
        lock="locked",
        metadata=caller_meta,
    )
    g = RecipeGraph("recipe.u6", "tpl.u6", [node], [])
    fp_before = g.qualification_fingerprint

    # Mutating caller's dict after construction does not affect node or fingerprint
    caller_meta["nested"]["k"] = 999
    caller_meta["tags"].append("mutated")
    caller_meta["extra"] = True
    assert node.metadata["nested"]["k"] == 1
    assert node.metadata["tags"] == ("a", "b")
    assert "extra" not in node.metadata
    assert g._compute_qualification_fingerprint() == fp_before

    # Direct mutation of node.metadata or nested mapping raises TypeError
    with pytest.raises(TypeError):
        node.metadata["extra"] = "bad"  # type: ignore[index]
    with pytest.raises(TypeError):
        node.metadata["nested"]["k"] = 2  # type: ignore[index]
    assert isinstance(node.metadata["tags"], tuple)
    assert g._compute_qualification_fingerprint() == fp_before


def test_u7_register_recipe_refuses_initial_state_qualified_scoped(tmp_path: Path):
    """U7: register_recipe() must refuse initial_state='QUALIFIED_SCOPED' with ValueError."""
    reg = RecipeGraphRegistry(tmp_path / "v4_recipe_graph.sqlite")
    g = _make_graph(recipe_id="recipe.u7")
    with pytest.raises(ValueError, match="QUALIFIED_SCOPED"):
        reg.register_recipe(g, initial_state="QUALIFIED_SCOPED")
    with pytest.raises(RecipeNotFoundError):
        reg.get_recipe("recipe.u7")


def test_u8_from_dict_rejects_non_two_element_edges():
    """U8: RecipeGraph.from_dict() must reject 3-element edges and malformed edge entries instead of truncating."""
    g = _make_graph(recipe_id="recipe.u8")
    payload = g.to_dict()

    # 3-element edge must raise ValueError (never silently truncate)
    bad_3 = dict(payload)
    bad_3["edges"] = [["cfg.budget", "op.ingest", "extra_weight"]]
    with pytest.raises(ValueError, match="2-element"):
        RecipeGraph.from_dict(bad_3)

    # 1-element edge refused
    bad_1 = dict(payload)
    bad_1["edges"] = [["cfg.budget"]]
    with pytest.raises(ValueError, match="2-element"):
        RecipeGraph.from_dict(bad_1)

    # 2-character string edge refused
    bad_str = dict(payload)
    bad_str["edges"] = ["ab"]
    with pytest.raises(ValueError, match="2-element"):
        RecipeGraph.from_dict(bad_str)

    # Mapping edge refused
    bad_map = dict(payload)
    bad_map["edges"] = [{0: "cfg.budget", 1: "op.ingest"}]
    with pytest.raises(ValueError, match="2-element"):
        RecipeGraph.from_dict(bad_map)


def test_unc_and_container_db_paths_refused(monkeypatch: pytest.MonkeyPatch):
    """UNC and container-mounted SQLite paths must be refused via assert_local_sqlite_path and fallback."""
    bad_paths = [
        r"\\server\share\v4_recipe_graph.sqlite",
        "//server/share/v4_recipe_graph.sqlite",
        r"\\?\UNC\server\share\v4_recipe_graph.sqlite",
        r"\\wsl$\Ubuntu\tmp\v4_recipe_graph.sqlite",
        "/mnt/c/temp/v4_recipe_graph.sqlite",
        "/host_mnt/c/temp/v4_recipe_graph.sqlite",
    ]
    for bad in bad_paths:
        with pytest.raises(RuntimeError):
            RecipeGraphRegistry(bad)

    # Verify stdlib fallback also refuses UNC/container paths when external import is absent
    monkeypatch.setattr(rg, "_external_assert_local_sqlite_path", None)
    for bad in bad_paths:
        with pytest.raises(RuntimeError):
            RecipeGraphRegistry(bad)


