"""Tests for nanolize lean-code refactor rules & skeleton compressor (#11)."""
from __future__ import annotations

from pathlib import Path

from scaffold.skills.nanolize_rules import analyze_python_file, audit_repo_leanness, compress_python_skeleton


def test_nanolize_detects_unused_imports_long_func_and_deep_nesting(tmp_path: Path):
    src = (
        '"""Sample module docstring."""\n'
        "import os\n"
        "import json\n"
        "\n"
        "def deep_and_long(a, b, c, d, e):\n"
        "    if a:\n"
        "        if b:\n"
        "            if c:\n"
        "                if d:\n"
        "                    if e:\n"
        "                        return json.dumps({'ok': True})\n"
        + ("    x = 1\n" * 15)
        + "    return str(x)\n"
    )
    f = tmp_path / "bloated.py"
    f.write_text(src, encoding="utf-8")

    rep = analyze_python_file(f, root=tmp_path, max_func_lines=12, max_nesting=3)
    rules = {hit["rule_id"] for hit in rep["findings"]}
    assert "NANO-UNUSED-IMPORT" in rules
    assert "NANO-LONG-FUNC" in rules
    assert "NANO-DEEP-NESTING" in rules

    sk = compress_python_skeleton(src)
    assert "def deep_and_long(a, b, c, d, e): ..." in sk["skeleton"]
    assert sk["compression_ratio"] > 0.5

    dir_rep = audit_repo_leanness(tmp_path)
    assert dir_rep["scanned_files"] == 1
    assert dir_rep["finding_count"] >= 2
