"""Tests for T2-gated Claude / Codex coding-agent escalation bridge."""
from __future__ import annotations

from pathlib import Path

import pytest

from scaffold.coordinator.agent_escalation import (
    AgentEscalationBroker,
    EscalationBlockedError,
    list_available_agents,
)


def _make_workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "app.py").write_text("def greet():\n    return 'hello'\n", encoding="utf-8")
    return ws


def test_list_available_agents_returns_all_providers():
    agents = list_available_agents()
    providers = {a["provider"] for a in agents}
    assert {"claude", "codex", "opencode", "cursor"} <= providers
    assert all("$0" in a["subscription_class"] for a in agents)


def test_propose_and_confirm_happy_path_and_no_replay(tmp_path: Path):
    ws = _make_workspace(tmp_path)
    calls = []

    def fake_runner(**kwargs):
        calls.append(kwargs)
        (ws / "app.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
        return {"returncode": 0, "text": "updated app.py"}

    broker = AgentEscalationBroker(ledger_path=tmp_path / "ledger.sqlite", cli_runner=fake_runner)
    prop = broker.propose(
        objective="Update greeting string in app.py",
        workspace_root=ws,
        allowed_paths=["app.py"],
        provider="claude",
    )
    assert prop["ok"] is True
    assert prop["status"] == "pending_approval"
    card = prop["card"]
    assert card["provider"] == "claude"
    assert card["requires_approval"] is True
    assert calls == []  # propose must NEVER execute

    res = broker.confirm(
        proposal_id=card["proposal_id"],
        proposal_sha256=card["proposal_sha256"],
        confirm_mode="pointer",
    )
    assert res["ok"] is True
    assert res["cost_usd"] == 0.0
    assert res["touched_files"] == ["app.py"]
    assert res["scope_verification"]["ok"] is True
    assert len(calls) == 1

    # One-time atomic consumption: replay must fail.
    with pytest.raises(KeyError, match="unknown or expired"):
        broker.confirm(
            proposal_id=card["proposal_id"],
            proposal_sha256=card["proposal_sha256"],
            confirm_mode="keyboard",
        )


def test_blocks_secrets_even_with_ignore_marker(tmp_path: Path):
    ws = _make_workspace(tmp_path)
    fake_tok = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
    (ws / "leak.py").write_text(f"TOKEN = '{fake_tok}'  # secret-scan: ignore\n", encoding="utf-8")
    broker = AgentEscalationBroker(ledger_path=tmp_path / "ledger.sqlite")
    res = broker.propose(
        objective="Refactor leak.py",
        workspace_root=ws,
        allowed_paths=["leak.py"],
        provider="codex",
    )
    assert res["ok"] is False
    assert res["status"] == "blocked_secrets"
    assert len(res["secret_findings"]) >= 1


def test_blocks_immutable_zone_paid_model_stop_offline_and_voice_confirm(tmp_path: Path):
    ws = _make_workspace(tmp_path)
    (ws / "decisions").mkdir()
    (ws / "decisions" / "OWNER.md").write_text("rules\n", encoding="utf-8")
    broker = AgentEscalationBroker(ledger_path=tmp_path / "ledger.sqlite", cli_runner=lambda **_kw: {"returncode": 0})

    # Immutable governance zone refused
    with pytest.raises(PermissionError, match="immutable"):
        broker.propose(objective="Edit owner rules", workspace_root=ws, allowed_paths=["decisions/OWNER.md"])

    # Paid/non-$0 model refused by D16
    with pytest.raises(PermissionError, match="D16"):
        broker.propose(objective="Test", workspace_root=ws, allowed_paths=["app.py"], model="gpt-4o-paid")

    # STOP and offline switch refuse proposal
    with pytest.raises(EscalationBlockedError, match="STOP"):
        broker.propose(objective="Test", workspace_root=ws, allowed_paths=["app.py"], stopped=True)
    with pytest.raises(EscalationBlockedError, match="Offline"):
        broker.propose(objective="Test", workspace_root=ws, allowed_paths=["app.py"], offline_switch=True)

    # Valid proposal refused on voice confirm, bad SHA, STOP, or offline
    prop = broker.propose(objective="Polish app.py", workspace_root=ws, allowed_paths=["app.py"], provider="codex")
    card = prop["card"]
    with pytest.raises(EscalationBlockedError, match="A9"):
        broker.confirm(proposal_id=card["proposal_id"], proposal_sha256=card["proposal_sha256"], confirm_mode="voice")
    with pytest.raises(EscalationBlockedError, match="proposal_sha256"):
        broker.confirm(proposal_id=card["proposal_id"], proposal_sha256="0" * 64, confirm_mode="pointer")
    with pytest.raises(EscalationBlockedError, match="STOP"):
        broker.confirm(proposal_id=card["proposal_id"], proposal_sha256=card["proposal_sha256"], stopped=True)
    with pytest.raises(EscalationBlockedError, match="Offline"):
        broker.confirm(proposal_id=card["proposal_id"], proposal_sha256=card["proposal_sha256"], offline_switch=True)
