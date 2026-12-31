"""Tests for Local SQLite Context & Provenance Graph (#3 Semantica)."""
from __future__ import annotations

from pathlib import Path

import pytest

from scaffold.learning.context_graph import LocalContextGraph


def test_context_graph_traversal_context_pack_and_provenance_invalidation(tmp_path: Path):
    g = LocalContextGraph(tmp_path / "context.sqlite3")
    g.upsert_node("task:42", kind="task", label="Build 3D kiosk", source_id="plan-v1")
    g.upsert_node("desk:craft_workbench", kind="desk", label="Craft Workbench", source_id="catalog")
    g.upsert_node("artifact:kiosk.glb", kind="artifact", label="Watertight kiosk mesh", source_id="plan-v1")
    g.upsert_node("rule:d13", kind="rule", label="No AGPL in public OS image", source_id="decisions")

    g.add_edge("task:42", "assigned_to", "desk:craft_workbench", source_id="plan-v1")
    g.add_edge("task:42", "produced", "artifact:kiosk.glb", source_id="plan-v1")
    g.add_edge("desk:craft_workbench", "governed_by", "rule:d13", source_id="catalog")

    sub = g.neighbors("task:42", depth=2)
    node_ids = {n["node_id"] for n in sub["nodes"]}
    assert node_ids == {"task:42", "desk:craft_workbench", "artifact:kiosk.glb", "rule:d13"}

    pack = g.context_pack("task:42", depth=2)
    assert "(task:42) --produced--> (artifact:kiosk.glb)" in pack
    assert "No AGPL in public OS image" in pack

    # Provenance invalidation of plan-v1 hides plan-v1 nodes & edges cleanly without deleting catalog/rule nodes
    inv = g.invalidate_source("plan-v1")
    assert inv["invalidated_nodes"] == 2
    assert inv["invalidated_edges"] >= 2
    assert g.neighbors("task:42")["nodes"] == []
    desk_sub = g.neighbors("desk:craft_workbench")
    assert {n["node_id"] for n in desk_sub["nodes"]} == {"desk:craft_workbench", "rule:d13"}

    with pytest.raises(ValueError, match="unsupported node kind"):
        g.upsert_node("bad", kind="unknown", label="x")
