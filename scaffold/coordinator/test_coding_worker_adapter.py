"""Tests for Local Coding Worker Protocol Adapter (#14 Cline)."""
from __future__ import annotations

from pathlib import Path

import pytest

from scaffold.coordinator.coding_worker_adapter import create_coding_task_envelope, verify_worker_result_scope


def test_coding_worker_envelope_confinement_p0_and_scope_check(tmp_path: Path):
    # Cloud LLM URL refused (Charter P0)
    with pytest.raises(ValueError, match="loopback LLM"):
        create_coding_task_envelope(
            objective="fix bug",
            workspace_root=tmp_path,
            allowed_paths=["app/main.py"],
            llm_base_url="https://api.openai.com/v1",
        )

    # Path traversal refused
    with pytest.raises(ValueError, match="escapes workspace_root"):
        create_coding_task_envelope(
            objective="escape",
            workspace_root=tmp_path,
            allowed_paths=["../outside.py"],
        )

    # Immutable governance zone refused
    with pytest.raises(PermissionError, match="immutable governance zone"):
        create_coding_task_envelope(
            objective="edit gate",
            workspace_root=tmp_path,
            allowed_paths=["scaffold/v4_governance/reforge_gate.py"],
        )

    env = create_coding_task_envelope(
        objective="Add helper to app/utils.py",
        workspace_root=tmp_path,
        allowed_paths=["app/utils.py", "app/helpers"],
    )
    assert env.llm_base_url == "http://127.0.0.1:8080/v1"

    ok = verify_worker_result_scope(env, ["app/utils.py", "app/helpers/fmt.py"])
    assert ok["ok"] is True
    assert ok["ready_for_build_review_loop"] is True

    bad = verify_worker_result_scope(env, ["app/utils.py", "other/secret.py", "pins.yaml"])
    assert bad["ok"] is False
    assert any("out_of_scope:other/secret.py" in v for v in bad["violations"])
    assert any("immutable_zone:pins.yaml" in v for v in bad["violations"])
