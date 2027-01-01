"""Tests for the $0 free / Class A subscription CLI bridge (D16, A6.3).

No real CLI is spawned and no real network call is made: ``subprocess.run`` and
``resolve_executable`` are patched. Every ledger lives under ``tmp_path`` so the
repo ledger is never touched.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

_GATEWAY = Path(__file__).resolve().parent
_SCAFFOLD = _GATEWAY.parent
for _p in (str(_SCAFFOLD), str(_GATEWAY)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import cli_bridge as cb  # noqa: E402

ZERO = {"fresh_input": 0.0, "cached_read": 0.0, "cache_write": 0.0, "output": 0.0}

REQUIRED_MODELS = (
    # free OpenCode CLIs
    "opencode/nemotron-3.5-super-vl-free",
    "opencode/nemotron-3.5-lightning-free",
    "opencode/deepseek-v4.1-flash-free",
    "opencode/mimo-v2.6-flash-free",
    "opencode/flint-v1.1-free",
    "opencode/hy4-flash-free",
    "opencode/iceman-free",
    "opencode/muse-ember-1.1-free",
    # Class A subscription CLIs
    "claudeAgent/claude-opus-5-5",
    "claudeAgent/claude-sonnet-5-5",
    "claudeAgent/claude-haiku-5-5",
    "claudeAgent/claude-fable-5-2",
    "codex/gpt-6.3-astra",
    "cursor/grok-4.7",
    "antigravity/gemini-pro-orchestrator-neon",
    "antigravity/gemini-4-neon",
    # short CLI ids
    "claude-opus-5-5",
    "claude-sonnet-5-5",
    "claude-haiku-5-5",
    "grok-4.7",
    "gpt-6.3-astra",
    # local models
    "incumbent",
    "local-second",
    "hive-default",
    "local-vlm",
    "openai/gpt-oss-20b",
    "nanbeige4.3-3b",
    "qwen3.8-27b-vl",
)

OPENCODE_JSON = "\n".join(
    [
        json.dumps({"type": "step_start", "part": {"type": "step-start"}}),
        json.dumps({"type": "text", "part": {"type": "text", "text": "OK"}}),
        json.dumps(
            {
                "type": "step_finish",
                "part": {
                    "type": "step-finish",
                    "tokens": {
                        "total": 76234,
                        "input": 76205,
                        "output": 12,
                        "reasoning": 17,
                        "cache": {"write": 0, "read": 0},
                    },
                    "cost": 0,
                },
            }
        ),
    ]
)

CLAUDE_JSON = json.dumps(
    {
        "type": "result",
        "subtype": "success",
        "result": "OK",
        "usage": {
            "input_tokens": 100,
            "cache_creation_input_tokens": 5,
            "cache_read_input_tokens": 7,
            "output_tokens": 9,
        },
        "total_cost_usd": 0.0123,
    }
)

OPENAI_JSON = json.dumps(
    {
        "type": "turn.completed",
        "usage": {
            "input_tokens": 50,
            "output_tokens": 20,
            "prompt_tokens_details": {"cached_tokens": 10},
            "completion_tokens_details": {"reasoning_tokens": 5},
        },
    }
)


def _completed(stdout: str = "", stderr: str = "", code: int = 0) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(["fake-cli"], code, stdout, stderr)


def _patch_spawn(monkeypatch, result) -> dict:
    calls: dict = {}

    def fake_run(argv, **kwargs):
        calls["argv"] = argv
        calls["kwargs"] = kwargs
        return result

    monkeypatch.setattr(cb.subprocess, "run", fake_run)
    monkeypatch.setattr(cb, "resolve_executable", lambda provider: ["fake-cli"])
    return calls


# --------------------------------------------------------------------------- D16 pricing


def test_zero_cost_pricing_covers_every_required_model():
    missing = [m for m in REQUIRED_MODELS if m not in cb.ZERO_COST_PRICING]
    assert missing == []
    for model in REQUIRED_MODELS:
        assert cb.ZERO_COST_PRICING[model] == ZERO, model


def test_zero_cost_pricing_every_entry_is_zero():
    for model, price in cb.ZERO_COST_PRICING.items():
        assert set(price) == set(ZERO), model
        assert all(price[k] == 0.0 for k in ZERO), model


def test_zero_cost_guard_accepts_allowlisted():
    for model in REQUIRED_MODELS:
        cb.zero_cost_guard(model)


def test_zero_cost_guard_rejects_unknown_model():
    with pytest.raises(PermissionError, match="D16"):
        cb.zero_cost_guard("gpt-5-paid")


def test_zero_cost_guard_rejects_nonzero_price(monkeypatch):
    monkeypatch.setitem(cb.ZERO_COST_PRICING, "incumbent", {**ZERO, "output": 0.01})
    with pytest.raises(PermissionError, match="not priced at"):
        cb.zero_cost_guard("incumbent")


def test_zero_cost_guard_rejects_non_numeric_price(monkeypatch):
    monkeypatch.setitem(cb.ZERO_COST_PRICING, "incumbent", {**ZERO, "fresh_input": False})
    with pytest.raises(PermissionError):
        cb.zero_cost_guard("incumbent")


def test_guard_runs_before_spawn_and_ledger_creation(tmp_path, monkeypatch):
    ledger = tmp_path / "never.jsonl"

    def boom(*args, **kwargs):
        raise AssertionError("must not spawn or resolve before the $0 guard")

    monkeypatch.setattr(cb.subprocess, "run", boom)
    monkeypatch.setattr(cb, "resolve_executable", boom)
    with pytest.raises(PermissionError):
        cb.run_cli(ledger, "opencode", "gpt-5-paid", "hi")
    assert not ledger.exists()
    assert not ledger.with_name(ledger.name + ".lock").exists()


def test_unknown_provider_rejected():
    with pytest.raises(ValueError):
        cb.run_cli("x.jsonl", "nope", "incumbent", "hi")


# --------------------------------------------------------------------------- A6.3 credentials


def test_sanitized_env_strips_class_b_keys_case_insensitively(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    monkeypatch.setenv("Anthropic_Api_Key", "sk-ant")
    monkeypatch.setenv("OPENCODE_SERVER_PASSWORD", "keep-me")
    env = cb.sanitized_cli_env()
    assert all(k.upper() not in cb.CLASS_B_KEYS for k in env)
    assert "sk-secret" not in env.values()
    assert env.get("OPENCODE_SERVER_PASSWORD") == "keep-me"
    # os.environ is never mutated
    assert cb.os.environ["OPENAI_API_KEY"] == "sk-secret"


def test_sanitized_env_does_not_mutate_base_mapping():
    base = {k: "v-" + k for k in cb.CLASS_B_KEYS}
    base.update({"openai_api_key": "lower", "PATH": "c:/bin", "HOME": "h"})
    snapshot = dict(base)
    clean = cb.sanitized_cli_env(base)
    assert base == snapshot
    assert all(k.upper() not in cb.CLASS_B_KEYS for k in clean)
    assert clean["PATH"] == "c:/bin" and clean["HOME"] == "h"


def test_child_env_never_contains_class_b_keys(tmp_path, monkeypatch):
    ledger = tmp_path / "u.jsonl"
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    calls = _patch_spawn(monkeypatch, _completed(OPENCODE_JSON))
    cb.run_cli(ledger, "opencode", "opencode/iceman-free", "hi", data_class="P2")
    child_env = calls["kwargs"]["env"]
    assert "OPENAI_API_KEY" not in child_env
    assert "sk-secret" not in child_env.values()


# --------------------------------------------------------------------------- executable + argv


def test_resolve_unwraps_npm_cmd_and_ps1_shims_and_refuses_opaque_cmd(tmp_path, monkeypatch):
    # 1. npm-style codex.cmd -> [node.exe, .../codex.js]
    fake_node = tmp_path / "node.exe"
    fake_node.write_bytes(b"")
    js_dir = tmp_path / "node_modules" / "@openai" / "codex" / "bin"
    js_dir.mkdir(parents=True)
    codex_js = js_dir / "codex.js"
    codex_js.write_text("", encoding="utf-8")
    codex_cmd = tmp_path / "codex.cmd"
    codex_cmd.write_text(
        '@ECHO off\r\n"%dp0%\\node.exe" "%dp0%\\node_modules\\@openai\\codex\\bin\\codex.js" %*\r\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(cb.shutil, "which", lambda name: str(codex_cmd) if name == "codex" else None)
    assert cb.resolve_executable("codex") == [str(fake_node.resolve()), str(codex_js.resolve())]

    # 2. npm-style opencode.cmd -> [.../opencode.exe]
    oc_dir = tmp_path / "node_modules" / "opencode-ai" / "bin"
    oc_dir.mkdir(parents=True)
    oc_exe = oc_dir / "opencode.exe"
    oc_exe.write_bytes(b"")
    oc_cmd = tmp_path / "opencode.cmd"
    oc_cmd.write_text('"%dp0%\\node_modules\\opencode-ai\\bin\\opencode.exe" %*\r\n', encoding="utf-8")
    monkeypatch.setattr(cb.shutil, "which", lambda name: str(oc_cmd) if name == "opencode" else None)
    assert cb.resolve_executable("opencode") == [str(oc_exe.resolve())]

    # 3. .ps1 prefers sibling .exe directly.
    ps1 = tmp_path / "claude.ps1"
    ps1.write_text("", encoding="utf-8")
    exe = tmp_path / "claude.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(cb.shutil, "which", lambda name: str(ps1) if name == "claude" else None)
    assert cb.resolve_executable("claude") == [str(exe.resolve())]

    # 4. Opaque .cmd / .bat / .ps1 without resolvable .exe or node script MUST be refused.
    opaque_cmd = tmp_path / "opaque.cmd"
    opaque_cmd.write_text("@ECHO off\r\necho nope\r\n", encoding="utf-8")
    monkeypatch.setattr(cb.shutil, "which", lambda name: str(opaque_cmd) if name == "codex" else None)
    with pytest.raises(PermissionError, match="un-unwrappable"):
        cb.resolve_executable("codex")

    opaque_ps1 = tmp_path / "opaque.ps1"
    opaque_ps1.write_text("Write-Host hi\n", encoding="utf-8")
    monkeypatch.setattr(cb.shutil, "which", lambda name: str(opaque_ps1) if name == "claude" else None)
    with pytest.raises(PermissionError, match="un-unwrappable"):
        cb.resolve_executable("claude")


def test_resolve_exe_direct(tmp_path, monkeypatch):
    exe = tmp_path / "codex.exe"
    exe.write_text("", encoding="utf-8")
    monkeypatch.setattr(cb.shutil, "which", lambda name: str(exe) if name == "codex" else None)
    assert cb.resolve_executable("codex") == [str(exe)]


def test_resolve_missing_cli_raises(monkeypatch):
    monkeypatch.setattr(cb.shutil, "which", lambda name: None)
    with pytest.raises(FileNotFoundError):
        cb.resolve_executable("cursor")


@pytest.mark.parametrize(
    "provider,expected",
    [
        ("opencode", ["cli", "run", "-m", "m", "--format", "json", "--", "p"]),
        ("claude", ["cli", "--model", "m", "--output-format", "json", "-p", "--", "p"]),
        ("codex", ["cli", "exec", "--model", "m", "--json", "--skip-git-repo-check", "--", "p"]),
        ("cursor", ["cli", "--model", "m", "--print", "--output-format", "json", "--", "p"]),
    ],
)
def test_build_argv_non_interactive(provider, expected):
    assert cb.build_argv(["cli"], provider, "m", "p") == expected


def test_build_argv_end_terminates_dash_prefixed_prompt():
    for provider in ("opencode", "claude", "codex", "cursor"):
        argv = cb.build_argv(["cli"], provider, "m", "--model=gpt-5-paid")
        sep_idx = argv.index("--")
        assert argv[sep_idx + 1 :] == ["--model=gpt-5-paid"]


# --------------------------------------------------------------------------- token extraction


def test_extract_opencode_tokens_and_scalar_cost():
    raw, found, costs = cb.extract_usage("opencode", OPENCODE_JSON)
    assert found is True
    assert raw == {"input": 76205, "output": 12, "reasoning": 17, "cache": {"read": 0, "write": 0}}
    assert costs == {"cost": 0.0}
    assert cb.flat_counts("opencode", raw) == (76205, 0, 0, 29, True)


def test_extract_claude_tokens_and_notional_cost():
    raw, found, costs = cb.extract_usage("claude", CLAUDE_JSON)
    assert found is True
    assert raw == {
        "input_tokens": 100,
        "cache_read_input_tokens": 7,
        "cache_creation_input_tokens": 5,
        "output_tokens": 9,
    }
    assert costs["total_cost_usd"] == pytest.approx(0.0123)
    assert cb.flat_counts("claude", raw) == (100, 7, 5, 9, True)


def test_extract_openai_style_tokens():
    raw, found, costs = cb.extract_usage("codex", OPENAI_JSON)
    assert found is True
    assert raw["prompt_tokens"] == 50 and raw["completion_tokens"] == 20
    assert raw["prompt_tokens_details"] == {"cached_tokens": 10}
    assert raw["completion_tokens_details"] == {"reasoning_tokens": 5}
    assert costs == {}
    # cached is a subset of prompt: fresh = 50 - 10
    assert cb.flat_counts("codex", raw) == (40, 10, 0, 20, True)


def test_extract_absent_usage_is_nullable_not_zero():
    raw, found, costs = cb.extract_usage("opencode", "no json here")
    assert raw is None and found is False and costs == {}
    assert cb.flat_counts("opencode", None) == (0, 0, 0, 0, False)


def test_observation_preserves_nullable_input_total():
    raw = {"input_tokens": 100, "cache_read_input_tokens": 7, "output_tokens": 9}
    obs = cb.usage_ledger.normalize_usage(
        raw,
        endpoint_profile="anthropic_messages",
        invocation_id="inv",
        request_id="req",
        observation_id="obs",
    )
    assert obs["fields"]["input_total"] is None
    assert obs["presence"]["input_total"] == "not_exposed"
    assert obs["fields"]["output_total"] == 9


def test_observation_absent_raw_is_not_zero():
    obs = cb.usage_ledger.normalize_usage(
        None,
        endpoint_profile="opencode_native",
        invocation_id="inv",
        request_id="req",
        observation_id="obs",
    )
    assert all(obs["fields"][f] is None for f in ("input_total", "fresh_input", "output", "output_total"))
    assert "usage_missing" in obs["issues"]


# --------------------------------------------------------------------------- run_cli + finally


def test_run_records_success_at_zero(tmp_path, monkeypatch):
    ledger = tmp_path / "u.jsonl"
    calls = _patch_spawn(monkeypatch, _completed(OPENCODE_JSON))
    out = cb.run_cli(ledger, "opencode", "opencode/iceman-free", "hi", task_id="t1", data_class="P2")

    assert out["cost_usd"] == 0.0 and out["measured"] is True
    assert out["fresh_input_tokens"] == 76205 and out["output_tokens"] == 29
    assert out["reported_costs"] == {"cost": 0.0} and out["reported_cost_nonzero"] is False
    assert calls["argv"] == ["fake-cli", "run", "-m", "opencode/iceman-free", "--format", "json", "--", "hi"]

    led = cb.usage_ledger.UsageLedger(ledger, cb.ZERO_COST_PRICING)
    assert led.verify_chain() is True
    totals = led.totals()
    assert totals["usd_measured"] == 0.0 and totals["usd_estimated"] == 0.0
    obs = led.observations()
    assert len(obs) == 1 and obs[0]["fields"]["input_total"] == 76205


def test_run_nonzero_exit_still_logs_in_finally(tmp_path, monkeypatch):
    ledger = tmp_path / "u.jsonl"
    _patch_spawn(monkeypatch, _completed("", "boom", 2))
    out = cb.run_cli(ledger, "opencode", "opencode/iceman-free", "hi", data_class="P2")
    assert out["returncode"] == 2 and out["measured"] is False

    led = cb.usage_ledger.UsageLedger(ledger, cb.ZERO_COST_PRICING)
    assert led.verify_chain() is True
    rows = led._iter_records()
    assert len(rows) == 1 and rows[0]["cost_usd"] == 0.0 and rows[0]["measured"] is False
    obs = led.observations()
    assert len(obs) == 1 and "usage_missing" in obs[0]["issues"]


def test_run_timeout_logs_in_finally_then_raises(tmp_path, monkeypatch):
    ledger = tmp_path / "u.jsonl"

    def fake_run(argv, **kwargs):
        raise subprocess.TimeoutExpired(
            argv, 1, output=b'{"usage":{"input":3,"output":2}}', stderr=b"slow"
        )

    monkeypatch.setattr(cb.subprocess, "run", fake_run)
    monkeypatch.setattr(cb, "resolve_executable", lambda provider: ["fake-cli"])
    with pytest.raises(TimeoutError):
        cb.run_cli(ledger, "opencode", "opencode/iceman-free", "hi", timeout=1, data_class="P2")

    led = cb.usage_ledger.UsageLedger(ledger, cb.ZERO_COST_PRICING)
    assert led.verify_chain() is True
    rows = led._iter_records()
    assert len(rows) == 1 and rows[0]["cost_usd"] == 0.0
    assert rows[0]["fresh_input_tokens"] == 3 and rows[0]["output_tokens"] == 2


def test_run_oserror_logs_in_finally_then_raises(tmp_path, monkeypatch):
    ledger = tmp_path / "u.jsonl"

    def fake_run(argv, **kwargs):
        raise OSError("spawn failed")

    monkeypatch.setattr(cb.subprocess, "run", fake_run)
    monkeypatch.setattr(cb, "resolve_executable", lambda provider: ["fake-cli"])
    with pytest.raises(OSError):
        cb.run_cli(ledger, "opencode", "opencode/iceman-free", "hi", data_class="P2")
    led = cb.usage_ledger.UsageLedger(ledger, cb.ZERO_COST_PRICING)
    assert led.verify_chain() is True and len(led._iter_records()) == 1


def test_free_provider_reported_nonzero_cost_refused(tmp_path, monkeypatch):
    ledger = tmp_path / "u.jsonl"
    text = json.dumps(
        {"type": "step_finish", "part": {"tokens": {"input": 1, "output": 1}, "cost": 0.5}}
    )
    _patch_spawn(monkeypatch, _completed(text))
    with pytest.raises(PermissionError, match="free provider"):
        cb.run_cli(ledger, "opencode", "opencode/iceman-free", "hi", data_class="P2")
    led = cb.usage_ledger.UsageLedger(ledger, cb.ZERO_COST_PRICING)
    assert led.verify_chain() is True and led.totals()["usd_measured"] == 0.0


def test_subscription_notional_cost_is_surfaced_not_billed(tmp_path, monkeypatch):
    ledger = tmp_path / "u.jsonl"
    _patch_spawn(monkeypatch, _completed(CLAUDE_JSON))
    out = cb.run_cli(ledger, "claude", "claudeAgent/claude-opus-5-5", "hi", data_class="P2")
    assert out["reported_cost_nonzero"] is True
    assert out["reported_costs"]["total_cost_usd"] == pytest.approx(0.0123)
    assert out["cost_usd"] == 0.0
    led = cb.usage_ledger.UsageLedger(ledger, cb.ZERO_COST_PRICING)
    assert led.verify_chain() is True and led.totals()["usd_measured"] == 0.0


# --------------------------------------------------------------------------- CLI subcommands


def test_cli_run_success(tmp_path, monkeypatch, capsys):
    ledger = tmp_path / "u.jsonl"
    _patch_spawn(monkeypatch, _completed(OPENCODE_JSON))
    rc = cb.main(
        [
            "run",
            "--ledger",
            str(ledger),
            "--provider",
            "opencode",
            "--model",
            "opencode/iceman-free",
            "--task-id",
            "t1",
            "--prompt",
            "hi",
            "--data-class",
            "P2",
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["cost_usd"] == 0.0 and payload["task_id"] == "t1" and payload["data_class"] == "P2"


def test_cli_run_nonzero_exit_returns_1(tmp_path, monkeypatch, capsys):
    ledger = tmp_path / "u.jsonl"
    _patch_spawn(monkeypatch, _completed("", "boom", 3))
    rc = cb.main(
        ["run", "--ledger", str(ledger), "--provider", "opencode",
         "--model", "opencode/iceman-free", "--prompt", "hi", "--data-class", "P2"]
    )
    assert rc == 1
    assert json.loads(capsys.readouterr().out)["returncode"] == 3


def test_cli_run_unknown_model_returns_2_without_ledger(tmp_path, capsys):
    ledger = tmp_path / "u.jsonl"
    rc = cb.main(
        ["run", "--ledger", str(ledger), "--provider", "opencode",
         "--model", "gpt-5-paid", "--prompt", "hi"]
    )
    assert rc == 2
    assert "refused" in capsys.readouterr().err
    assert not ledger.exists()


def test_cli_run_missing_cli_returns_3(tmp_path, monkeypatch, capsys):
    ledger = tmp_path / "u.jsonl"

    def missing(provider):
        raise FileNotFoundError("no such CLI")

    monkeypatch.setattr(cb, "resolve_executable", missing)
    rc = cb.main(
        ["run", "--ledger", str(ledger), "--provider", "cursor",
         "--model", "cursor/grok-4.7", "--prompt", "hi", "--data-class", "P2"]
    )
    assert rc == 3
    assert "not found" in capsys.readouterr().err


def test_cli_log_then_verify(tmp_path, capsys):
    ledger = tmp_path / "u.jsonl"
    rc = cb.main(
        ["log", "--ledger", str(ledger), "--run-id", "r1", "--task-id", "t1",
         "--model", "incumbent", "--source", "test", "--fresh-input-tokens", "11",
         "--output-tokens", "4", "--measured"]
    )
    assert rc == 0
    capsys.readouterr()

    rc = cb.main(["verify", "--ledger", str(ledger)])
    assert rc == 0
    report = json.loads(capsys.readouterr().out)
    assert report["valid"] is True
    assert report["rows"] == 1
    assert report["models"] == ["incumbent"]
    assert report["total_usd"] == 0.0
    assert {"valid", "rows", "models", "usd_measured", "usd_estimated", "total_usd"} <= set(report)


def test_log_run_refuses_unknown_model_without_creating_ledger(tmp_path):
    ledger = tmp_path / "u.jsonl"
    with pytest.raises(PermissionError):
        cb.log_run(ledger, run_id="r1", task_id="t1", model="gpt-5-paid", source="test")
    assert not ledger.exists()


def test_verify_missing_ledger_returns_1(tmp_path, capsys):
    rc = cb.main(["verify", "--ledger", str(tmp_path / "none.jsonl")])
    assert rc == 1
    report = json.loads(capsys.readouterr().out)
    assert report["valid"] is False and report["error"] == "no such ledger"


def test_verify_detects_tampered_chain(tmp_path, capsys):
    ledger = tmp_path / "u.jsonl"
    cb.log_run(ledger, run_id="r1", task_id="t1", model="incumbent", source="test")
    cb.log_run(ledger, run_id="r2", task_id="t1", model="incumbent", source="test")
    text = ledger.read_text(encoding="utf-8")
    ledger.write_text(text.replace('"run_id":"r1"', '"run_id":"rX"', 1), encoding="utf-8")

    rc = cb.main(["verify", "--ledger", str(ledger)])
    assert rc == 1
    assert json.loads(capsys.readouterr().out)["valid"] is False


def test_verify_positive_total_with_intact_chain_returns_1(tmp_path, capsys):
    ledger = tmp_path / "forged.jsonl"
    row = {
        "run_id": "r1",
        "parent_run_id": None,
        "task_id": "t1",
        "model": "incumbent",
        "fresh_input_tokens": 10,
        "cached_read_tokens": 0,
        "cache_write_tokens": 0,
        "output_tokens": 5,
        "wall_seconds": 0.0,
        "measured": True,
        "source": "test",
        "cost_usd": 5.0,
        "prev_sha256": "",
        "seq": 0,
    }
    ledger.write_text(json.dumps(row, sort_keys=True) + "\n", encoding="utf-8")

    rc = cb.main(["verify", "--ledger", str(ledger)])
    assert rc == 1
    report = json.loads(capsys.readouterr().out)
    assert report["valid"] is True and report["total_usd"] == 5.0


@pytest.mark.parametrize(
    "provider,model,payload,expected_argv,expected_counts",
    [
        (
            "claude",
            "claudeAgent/claude-sonnet-5-5",
            CLAUDE_JSON,
            ["fake-cli", "--model", "claude-sonnet-5-5", "--output-format", "json", "-p", "--", "hi"],
            (100, 7, 5, 9),
        ),
        (
            "codex",
            "codex/gpt-6.3-astra",
            OPENAI_JSON,
            ["fake-cli", "exec", "--model", "gpt-6.3-astra", "--json", "--skip-git-repo-check", "--", "hi"],
            (40, 10, 0, 20),
        ),
        (
            "cursor",
            "cursor/grok-4.7",
            OPENAI_JSON,
            ["fake-cli", "--model", "grok-4.7", "--print", "--output-format", "json", "--", "hi"],
            (40, 10, 0, 20),
        ),
    ],
)
def test_run_routes_each_cli_provider_through_ledger(
    tmp_path, monkeypatch, provider, model, payload, expected_argv, expected_counts
):
    ledger = tmp_path / (provider + ".jsonl")
    calls = _patch_spawn(monkeypatch, _completed(payload))
    out = cb.run_cli(ledger, provider, model, "hi", data_class="P2")

    assert calls["argv"] == expected_argv
    assert (
        out["fresh_input_tokens"],
        out["cached_read_tokens"],
        out["cache_write_tokens"],
        out["output_tokens"],
    ) == expected_counts
    led = cb.usage_ledger.UsageLedger(ledger, cb.ZERO_COST_PRICING)
    assert led.verify_chain() is True and led.totals()["usd_measured"] == 0.0
    expected_profile = "anthropic_messages" if provider == "claude" else "openai_chat"
    assert led.observations()[0]["profile"]["name"] == expected_profile


def test_log_run_records_class_a_short_and_local_models_at_zero(tmp_path):
    ledger = tmp_path / "telemetry.jsonl"
    models = [m for m in REQUIRED_MODELS if not m.startswith("opencode/")]
    for i, model in enumerate(models):
        out = cb.log_run(
            ledger,
            run_id="r%d" % i,
            task_id="t1",
            model=model,
            source="orchestrator/local",
            fresh_input_tokens=1,
            output_tokens=1,
            measured=True,
        )
        assert out["cost_usd"] == 0.0
    led = cb.usage_ledger.UsageLedger(ledger, cb.ZERO_COST_PRICING)
    assert led.verify_chain() is True
    assert len(led._iter_records()) == len(models)
    totals = led.totals()
    assert totals["fresh_input_tokens"] == len(models) and totals["usd_measured"] == 0.0


# --------------------------------------------------------------------------- import bootstrap


def test_bootstrap_resolves_canonical_modules():
    assert cb.hive_root.HIVE_SRC.is_dir()
    assert cb.usage_ledger.__file__.replace("\\", "/").endswith("hive/usage_ledger.py")
    import scaffold.hive_root as scaffold_root

    assert scaffold_root.HIVE_SRC == cb.hive_root.HIVE_SRC


def test_module_entrypoint_runs():
    proc = subprocess.run(
        [sys.executable, "-m", "scaffold.gateway.cli_bridge", "--help"],
        cwd=str(_SCAFFOLD.parent),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0
    assert "run" in proc.stdout and "verify" in proc.stdout


def test_run_closes_child_stdin(tmp_path, monkeypatch):
    ledger = tmp_path / "u.jsonl"
    calls = _patch_spawn(monkeypatch, _completed(OPENCODE_JSON))
    cb.run_cli(ledger, "opencode", "opencode/iceman-free", "hi", data_class="P2")
    assert calls["kwargs"].get("stdin") == subprocess.DEVNULL


@pytest.mark.parametrize("bad_class", [None, "", "P0", "P1"])
def test_egress_gate_blocks_untagged_p0_and_p1_before_spawn(tmp_path, monkeypatch, bad_class):
    ledger = tmp_path / "blocked.jsonl"

    def boom(*args, **kwargs):
        raise AssertionError("must not resolve or spawn on blocked data class")

    monkeypatch.setattr(cb.subprocess, "run", boom)
    monkeypatch.setattr(cb, "resolve_executable", boom)
    with pytest.raises(PermissionError):
        cb.run_cli(ledger, "opencode", "opencode/iceman-free", "hi", data_class=bad_class)
    assert not ledger.exists()


def test_offline_switch_blocks_remote_cli_before_spawn(tmp_path, monkeypatch):
    from scaffold.harmonia.membrane import Membrane

    ledger = tmp_path / "offline-blocked.jsonl"

    def boom(*args, **kwargs):
        raise AssertionError("must not resolve or spawn when Offline Switch is active")

    monkeypatch.setattr(cb.subprocess, "run", boom)
    monkeypatch.setattr(cb, "resolve_executable", boom)

    with pytest.raises(PermissionError, match="Offline Switch"):
        cb.run_cli(ledger, "opencode", "opencode/iceman-free", "hi", data_class="P2", offline_switch=True)

    mem = Membrane(tmp_path / "h.sqlite", tmp_path / "notes")
    try:
        mem.set_offline_switch(True)
        with pytest.raises(PermissionError, match="Offline Switch"):
            cb.run_cli(ledger, "claude", "claudeAgent/claude-sonnet-5-5", "hi", data_class="P2", membrane=mem)
    finally:
        mem.close()

    monkeypatch.setenv("HIVE_OFFLINE_SWITCH", "1")
    with pytest.raises(PermissionError, match="Offline Switch"):
        cb.run_cli(ledger, "codex", "codex/gpt-6.3-astra", "hi", data_class="P2")
    assert not ledger.exists()


def test_build_argv_rejects_flag_injection_in_model():
    for bad in ("--dangerously-skip-permissions", "-m", "", "bad model;rm"):
        with pytest.raises(ValueError, match="invalid model"):
            cb.build_argv(["cli"], "claude", bad, "hi")


def test_run_cli_cwd_text_p1_provenance_and_stop_check(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    ws.mkdir()
    ledger = tmp_path / "p1.jsonl"
    prov = []
    calls = _patch_spawn(monkeypatch, _completed(CLAUDE_JSON))

    out = cb.run_cli(
        ledger,
        "claude",
        "claudeAgent/claude-sonnet-5-5",
        "hi",
        cwd=ws,
        data_class="P1",
        route_max_class="P1",
        opted_in_p1=True,
        provenance_hook=prov.append,
    )
    assert calls["kwargs"]["cwd"] == str(ws.resolve())
    assert out["text"] == "OK" and out["stdout"] == CLAUDE_JSON
    assert len(prov) == 1 and prov[0]["data_class"] == "P1"

    # Pre-launch STOP blocks before resolve/spawn.
    def boom(*_a, **_kw):
        raise AssertionError("must not spawn when STOP is latched")

    monkeypatch.setattr(cb, "resolve_executable", boom)
    with pytest.raises(PermissionError, match="STOP"):
        cb.run_cli(
            tmp_path / "stop.jsonl",
            "claude",
            "claudeAgent/claude-sonnet-5-5",
            "hi",
            data_class="P2",
            stop_check=lambda: True,
        )


def test_run_cli_popen_kills_child_when_stop_latches(tmp_path, monkeypatch):
    import threading

    ledger = tmp_path / "kill.jsonl"
    stop_flag = {"latched": False}

    monkeypatch.setattr(
        cb,
        "resolve_executable",
        lambda _p: [sys.executable, "-c", "import time; print('started', flush=True); time.sleep(30)"],
    )
    # Restore real subprocess.run check (it is already unpatched here).
    timer = threading.Timer(0.25, lambda: stop_flag.__setitem__("latched", True))
    timer.start()
    try:
        with pytest.raises(PermissionError, match="STOP latched during CLI execution"):
            cb.run_cli(
                ledger,
                "claude",
                "claudeAgent/claude-sonnet-5-5",
                "wait",
                timeout=10.0,
                data_class="P2",
                stop_check=lambda: stop_flag["latched"],
            )
    finally:
        timer.cancel()
    assert ledger.exists()


def test_npm_cmd_shim_preserves_multiline_prompt_and_blocks_cmd_injection(tmp_path, monkeypatch):
    import shutil as _shutil

    node_bin = _shutil.which("node.exe") or _shutil.which("node")
    if not node_bin:
        pytest.skip("node executable not installed")
    pkg = tmp_path / "node_modules" / "fake-codex" / "bin"
    pkg.mkdir(parents=True)
    bin_js = pkg / "codex.js"
    bin_js.write_text(
        "const args = process.argv.slice(2);\n"
        "const prompt = args[args.length - 1];\n"
        "console.log(JSON.stringify({type: 'result', result: prompt, usage: {input_tokens: 1, output_tokens: 1}}));\n",
        encoding="utf-8",
    )
    shim = tmp_path / "codex.cmd"
    shim.write_text(
        '@ECHO off\r\n"%dp0%\\node_modules\\fake-codex\\bin\\codex.js" %*\r\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(cb.shutil, "which", lambda name: str(shim) if name == "codex" else node_bin if name in ("node.exe", "node") else None)

    ws = tmp_path / "ws"
    ws.mkdir()
    tricky = 'Workspace root: C:\\tmp\nAllowed paths ONLY: app.py\nx" & echo PWNED> injected.txt & rem \nLine4'
    out = cb.run_cli(
        tmp_path / "npm.jsonl",
        "codex",
        "codex/gpt-6.3-astra",
        tricky,
        cwd=ws,
        data_class="P2",
        timeout=15.0,
    )
    assert out["returncode"] == 0
    assert out["text"] == tricky
    assert not (ws / "injected.txt").exists()


def test_run_popen_kills_cmd_grandchild_tree_on_stop_and_timeout(tmp_path):
    import os as _os
    import threading
    import time as _time

    if _os.name != "nt":
        pytest.skip("Windows cmd.exe + Job Object grandchild test")
    hb = tmp_path / "heartbeat.txt"
    grand = tmp_path / "grand.py"
    grand.write_text(
        "import sys, time\n"
        "p = sys.argv[1]\n"
        "i = 0\n"
        "while True:\n"
        "    i += 1\n"
        "    with open(p, 'w', encoding='utf-8') as f:\n"
        "        f.write(str(i))\n"
        "    time.sleep(0.04)\n",
        encoding="utf-8",
    )
    wrapper = tmp_path / "wrap.cmd"
    wrapper.write_text(f'@ECHO off\r\n"{sys.executable}" -B "{grand}" "{hb}"\r\n', encoding="utf-8")

    # 1. STOP latch kills cmd.exe AND its Python grandchild completely.
    stop_flag = {"on": False}
    timer = threading.Timer(0.35, lambda: stop_flag.__setitem__("on", True))
    t0 = _time.monotonic()
    timer.start()
    try:
        _out, _err, _code, failure = cb._run_popen_with_stop(
            ["cmd.exe", "/c", str(wrapper)],
            cwd=str(tmp_path),
            env=cb.sanitized_cli_env(),
            timeout=10.0,
            stop_check=lambda: stop_flag["on"],
        )
    finally:
        timer.cancel()
    elapsed = _time.monotonic() - t0
    assert isinstance(failure, PermissionError) and "STOP" in str(failure)
    assert elapsed < 4.0
    assert hb.exists()
    count_after_stop = int(hb.read_text(encoding="utf-8"))
    _time.sleep(0.5)
    assert int(hb.read_text(encoding="utf-8")) == count_after_stop

    # 2. Timeout also kills cmd.exe AND its Python grandchild completely.
    hb.unlink()
    _out2, _err2, _code2, failure2 = cb._run_popen_with_stop(
        ["cmd.exe", "/c", str(wrapper)],
        cwd=str(tmp_path),
        env=cb.sanitized_cli_env(),
        timeout=0.45,
        stop_check=lambda: False,
    )
    assert isinstance(failure2, TimeoutError)
    assert hb.exists()
    count_after_to = int(hb.read_text(encoding="utf-8"))
    _time.sleep(0.5)
    assert int(hb.read_text(encoding="utf-8")) == count_after_to


def test_provider_model_binding_and_huge_timeout(tmp_path, monkeypatch):
    def boom(*_a, **_kw):
        raise AssertionError("must refuse before resolving or spawning")

    monkeypatch.setattr(cb, "resolve_executable", boom)
    monkeypatch.setattr(cb.subprocess, "run", boom)

    with pytest.raises(PermissionError, match="not permitted for provider"):
        cb.run_cli(tmp_path / "l.jsonl", "claude", "codex/gpt-6.3-astra", "hi", data_class="P2")
    with pytest.raises(PermissionError, match="not permitted for provider"):
        cb.run_cli(tmp_path / "l.jsonl", "opencode", "openai/gpt-oss-20b", "hi", data_class="P2")
    with pytest.raises(ValueError, match="timeout"):
        cb.run_cli(tmp_path / "l.jsonl", "claude", "claudeAgent/claude-sonnet-5-5", "hi", timeout=10**400, data_class="P2")
