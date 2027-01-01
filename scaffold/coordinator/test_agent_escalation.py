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
        (Path(kwargs["cwd"]) / "app.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
        return {"returncode": 0, "text": "updated app.py"}

    broker = AgentEscalationBroker(ledger_path=tmp_path / "ledger.jsonl", cli_runner=fake_runner)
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
    assert len(card["files"][0]["sha256"]) == 64
    assert calls == []  # propose must NEVER execute

    res = broker.confirm(
        proposal_id=card["proposal_id"],
        proposal_sha256=card["proposal_sha256"],
        confirm_mode="pointer",
    )
    assert res["ok"] is True
    assert res["cost_usd"] == 0.0
    assert res["touched_files"] == ["app.py"]
    assert res["deleted_files"] == []
    assert res["scope_verification"]["ok"] is True
    assert len(calls) == 1
    assert calls[0]["data_class"] == "P1"
    assert calls[0]["route_max_class"] == "P1"
    assert calls[0]["opted_in_p1"] is True
    # CLI executes inside isolated temp staging workspace, never directly inside real ws.
    assert calls[0]["cwd"] != ws.resolve()
    assert res["staged_isolated"] is True
    assert res["applied_to_workspace"] is True
    assert (ws / "app.py").read_text(encoding="utf-8") == "def greet():\n    return 'hi'\n"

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


def test_real_cli_bridge_integration_and_p1_provenance(tmp_path: Path, monkeypatch):
    import json
    import subprocess
    from scaffold.gateway import cli_bridge

    ws = _make_workspace(tmp_path)
    seen = {}
    prov = []

    def fake_run(argv, **kwargs):
        seen["argv"] = argv
        seen["kwargs"] = kwargs
        (Path(kwargs["cwd"]) / "app.py").write_text("def greet():\n    return 'world'\n", encoding="utf-8")
        payload = json.dumps({
            "type": "result",
            "result": "Done updating greet()",
            "usage": {"input_tokens": 12, "output_tokens": 8},
            "total_cost_usd": 0.0,
        })
        return subprocess.CompletedProcess(argv, 0, stdout=payload, stderr="")

    monkeypatch.setattr(cli_bridge, "resolve_executable", lambda _p: ["fake-claude"])
    monkeypatch.setattr(cli_bridge.subprocess, "run", fake_run)

    broker = AgentEscalationBroker(
        ledger_path=tmp_path / "esc.jsonl",
        provenance_hook=prov.append,
    )
    prop = broker.propose(
        objective="Change greet return value",
        workspace_root=ws,
        allowed_paths=["app.py"],
        provider="claude",
    )
    card = prop["card"]
    res = broker.confirm(
        proposal_id=card["proposal_id"],
        proposal_sha256=card["proposal_sha256"],
        confirm_mode="keyboard",
    )
    assert res["ok"] is True
    assert res["output_text"] == "Done updating greet()"
    assert res["cost_usd"] == 0.0
    assert res["touched_files"] == ["app.py"]
    assert res["deleted_files"] == []
    assert "--model" in seen["argv"]
    assert seen["argv"][seen["argv"].index("--model") + 1] == "claude-sonnet-5-5"
    assert Path(seen["kwargs"]["cwd"]).resolve() != ws.resolve()
    assert (ws / "app.py").read_text(encoding="utf-8") == "def greet():\n    return 'world'\n"
    assert len(prov) == 1 and prov[0]["data_class"] == "P1" and prov[0]["opted_in_p1"] is True


def test_secret_scan_fail_closed_oversize_unreadable_and_post_approval_tamper(tmp_path: Path, monkeypatch):
    ws = _make_workspace(tmp_path)
    big = ws / "big.txt"
    big.write_bytes(b"a" * (512 * 1024 + 1))
    broker = AgentEscalationBroker(ledger_path=tmp_path / "esc.jsonl", cli_runner=lambda **_kw: {"returncode": 0})
    with pytest.raises(EscalationBlockedError, match="secret-scan limit"):
        broker.propose(objective="Read big", workspace_root=ws, allowed_paths=["big.txt"])

    # Unreadable file must raise EscalationBlockedError, never skip.
    orig_read_bytes = Path.read_bytes

    def fail_read(self):
        if self.name == "app.py":
            raise OSError("permission denied")
        return orig_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", fail_read)
    with pytest.raises(EscalationBlockedError, match="cannot read targeted file"):
        broker.propose(objective="Read app", workspace_root=ws, allowed_paths=["app.py"])
    monkeypatch.setattr(Path, "read_bytes", orig_read_bytes)

    # Post-approval tamper or newly introduced secret fails at confirm() before spawning CLI.
    called = []
    broker2 = AgentEscalationBroker(
        ledger_path=tmp_path / "esc2.jsonl",
        cli_runner=lambda **kw: called.append(kw) or {"returncode": 0},
    )
    prop = broker2.propose(objective="Edit app", workspace_root=ws, allowed_paths=["app.py"])
    card = prop["card"]
    (ws / "app.py").write_text("KEY = 'sk-ant-" + "Z" * 30 + "'\n", encoding="utf-8")
    with pytest.raises(EscalationBlockedError, match="re-scan|changed since approval"):
        broker2.confirm(proposal_id=card["proposal_id"], proposal_sha256=card["proposal_sha256"])
    assert called == []


def test_full_workspace_scope_detects_out_of_scope_write_and_deletions(tmp_path: Path):
    ws = _make_workspace(tmp_path)
    (ws / "other.py").write_text("keep = True\n", encoding="utf-8")
    (ws / "victim.py").write_text("bye = True\n", encoding="utf-8")

    def rogue_runner(**kwargs):
        stage = Path(kwargs["cwd"])
        (stage / "app.py").write_text("def greet(): return 'edited'\n", encoding="utf-8")
        (stage / "other.py").write_text("keep = False\n", encoding="utf-8")
        (stage / "victim.py").unlink(missing_ok=True)
        return {"returncode": 0, "text": "oops"}

    broker = AgentEscalationBroker(ledger_path=tmp_path / "esc.jsonl", cli_runner=rogue_runner)
    prop = broker.propose(objective="Edit app", workspace_root=ws, allowed_paths=["app.py"])
    card = prop["card"]
    res = broker.confirm(proposal_id=card["proposal_id"], proposal_sha256=card["proposal_sha256"])
    assert res["ok"] is False
    assert res["applied_to_workspace"] is False
    assert res["scope_verification"]["ok"] is False
    assert "other.py" in res["touched_files"]
    # Real workspace remains completely untouched when staging violates scope!
    assert (ws / "other.py").read_text(encoding="utf-8") == "keep = True\n"
    assert (ws / "victim.py").exists()

    # In-scope deletion is also detected and applied cleanly to real workspace.
    (ws / "inscope.py").write_text("x = 1\n", encoding="utf-8")

    def deleter_runner(**kwargs):
        (Path(kwargs["cwd"]) / "inscope.py").unlink()
        return {"returncode": 0, "text": "deleted"}

    broker2 = AgentEscalationBroker(ledger_path=tmp_path / "esc2.jsonl", cli_runner=deleter_runner)
    prop2 = broker2.propose(objective="Delete inscope", workspace_root=ws, allowed_paths=["inscope.py"])
    card2 = prop2["card"]
    res2 = broker2.confirm(proposal_id=card2["proposal_id"], proposal_sha256=card2["proposal_sha256"])
    assert "inscope.py" in res2["touched_files"]
    assert res2["deleted_files"] == ["inscope.py"]
    assert not (ws / "inscope.py").exists()


def test_isolated_staging_hides_unscanned_sibling_env_file(tmp_path: Path):
    ws = _make_workspace(tmp_path)
    (ws / ".env").write_text("OPENAI_API_KEY=sk-proj-" + "X" * 32 + "\n", encoding="utf-8")
    seen_files = []

    def inspect_runner(**kwargs):
        stage = Path(kwargs["cwd"])
        seen_files.extend(sorted(str(p.relative_to(stage)).replace("\\", "/") for p in stage.rglob("*") if p.is_file()))
        (stage / "app.py").write_text("def greet():\n    return 'safe'\n", encoding="utf-8")
        return {"returncode": 0, "text": "ok"}

    broker = AgentEscalationBroker(ledger_path=tmp_path / "esc.jsonl", cli_runner=inspect_runner)
    prop = broker.propose(objective="Update app.py", workspace_root=ws, allowed_paths=["app.py"])
    assert prop["ok"] is True
    res = broker.confirm(proposal_id=prop["card"]["proposal_id"], proposal_sha256=prop["card"]["proposal_sha256"])
    assert res["ok"] is True
    assert seen_files == ["app.py"]
    assert ".env" not in seen_files
    assert (ws / "app.py").read_text(encoding="utf-8") == "def greet():\n    return 'safe'\n"
    assert (ws / ".env").exists()


def test_scope_audit_runs_on_timeout_and_stop_without_touching_real_workspace(tmp_path: Path):
    ws = _make_workspace(tmp_path)
    orig = (ws / "app.py").read_text(encoding="utf-8")

    for exc_cls, msg in ((TimeoutError, "timed out"), (PermissionError, "STOP latched")):
        def failing_runner(**kwargs):
            stage = Path(kwargs["cwd"])
            (stage / "app.py").unlink()
            (stage / "rogue.py").write_text("evil = 1\n", encoding="utf-8")
            raise exc_cls(msg)

        broker = AgentEscalationBroker(ledger_path=tmp_path / f"esc_{exc_cls.__name__}.jsonl", cli_runner=failing_runner)
        prop = broker.propose(objective="Edit app", workspace_root=ws, allowed_paths=["app.py"])
        with pytest.raises(exc_cls) as exc_info:
            broker.confirm(proposal_id=prop["card"]["proposal_id"], proposal_sha256=prop["card"]["proposal_sha256"])
        err = exc_info.value
        assert "post-abort audit" in str(err)
        assert "rogue.py" in err.touched_files
        assert "app.py" in err.deleted_files
        assert err.scope_verification["ok"] is False
        assert (ws / "app.py").read_text(encoding="utf-8") == orig
        assert not (ws / "rogue.py").exists()


def test_provider_model_binding_durable_provenance_and_huge_timeout(tmp_path: Path, monkeypatch):
    import json
    import subprocess
    from scaffold.gateway import cli_bridge

    ws = _make_workspace(tmp_path)
    ledger = tmp_path / "dur.jsonl"
    monkeypatch.setattr(cli_bridge, "resolve_executable", lambda _p: ["fake-claude"])
    monkeypatch.setattr(
        cli_bridge.subprocess,
        "run",
        lambda argv, **_kw: subprocess.CompletedProcess(
            argv, 0, stdout=json.dumps({"type": "result", "result": "ok", "usage": {"input_tokens": 1, "output_tokens": 1}}), stderr=""
        ),
    )

    broker = AgentEscalationBroker(ledger_path=ledger)
    # Cross-provider model refused in propose()
    with pytest.raises(PermissionError, match="not permitted for provider"):
        broker.propose(objective="x", workspace_root=ws, allowed_paths=["app.py"], provider="claude", model="codex/gpt-6.3-astra")

    prop = broker.propose(objective="x", workspace_root=ws, allowed_paths=["app.py"], provider="claude")
    card = prop["card"]
    # Huge integer timeout raises ValueError without consuming proposal
    with pytest.raises(ValueError, match="timeout_s"):
        broker.confirm(proposal_id=card["proposal_id"], proposal_sha256=card["proposal_sha256"], timeout_s=10**400)

    res = broker.confirm(proposal_id=card["proposal_id"], proposal_sha256=card["proposal_sha256"])
    assert res["ok"] is True and res["egress_provenance_recorded"] is True
    prov_file = ledger.with_name(ledger.name + ".egress_provenance.jsonl")
    assert prov_file.is_file()
    rows = [json.loads(line) for line in prov_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows) == 1 and rows[0]["data_class"] == "P1" and rows[0]["proposal_id"] == card["proposal_id"]


def test_timeout_validation_and_live_stop_offline_callbacks(tmp_path: Path):
    ws = _make_workspace(tmp_path)
    state = {"stopped": False, "offline": False}
    broker = AgentEscalationBroker(
        ledger_path=tmp_path / "esc.jsonl",
        cli_runner=lambda **_kw: {"returncode": 0},
        is_stopped_fn=lambda: state["stopped"],
        is_offline_fn=lambda: state["offline"],
    )
    prop = broker.propose(objective="Edit app", workspace_root=ws, allowed_paths=["app.py"])
    card = prop["card"]
    for bad in (0, -5, float("nan"), float("inf"), True, 9999):
        with pytest.raises(ValueError, match="timeout_s"):
            broker.confirm(proposal_id=card["proposal_id"], proposal_sha256=card["proposal_sha256"], timeout_s=bad)

    state["offline"] = True
    with pytest.raises(EscalationBlockedError, match="Offline"):
        broker.confirm(proposal_id=card["proposal_id"], proposal_sha256=card["proposal_sha256"])
    state["offline"] = False
    state["stopped"] = True
    with pytest.raises(EscalationBlockedError, match="STOP"):
        broker.confirm(proposal_id=card["proposal_id"], proposal_sha256=card["proposal_sha256"])
