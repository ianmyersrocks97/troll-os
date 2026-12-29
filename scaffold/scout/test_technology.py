"""In-memory fixtures only. No tools, model downloads or network access."""
import re

import pytest

from . import technology as tech


def rows(files, skipped=0):
    result = tech.audit(files, lambda: False, skipped)
    lines = result.splitlines()
    table = {int(line[7:10]): [cell.strip() for cell in line.split("|")[1:-1]]
             for line in lines if line.startswith("| HIVE-")}
    assert list(table) == list(range(501, 601))
    assert all(len(row) == 7 for row in table.values())
    assert "Verified 0" in lines[4] and sum(map(int, re.findall(r" \d+", lines[4]))) == 100
    return table


def test_reference_ids_and_operation_specific_leads():
    table = rows({"work.py": b"import networkx as nx\nx = nx.find_cycle(g)\n# nx.transitive_reduction(g)\n",
                  "docs/guide.md": b"simple_cycles(G)", "tests/filters.py": b"freezedetect",
                  "receipts/pass.json": b'{"status":"PASS","tool":"find_cycle"}'})
    assert table[501][4] == "Partial" and "work.py:2" in table[501][5]
    assert table[502][4] == table[505][4] == table[511][4] == "Reference only"
    assert "test" in table[511][5]
    assert table[516][4] == "No evidence"


def test_manifests_and_cache_never_establish_live_installation():
    table = rows({"package.json": b'{"dependencies":{"better-sqlite3":"9.0"}}',
                  "pyproject.toml": b'dependencies = ["networkx"]',
                  "model-cache/models--openai--clip_vit_base_patch32/snapshots/v1/manifest.json": b'{}',
                  "catalog.json": b'{"alias":"DepthAnything"}',
                  "scipy-2.dist-info/METADATA": b'Name: scipy\nVersion: 2.3.4'})
    for n in (501, 506):
        assert table[n][3:5] == ["Declared", "Reference only"]
    assert table[546][3:5] == ["Cached metadata only", "Reference only"]
    assert table[547][3] == "Unknown" and "checkpoint name" not in table[547][5]
    assert table[516][3:5] == ["Installed metadata only", "Reference only"]


def test_split_git_and_import_alias():
    table = rows({"code.py": b"""from networkx import find_cycle as check
ans = check(g)
run(["git", "worktree", "list"])
git(repo, 'blame', name)
subprocess.run(['git', 'range-diff', a, b])
"""})
    assert "import alias" in table[501][5]
    assert all(table[n][4] == "Partial" for n in (551, 552, 554))
    assert table[553][4] == table[555][4] == "No evidence"


def test_registration_in_another_root_is_insufficient():
    adapter = b"""from .core import Tool
def _freeze_run(d, root):
    frames = _measure(path, "freezedetect")
    return frames
TOOLS = [
    Tool(631, _freeze_run, example, check),
]
"""
    registry = b"""_PACKS = ("recording_checks",)
for name in _PACKS:
    registered[tool.id] = tool
def get_tool(key):
    return registered[key]
"""
    dispatch = b"tool = get_tool(key)\nresult = execute(tool, request)"
    files = {"a/capabilities/recording_checks.py": adapter, "a/capabilities/operations.py": registry,
             "b/coordinator/operation_intent.py": dispatch}
    assert rows(files)[511][4] == "Partial"
    files["a/coordinator/operation_intent.py"] = dispatch
    table = rows(files)
    assert table[511][4] == "Wired" and "Tool 631" in table[511][5]
    assert table[512][4] == "No evidence"
    files["a/capabilities/recording_checks.py"] = adapter.replace(b"freezedetect", b"other")
    assert rows(files)[511][4] == "Partial"


def test_stops_privacy_and_gaps():
    files = {"../etc/passwd": b"not part of the snapshot", "safe.py": b"print('never echo this string')",
             "key.pem": b"never echo this", "model.onnx": b"find_cycle", "a.py": b"secret_key='never echo this'"}
    result = tech.audit(files, lambda: False, 2)
    assert "never echo" not in result and "passwd" not in result and "6 skipped" in result
    assert rows(files)[501][4] == "Unknown"
    with pytest.raises(InterruptedError):
        tech.audit(files, lambda: True)
    with pytest.raises(ValueError):
        tech.audit({"a.py": b"x" * (tech.code_scope.MAX_BYTES + 1)}, lambda: False)


def test_matching_model_class_cannot_prove_checkpoint_and_duplicates_are_flagged():
    table = rows({"one.py": b"from transformers import CLIPModel", "note.md": b"CLIPModel"})
    assert table[546][3:5] == ["Unknown", "Reference only"]
    duplicate = tech.audit({"a.py": b"nx.find_cycle(g)", "b.py": b"nx.simple_cycles(g)"}, lambda: False)
    assert "Multiple candidate files for 501" in duplicate


def test_timeout_is_unknown(monkeypatch):
    monkeypatch.setattr(tech, "_SECONDS", -1)
    assert rows({"x.py": b"nx.find_cycle(g)"})[501][4] == "Unknown"


def test_installed_uses_real_registry_and_rejects_changed_adapter(monkeypatch):
    from scaffold.capabilities import operations
    from scaffold.scout import connected
    monkeypatch.setattr(connected, "listed", lambda k: k == "HIVE-717")
    monkeypatch.setattr(operations, "OPERATIONS", {**operations.OPERATIONS, "HIVE-621": operations.OPERATIONS["HIVE-622"]})
    result = tech.installed_report(lambda: False)
    table = {int(r[7:10]): r for r in result.splitlines() if r.startswith("| HIVE-")}
    assert list(table) == list(range(501, 601))
    assert "| Unknown |" in table[501] and "unconfirmed mapping" in table[501]
    assert "| Wired | HIVE-622" in table[502]
    assert "| Partial | HIVE-629" in table[509]
    assert "Find a model for" in table[544]
    assert "Kept model listed" in table[597]
    assert "Verified 0" in result
    with pytest.raises(InterruptedError):
        tech.installed_report(lambda: True)
