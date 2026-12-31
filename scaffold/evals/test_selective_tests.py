"""Tests for affected-test selector (Phase 1 #5 + #1)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from scaffold.evals.selective_tests import is_immutable_zone_path, select_affected_tests


def test_select_affected_tests_python_ast_and_js_imports(tmp_path: Path):
    # Mini Python + JS workspace
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "core.py").write_text("def add(a, b): return a + b\n", encoding="utf-8")
    (pkg / "service.py").write_text("from pkg.core import add\ndef run(): return add(1, 2)\n", encoding="utf-8")
    (pkg / "test_service.py").write_text("from pkg import service\ndef test_ok(): assert service.run() == 3\n", encoding="utf-8")
    (pkg / "test_unrelated.py").write_text("def test_other(): assert True\n", encoding="utf-8")

    js = tmp_path / "web"
    js.mkdir()
    (js / "math.js").write_text("export const dbl = (x) => x * 2;\n", encoding="utf-8")
    (js / "math.test.js").write_text("import { dbl } from './math.js';\nconsole.log(dbl(2));\n", encoding="utf-8")

    # Changing core.py transitively selects pkg/test_service.py (core -> service -> test_service)
    plan = select_affected_tests(["pkg/core.py"], repo_root=tmp_path)
    assert plan["python_tests"] == ["pkg/test_service.py"]
    assert "pkg/test_unrelated.py" not in plan["selected_tests"]
    assert plan["is_early_feedback_only"] is True
    assert plan["full_suite_required"] is True
    assert plan["r3_grant_required"] is True
    assert plan["human_review_required"] is False

    # Changing web/math.js selects web/math.test.js
    js_plan = select_affected_tests(["web/math.js"], repo_root=tmp_path)
    assert js_plan["js_tests"] == ["web/math.test.js"]


def test_immutable_governance_zones_always_require_human_review(tmp_path: Path):
    for p in (
        "scaffold/v4_governance/reforge_gate.py",
        "decisions/D23.md",
        "evals/level_a_manifest.json",
        "pins.yaml",
        "scaffold/harmonia/egress.py",
        ".github/workflows/ci.yml",
        ".git/config",
        ".env",
        "conftest.py",
        "uv.lock",
        "scaffold/v4_runtime/__init__.py",
    ):
        assert is_immutable_zone_path(p) is True, f"expected forbidden: {p}"

    assert is_immutable_zone_path("scaffold/coordinator/trollie_dialogue.py") is False

    plan = select_affected_tests(["scaffold/v4_governance/reforge_gate.py"], repo_root=tmp_path)
    assert plan["immutable_zone_touches"] == ["scaffold/v4_governance/reforge_gate.py"]
    assert plan["human_review_required"] is True
    assert plan["full_suite_required"] is True
    assert plan["r3_grant_required"] is True


def test_code_review_graph_sqlite_integration(tmp_path: Path):
    crg_dir = tmp_path / ".code-review-graph"
    crg_dir.mkdir()
    db = crg_dir / "graph.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE nodes (qualified_name TEXT, file_path TEXT)")
    conn.execute("CREATE TABLE edges (source_qualified TEXT, target_qualified TEXT)")
    conn.execute("INSERT INTO nodes VALUES ('mod.alpha', 'mod/alpha.py')")
    conn.execute("INSERT INTO nodes VALUES ('mod.test_alpha.test_it', 'mod/test_alpha.py')")
    conn.execute("INSERT INTO edges VALUES ('mod.test_alpha.test_it', 'mod.alpha')")
    conn.commit()
    conn.close()

    plan = select_affected_tests(["mod/alpha.py"], repo_root=tmp_path)
    assert plan["backend"] == "code_review_graph+ast_fallback"
    assert "mod/test_alpha.py" in plan["python_tests"]
    assert plan["reasons"]["mod/test_alpha.py"] == "code_review_graph_impact"
