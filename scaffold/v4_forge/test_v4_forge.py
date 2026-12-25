"""V4 Forge acceptance + security hardening regression suite: real registry/engine/MCP/A2UI/preference paths.

Zero network calls, zero paid calls, zero package installs.
"""
from __future__ import annotations

import asyncio
import dataclasses
import io
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import scaffold.v4_forge as v4_forge  # noqa: E402
from scaffold.harmonia import egress as harmonia_egress  # noqa: E402
from scaffold.v4_forge import a2ui_covers as covers  # noqa: E402
from scaffold.v4_forge import apps_forge, execution_engine, preferences_store, tools_registry  # noqa: E402
from scaffold.v4_forge.apps_forge import AppForge, HttpAuthMiddleware  # noqa: E402
from scaffold.v4_forge.execution_engine import (  # noqa: E402
    ExecutionEngine,
    Outcome,
    RunResult,
    ScratchAdmission,
    expand_argv,
    host_backend,
    nvidia_free_vram_mib,
    sign_admit,
    vram_probe_tool,
)
from scaffold.v4_forge.preferences_store import (  # noqa: E402
    PreferencesStore,
    sign_edit,
    sign_file,
    sign_undo,
    sign_unlock,
)
from scaffold.v4_forge.tools_registry import (  # noqa: E402
    CONFIG_DIR,
    VALID_DATA_CLASSES,
    ConfigError,
    Tool,
    ToolRegistry,
    load_yaml_strict,
    main,
    sign_config_file,
)

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

SLEEPER = "import sys,time; time.sleep(float(sys.argv[1])); print('value', sys.argv[1])"
# gcpu_timeout_s: 1.0 stays strictly under the 2.0s TDR ceiling while avoiding Windows Defender startup flakes.
SPEC_TOOLS = f"""
version: 1
tools:
  - id: spec_sleep
    version: 0.1.0
    description: Sleeps then prints; speculative first, then a container, then the host.
    runner: gcpu
    fallback: [docker, host]
    timeout_s: 30
    gcpu_timeout_s: 1.0
    requires_gpu: true
    min_free_vram_mib: 0
    data_class_max: P0
    risk_tier: 0
    reversible: true
    transport: stdio
    command: {{argv: ["{{python}}", -c, "{SLEEPER}", "{{arg:delay}}"], image: "hive/test:local"}}
  - id: spec_host_only_fallback
    version: 0.1.0
    description: Speculative first, then the host.
    runner: gcpu
    fallback: [host]
    timeout_s: 30
    gcpu_timeout_s: 1.0
    requires_gpu: true
    min_free_vram_mib: 4096
    data_class_max: P0
    risk_tier: 0
    reversible: true
    transport: stdio
    command: {{argv: ["{{python}}", -c, "{SLEEPER}", "{{arg:delay}}"]}}
"""


def _write(p: Path, text: str) -> Path:
    p.write_text(text, encoding="utf-8")
    return p


@pytest.fixture()
def cfg(tmp_path):
    for name in ("tools.yaml", "apps.yaml", "preferences.yaml"):
        shutil.copy(CONFIG_DIR / name, tmp_path / name)
    return tmp_path


def _engine(tmp_path, text=SPEC_TOOLS, vram=8192, docker=None, **extra):
    reg = ToolRegistry(_write(tmp_path / "spec_tools.yaml", text))
    calls = []

    def docker_standin(tool, args, timeout, cwd):  # same argv a container would run, really executed
        calls.append(tool.id)
        if docker == "missing":
            from scaffold.v4_forge.execution_engine import BackendUnavailable
            raise BackendUnavailable("docker is not installed")
        return host_backend(tool, args, timeout, cwd)

    eng = ExecutionEngine(
        reg,
        backends={"docker": docker_standin},
        vram_probe=lambda: vram,
        scratch_dir=tmp_path / "scratch",
        cwd=tmp_path,
        **extra,
    )
    (tmp_path / "scratch").mkdir(exist_ok=True)
    return eng, calls


# ---- tools.yaml --------------------------------------------------------------------------------------
def test_default_configs_load_and_are_scoped():
    reg = ToolRegistry()
    forge = AppForge(reg)
    assert {"research", "media", "code", "voice", "covers"} <= set(forge.apps)
    for app in forge.apps.values():
        assert 5 <= len(app.tools) <= 15
    assert len(reg.revision) == 64


@pytest.mark.parametrize("edit, phrase", [
    (lambda t: t.replace("timeout_s: 10\n", "timeout_s: -1\n", 1), "timeout_s"),
    (lambda t: t.replace("    runner: host", "    runner: cloud", 1), "runner"),
    (lambda t: t + "  - id: file_digest\n" + t.split("  - id: file_digest\n")[1].split("  - id:")[0], "unique"),
    (lambda t: t.replace("gcpu_timeout_s: 1.5", "gcpu_timeout_s: 2.0"), "2.0 seconds"),
    (lambda t: t.replace("version: 1\n", "version: 1\nversion: 2\n", 1), "appears twice"),
    (lambda t: t.replace('image: "hive/embed:local"', 'image: "hive/embed:latest"'), "floating"),
    (lambda t: t.replace("runner: gcpu\n    fallback: [docker, host]", "runner: docker\n    fallback: [gcpu, host]", 1), "gcpu can only be the first"),
    (lambda t: t + "  - [not, a, tool\n", "not valid YAML"),
    (lambda t: t.replace("data_class_max: P1", "data_class_max: P3", 1), "data_class_max"),
])
def test_invalid_tools_edit_rejected_prior_state_kept(cfg, edit, phrase):
    reg = ToolRegistry(cfg / "tools.yaml")
    before_rev, before_tools = reg.revision, dict(reg.tools)
    path = cfg / "tools.yaml"
    path.write_text(edit(path.read_text("utf-8")), "utf-8")
    applied, msg = reg.reload()
    assert not applied and phrase in msg
    assert reg.revision == before_rev and reg.tools == before_tools
    assert reg.history == [before_rev]


def test_valid_tools_edit_applies_new_revision(cfg):
    reg = ToolRegistry(cfg / "tools.yaml")
    path = cfg / "tools.yaml"
    path.write_text(path.read_text("utf-8").replace("Short git status", "Brief git status"), "utf-8")
    applied, msg = reg.reload()
    assert applied and reg.get("git_status").description.startswith("Brief") and len(reg.history) == 2


def test_load_yaml_strict_unhashable_key_and_recursion():
    with pytest.raises(ConfigError, match="simple values|not valid YAML"):
        load_yaml_strict(b"? [a]\n: 1\n", "bad.yaml")
    deep = b"[" * 1200 + b"1" + b"]" * 1200
    with pytest.raises(ConfigError, match="not valid YAML"):
        load_yaml_strict(deep, "deep.yaml")


# ---- ExecutionEngine ----------------------------------------------------------------------------------
def test_gcpu_timeout_falls_back_gcpu_docker_host(tmp_path):
    eng, calls = _engine(tmp_path, docker="missing")
    t0 = time.monotonic()
    res = eng.run("spec_sleep", {"delay": "3"})   # real process overruns the 1.0 s kernel guard
    took = time.monotonic() - t0
    outcomes = [(a["runner"], a["outcome"]) for a in res.attempts]
    assert outcomes == [("gcpu", "timeout"), ("docker", "unavailable"), ("host", "ran")]
    assert res.ok and res.runner == "host" and b"value 3" in res.output
    assert not res.speculative and res.admitted and calls == ["spec_sleep"]
    assert took < 7.5  # gcpu was cut at 1.0 s, not allowed its full 3 s


def test_gcpu_timeout_falls_back_to_docker(tmp_path):
    eng, calls = _engine(tmp_path)
    res = eng.run("spec_sleep", {"delay": "2.2"})
    assert [a["outcome"] for a in res.attempts] == ["timeout", "ran"] and res.runner == "docker" and calls


def test_low_vram_declines_gcpu_and_falls_back(tmp_path):
    eng, _ = _engine(tmp_path, vram=2047)
    res = eng.run("spec_sleep", {"delay": "0"})
    assert res.attempts[0]["runner"] == "gcpu" and res.attempts[0]["outcome"] == "declined"
    assert "2047 MiB" in res.attempts[0]["why"] and res.runner == "docker" and not res.speculative
    # Tool floor above the 2048 watermark is honoured too, and an unknown reading is a decline.
    eng2, _ = _engine(tmp_path, vram=3000)
    assert eng2.run("spec_host_only_fallback", {"delay": "0"}).attempts[0]["outcome"] == "declined"
    eng3, _ = _engine(tmp_path, vram=None)
    assert eng3.run("spec_host_only_fallback", {"delay": "0"}).attempts[0]["outcome"] == "declined"


def test_vram_probe_nan_bool_float_and_min_device(tmp_path, monkeypatch):
    # NaN, bool (True is int subclass!), float, inf must all be declined.
    for bad_vram in (float("nan"), True, 4096.0, float("inf"), "8192"):
        eng, _ = _engine(tmp_path, vram=bad_vram)
        res = eng.run("spec_sleep", {"delay": "0"})
        assert res.attempts[0]["runner"] == "gcpu" and res.attempts[0]["outcome"] == "declined"

    # nvidia_free_vram_mib uses min() across multiple GPUs and supports explicit device_index.
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/nvidia-smi" if name == "nvidia-smi" else None)
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(stdout="8192\n1024\n4096\n", stderr="", returncode=0),
    )
    assert nvidia_free_vram_mib() == 1024
    assert nvidia_free_vram_mib(device_index=0) == 8192
    assert nvidia_free_vram_mib(device_index=2) == 4096
    assert nvidia_free_vram_mib(device_index=9) is None

    # Injected vram_probe is honored by vram_probe_tool and by ExecutionEngine.run("vram_probe").
    assert vram_probe_tool(root=tmp_path, vram_probe=lambda: 5120) == {"free_vram_mib": 5120}
    assert vram_probe_tool(root=tmp_path, vram_probe=lambda: float("nan")) == {"free_vram_mib": None}
    reg = ToolRegistry()
    eng_probe = ExecutionEngine(reg, vram_probe=lambda: 6144, cwd=tmp_path)
    out = json.loads(eng_probe.run("vram_probe").output)
    assert out == {"free_vram_mib": 6144}


def test_engine_refuses_gcpu_timeout_at_or_over_2s_even_if_registry_bypassed(tmp_path):
    eng, _ = _engine(tmp_path)
    good = eng.registry.get("spec_host_only_fallback")
    bad = Tool.model_construct(**{**dict(good), "gcpu_timeout_s": 2.5})
    eng.registry.get = lambda _id: bad  # simulate a descriptor that skipped validation
    res = eng.run("spec_host_only_fallback", {"delay": "0"})
    assert res.attempts[0] == {"runner": "gcpu", "outcome": "refused", "why": "gcpu timeout must be under 2.0 s"}
    assert res.runner == "host"
    with pytest.raises(ValueError, match="2.0 seconds"):
        Tool.model_validate({**good.model_dump(), "gcpu_timeout_s": 2.0})


def test_speculative_gcpu_output_never_admitted_without_pinned_key_verifier_and_token(tmp_path):
    # No ungated Store alias remains.
    assert not hasattr(execution_engine, "Store")
    assert not hasattr(v4_forge, "Store")

    key, other = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    pub = key.public_key()

    # Independent sealed verifier: recompute on the host runner and compare bytes.
    host_eng, _ = _engine(tmp_path, vram=0)  # forces host-path recomputation

    def host_verifier(data: bytes) -> bool:
        return host_eng.run("spec_host_only_fallback", {"delay": "0"}).output == data

    # Registering a gcpu verifier is refused at __init__.
    with pytest.raises(ConfigError, match="host.*docker"):
        _engine(tmp_path, public_key=pub, verifiers={"spec_sleep": ("gcpu", host_verifier)})

    eng, _ = _engine(
        tmp_path,
        public_key=pub,
        verifiers={
            "spec_sleep": ("docker", host_verifier),
            "always_false": ("host", lambda d: False),
            "non_bool": ("host", lambda d: 1),
        },
    )
    res = eng.run("spec_sleep", {"delay": "0"})
    assert res.runner == "gcpu" and res.speculative and not res.admitted and res.scratch_path.exists()

    # RunResult is frozen: direct mutation of admitted is impossible.
    with pytest.raises(dataclasses.FrozenInstanceError):
        res.admitted = True  # type: ignore[misc]

    # Caller cannot supply public_key or arbitrary verifier callable to admit().
    sig = sign_admit(key, res.tool_id, res.digest)
    with pytest.raises(TypeError):
        eng.admit(res, signature=sig, public_key=other.public_key())  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        eng.admit(res, signature=sig, verifier=lambda d: True)  # type: ignore[call-arg]

    admission = ScratchAdmission(tmp_path / "store")
    with pytest.raises(PermissionError):
        admission.put(res)

    # Spoofed admitted=True or forged _admit_token is refused by ScratchAdmission.put().
    spoofed = RunResult(
        tool_id=res.tool_id,
        ok=True,
        runner="gcpu",
        output=res.output,
        digest=res.digest,
        speculative=True,
        admitted=True,
        scratch_path=res.scratch_path,
    )
    with pytest.raises(PermissionError, match="admission token"):
        admission.put(spoofed)
    forged_tok = dataclasses.replace(spoofed, _admit_token=object())
    with pytest.raises(PermissionError, match="admission token"):
        admission.put(forged_tok)

    # Unregistered verifier, failing verifier, non-bool verifier, wrong key, raw digest (non-domain-separated), wrong tool_id.
    assert eng.admit(res, signature=sig, verifier_name="unknown")[0] is False
    assert eng.admit(res, signature=sig, verifier_name="always_false")[0] is False
    assert eng.admit(res, signature=sig, verifier_name="non_bool")[0] is False
    assert eng.admit(res, signature=sign_admit(other, res.tool_id, res.digest))[0] is False
    assert eng.admit(res, signature=key.sign(bytes.fromhex(res.digest)))[0] is False
    assert eng.admit(res, signature=sign_admit(key, "other_tool", res.digest))[0] is False

    # Tampered scratch file refused.
    original = res.scratch_path.read_bytes()
    res.scratch_path.write_bytes(original + b"tampered")
    ok_t, why_t, res_t = eng.admit(res, signature=sig)
    assert not ok_t and res_t is None and why_t == "the scratch result changed after the run"
    res.scratch_path.write_bytes(original)

    # Valid admission returns a new frozen RunResult with unforgeable token.
    ok, why, admitted_res = eng.admit(res, signature=sig)
    assert ok and admitted_res is not None and admitted_res.admitted and not res.admitted, why
    assert "_admit_token" not in admitted_res.public()
    assert admission.put(admitted_res).read_bytes() == original

    # Reusing admitted_res's token on a different tool_id or digest is refused.
    stolen = dataclasses.replace(admitted_res, tool_id="different_tool")
    with pytest.raises(PermissionError, match="admission token"):
        admission.put(stolen)


def test_no_shell_metacharacters_are_interpreted(tmp_path):
    reg = ToolRegistry(_write(tmp_path / "t.yaml", """
version: 1
tools:
  - id: echo_arg
    version: 1.0.0
    description: Print one argument back.
    runner: host
    timeout_s: 10
    data_class_max: P0
    risk_tier: 0
    reversible: true
    command: {argv: ["{python}", -c, "import sys; print(sys.argv[1])", "{arg:text}"]}
"""))
    eng = ExecutionEngine(reg, cwd=tmp_path)
    canary = tmp_path / "pwned"
    res = eng.run("echo_arg", {"text": f"x && echo hi > {canary} ; $(whoami)"})
    assert res.ok and not canary.exists() and b"&&" in res.output
    with pytest.raises(ConfigError, match="needs the argument"):
        eng.run("echo_arg", {})


def test_expand_argv_path_confinement_option_and_scheme_injection(cfg):
    reg = ToolRegistry(cfg / "tools.yaml")
    # Path traversal refused in argv tools (path, out, *_path).
    with pytest.raises(ConfigError, match="outside"):
        expand_argv(reg.get("python_compile"), {"path": "../../etc/passwd"}, cwd=cfg)
    with pytest.raises(ConfigError, match="outside"):
        expand_argv(reg.get("media_extract_audio"), {"path": "a.mp4", "out": "../escape.wav"}, cwd=cfg)
    custom_tool = Tool.model_validate({
        "id": "custom_path_tool", "version": "1.0.0", "description": "Tests *_path confinement.",
        "runner": "host", "timeout_s": 10, "data_class_max": "P0", "risk_tier": 0, "reversible": True,
        "command": {"argv": ["{python}", "-c", "pass", "{arg:src_path}"]},
    })
    with pytest.raises(ConfigError, match="outside"):
        expand_argv(custom_tool, {"src_path": "../../secret.txt"}, cwd=cfg)

    # Option injection (leading '-') refused on any arg.
    for bad in ("-v", "--exec=bad", "-o"):
        with pytest.raises(ConfigError, match="start with '-'"):
            expand_argv(reg.get("gcpu_embed"), {"text": bad}, cwd=cfg)
        with pytest.raises(ConfigError, match="start with '-'"):
            expand_argv(reg.get("pytest_run"), {"path": bad}, cwd=cfg)

    # Scheme-prefixed values (concat:, http:, file:, Windows drive prefix) refused.
    for bad in ("concat:a.mp4|b.mp4", "http://evil.example/a.mp4", "file:///etc/passwd", "C:\\Windows\\win.ini"):
        with pytest.raises(ConfigError, match="scheme"):
            expand_argv(reg.get("media_probe"), {"path": bad}, cwd=cfg)

    # Valid timestamps like 00:01:05 and confined relative paths succeed.
    argv = expand_argv(
        reg.get("media_thumbnail"),
        {"at": "00:01:05", "path": "clip.mp4", "out": "thumb.jpg"},
        cwd=cfg,
    )
    assert "00:01:05" in argv
    assert str((cfg / "clip.mp4").resolve()) in argv
    assert str((cfg / "thumb.jpg").resolve()) in argv


def test_subprocess_env_scrubbed_no_token_leak(tmp_path, monkeypatch):
    monkeypatch.setenv("HIVE_VOICE_MCP_TOKEN", "super-secret-voice-token-123456")
    monkeypatch.setenv("HIVE_MEDIA_MCP_TOKEN", "super-secret-media-token-123456")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-api-key-999999")
    reg = ToolRegistry(_write(tmp_path / "env_t.yaml", """
version: 1
tools:
  - id: dump_env
    version: 1.0.0
    description: Print environment variable names as JSON.
    runner: host
    timeout_s: 10
    data_class_max: P0
    risk_tier: 0
    reversible: true
    command: {argv: ["{python}", -c, "import json, os; print(json.dumps(dict(os.environ)))"]}
"""))
    eng = ExecutionEngine(reg, cwd=tmp_path)
    res = eng.run("dump_env")
    assert res.ok
    child_env = json.loads(res.output.decode("utf-8"))
    for secret in ("HIVE_VOICE_MCP_TOKEN", "HIVE_MEDIA_MCP_TOKEN", "OPENAI_API_KEY"):
        assert secret not in child_env
    assert child_env.get("PYTHONUTF8") == "1"


def test_entrypoint_paths_confined(cfg):
    eng = ExecutionEngine(ToolRegistry(cfg / "tools.yaml"), cwd=cfg)
    assert eng.run("file_digest", {"path": "tools.yaml"}).ok
    with pytest.raises(ConfigError, match="outside"):
        eng.run("file_digest", {"path": "../../etc/passwd"})


# ---- Policy Gate & Stop Latch Seam across all modules -------------------------------------------------
def test_policy_gate_and_stop_latch_all_seams(cfg, tmp_path):
    seen: list[tuple[str, dict]] = []

    def recording_allow(action: str, ctx: dict):
        seen.append((action, ctx))
        assert {"risk_tier", "data_class_max", "reversible", "targets"} <= set(ctx)
        return SimpleNamespace(verdict="ALLOW", why_plain="ok")

    def denying_gate(action: str, ctx: dict):
        seen.append((action, ctx))
        return SimpleNamespace(verdict="ESCALATE", why_plain=f"escalated {action}")

    stopped = [True]
    is_stopped = lambda: stopped[0]

    # 1. ExecutionEngine.run
    reg = ToolRegistry(cfg / "tools.yaml", policy_gate=denying_gate, is_stopped=is_stopped)
    eng_stopped = ExecutionEngine(reg, cwd=cfg, is_stopped=is_stopped)
    res_s = eng_stopped.run("file_digest", {"path": "tools.yaml"})
    assert not res_s.ok and "stop is latched" in res_s.why

    stopped[0] = False
    eng_denied = ExecutionEngine(reg, cwd=cfg, policy_gate=denying_gate)
    res_d = eng_denied.run("file_digest", {"path": "tools.yaml"})
    assert not res_d.ok and "escalated tool.run" in res_d.why

    eng_ok = ExecutionEngine(reg, cwd=cfg, policy_gate=recording_allow)
    assert eng_ok.run("file_digest", {"path": "tools.yaml"}).ok
    assert any(a == "tool.run" and c["targets"] == ["tools.yaml"] and c["data_class_max"] == "P1" for a, c in seen)

    # 2. ExecutionEngine.admit & ScratchAdmission.put
    key = Ed25519PrivateKey.generate()
    spec_eng, _ = _engine(
        tmp_path,
        public_key=key.public_key(),
        verifiers={"spec_sleep": ("host", lambda d: True)},
        policy_gate=denying_gate,
    )
    # Run without policy gate to obtain a real scratch result, then test admit + put gates.
    spec_eng_open, _ = _engine(
        tmp_path,
        public_key=key.public_key(),
        verifiers={"spec_sleep": ("host", lambda d: True)},
    )
    spec_res = spec_eng_open.run("spec_sleep", {"delay": "0"})
    sig = sign_admit(key, spec_res.tool_id, spec_res.digest)
    ok_a, why_a, _ = spec_eng.admit(spec_res, signature=sig)
    assert not ok_a and "escalated scratch.admit" in why_a
    spec_eng_stopped, _ = _engine(
        tmp_path,
        public_key=key.public_key(),
        verifiers={"spec_sleep": ("host", lambda d: True)},
        is_stopped=lambda: True,
    )
    ok_as, why_as, _ = spec_eng_stopped.admit(spec_res, signature=sig)
    assert not ok_as and "stop is latched" in why_as

    ok_real, _, admitted_res = spec_eng_open.admit(spec_res, signature=sig)
    assert ok_real and admitted_res is not None
    with pytest.raises(PermissionError, match="stop is latched"):
        ScratchAdmission(tmp_path / "sa1", is_stopped=lambda: True).put(admitted_res)
    with pytest.raises(PermissionError, match="escalated scratch.put"):
        ScratchAdmission(tmp_path / "sa2", policy_gate=denying_gate).put(admitted_res)

    # 3. ScopedToolServer._dispatch
    forge_denied = AppForge(reg, ExecutionEngine(reg, cwd=cfg), cfg / "apps.yaml", policy_gate=denying_gate)
    srv = forge_denied.activate("research")
    out_mcp = asyncio.run(srv.call("file_digest", {"path": "apps.yaml"}))
    assert not out_mcp["ok"] and "escalated mcp.dispatch" in out_mcp["why"]
    forge_stopped = AppForge(reg, ExecutionEngine(reg, cwd=cfg), cfg / "apps.yaml", is_stopped=lambda: True)
    srv_s = forge_stopped.activate("research")
    out_mcps = asyncio.run(srv_s.call("file_digest", {"path": "apps.yaml"}))
    assert not out_mcps["ok"] and "stop is latched" in out_mcps["why"]

    # 4. CoverRegistry.install
    creg_stopped = covers.CoverRegistry(is_stopped=lambda: True)
    with pytest.raises(covers.CoverError, match="stop is latched"):
        creg_stopped.install(_b(_cover()), user_initiated=True)
    creg_denied = covers.CoverRegistry(policy_gate=denying_gate)
    with pytest.raises(covers.CoverError, match="escalated cover.install"):
        creg_denied.install(_b(_cover()), user_initiated=True)

    # 5. PreferencesStore.switch & PreferencesStore.edit
    pstore_stopped = PreferencesStore(cfg / "preferences.yaml", public_key=key.public_key(), is_stopped=lambda: True)
    with pytest.raises(ConfigError, match="stop is latched"):
        pstore_stopped.switch("guest")
    with pytest.raises(ConfigError, match="stop is latched"):
        pstore_stopped.edit("default", {"brevity": "detailed"}, sign_edit(key, "default", {"brevity": "detailed"}, pstore_stopped.revision, pstore_stopped.seq))
    pstore_denied = PreferencesStore(cfg / "preferences.yaml", public_key=key.public_key(), policy_gate=denying_gate)
    with pytest.raises(ConfigError, match="escalated prefs.switch"):
        pstore_denied.switch("guest")
    with pytest.raises(ConfigError, match="escalated prefs.edit"):
        pstore_denied.edit("default", {"brevity": "detailed"}, sign_edit(key, "default", {"brevity": "detailed"}, pstore_denied.revision, pstore_denied.seq))

    # 6 & 7. ToolRegistry.reload & AppForge.reload
    stopped[0] = True
    assert not reg.reload()[0] and "stop is latched" in reg.reload()[1]
    stopped[0] = False
    assert not reg.reload()[0] and "escalated tools.reload" in reg.reload()[1]
    assert not forge_stopped.reload()[0] and "stop is latched" in forge_stopped.reload()[1]
    assert not forge_denied.reload()[0] and "escalated apps.reload" in forge_denied.reload()[1]


# ---- hive run <id> ------------------------------------------------------------------------------------
def test_hive_run_cli_main(cfg):
    out = io.StringIO()
    assert main(["--tools", str(cfg / "tools.yaml"), "run", "hive_selftest"], out=out) == 0
    body = json.loads(out.getvalue())
    assert body["ok"] and body["runner"] == "host" and json.loads(body["output"])["tools"] == 24
    out = io.StringIO()
    assert main(["--tools", str(cfg / "tools.yaml"), "run", "no_such_tool"], out=out) == 2
    assert "no tool called" in json.loads(out.getvalue())["why"]
    out = io.StringIO()
    assert main(["--tools", str(cfg / "tools.yaml"), "check"], out=out) == 0 and json.loads(out.getvalue())["tools"] == 24


def test_hive_run_as_module_process(tmp_path):
    p = subprocess.run([sys.executable, "-m", "scaffold.v4_forge", "run", "hive_selftest"], cwd=ROOT,
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 0 and json.loads(p.stdout)["ok"] is True, p.stderr


# ---- apps.yaml + scoped MCP + detached .sig + cross-validation + HTTP middleware ---------------------
def test_tools_list_is_exactly_the_active_slice_and_outside_calls_refused(cfg):
    reg = ToolRegistry(cfg / "tools.yaml")
    forge = AppForge(reg, ExecutionEngine(reg, cwd=cfg), cfg / "apps.yaml")
    for app_id, app in forge.apps.items():
        srv = forge.activate(app_id)
        assert asyncio.run(srv.list_tools()) == app.tools
    srv = forge.activate("research")
    assert "git_status" not in asyncio.run(srv.list_tools())
    refused = asyncio.run(srv.call("git_status", {}))
    assert refused == {"ok": False, "why": "'git_status' is not part of the research app"}
    ok = asyncio.run(srv.call("file_digest", {"path": "apps.yaml"}))
    assert ok["ok"] and ok["runner"] == "host"
    # Even the server object alone does not know the out-of-slice tool.
    from mcp.server.mcpserver.exceptions import ToolError
    with pytest.raises(ToolError):
        asyncio.run(srv.server.call_tool("git_status", {"args": {}}))


@pytest.mark.parametrize("edit, phrase", [
    (lambda t: t.replace("tools: [file_list, file_digest, git_log, image_info, hive_selftest, cover_validate]",
                         "tools: [file_list, file_digest, git_log, git_status, git_diff, python_compile, pytest_run, image_info,"
                         " hive_selftest, cover_validate, cover_export, media_probe, media_trim, media_thumbnail,"
                         " media_extract_audio, vram_probe]"), "at most 15"),
    (lambda t: t.replace("tools: [media_probe, media_extract_audio, media_trim, vram_probe, hive_selftest]",
                         "tools: [media_probe, vram_probe, hive_selftest]"), "at least 5"),
    (lambda t: t.replace("cover_validate]", "rm_rf_everything]", 1), "unknown tools"),
    (lambda t: t.replace("host: 127.0.0.1\n      port: 8796", "host: 0.0.0.0\n      port: 8796"), "loopback"),
    (lambda t: t.replace('"http://127.0.0.1:8798"', '"*"'), "origin"),
    (lambda t: t.replace('"http://127.0.0.1:8798"', '"https://evil.example:443"'), "origin"),
    (lambda t: t.replace("token_env: HIVE_VOICE_MCP_TOKEN", "token: hunter2"), "Extra inputs"),
    (lambda t: t.replace("tools: [media_probe, media_thumbnail", "tools: [git_status, media_probe, media_thumbnail"), "stdio-only"),
])
def test_invalid_apps_edit_rejected_prior_state_kept(cfg, edit, phrase):
    reg = ToolRegistry(cfg / "tools.yaml")
    forge = AppForge(reg, ExecutionEngine(reg, cwd=cfg), cfg / "apps.yaml")
    srv = forge.activate("research")
    before_apps, before_rev = forge.apps, forge.revision
    path = cfg / "apps.yaml"
    path.write_text(edit(path.read_text("utf-8")), "utf-8")
    applied, msg = forge.reload()
    assert not applied and phrase in msg, msg
    assert forge.apps == before_apps and forge.revision == before_rev and forge.active is srv


def test_valid_apps_edit_reslices_active_server(cfg):
    reg = ToolRegistry(cfg / "tools.yaml")
    forge = AppForge(reg, ExecutionEngine(reg, cwd=cfg), cfg / "apps.yaml")
    forge.activate("research")
    path = cfg / "apps.yaml"
    path.write_text(path.read_text("utf-8").replace("hive_selftest, cover_validate]", "hive_selftest, git_status]", 1), "utf-8")
    assert forge.reload()[0]
    assert "git_status" in asyncio.run(forge.active.list_tools())
    assert "cover_validate" not in asyncio.run(forge.active.list_tools())


def test_detached_sig_reload_tools_and_apps(cfg):
    key = Ed25519PrivateKey.generate()
    other = Ed25519PrivateKey.generate()

    # ToolRegistry with public_key requires valid tools.yaml.sig on reload.
    tpath = cfg / "tools.yaml"
    reg = ToolRegistry(tpath, public_key=key.public_key())
    rev0 = reg.revision
    tpath.write_text(tpath.read_text("utf-8").replace("Short git status", "Signed git status"), "utf-8")
    assert not reg.reload()[0] and reg.revision == rev0
    (cfg / "tools.yaml.sig").write_text(sign_config_file(other, "tools.yaml", tpath.read_bytes()).hex(), "ascii")
    assert not reg.reload()[0] and reg.revision == rev0
    (cfg / "tools.yaml.sig").write_text(sign_config_file(key, "tools.yaml", tpath.read_bytes()).hex(), "ascii")
    assert reg.reload()[0] and reg.get("git_status").description.startswith("Signed")

    # AppForge with public_key requires valid apps.yaml.sig on reload.
    apath = cfg / "apps.yaml"
    forge = AppForge(reg, ExecutionEngine(reg, cwd=cfg), apath, public_key=key.public_key())
    arev0 = forge.revision
    apath.write_text(apath.read_text("utf-8").replace("Find, read and cite", "Signed research"), "utf-8")
    assert not forge.reload()[0] and forge.revision == arev0
    (cfg / "apps.yaml.sig").write_text(sign_config_file(key, "apps.yaml", apath.read_bytes()).hex(), "ascii")
    assert forge.reload()[0] and forge.apps["research"].description.startswith("Signed")


def test_tools_reload_validated_cross_checks_apps_and_atomic_app_reload(cfg, monkeypatch):
    tpath = cfg / "tools.yaml"
    apath = cfg / "apps.yaml"
    reg = ToolRegistry(tpath)
    forge = AppForge(reg, ExecutionEngine(reg, cwd=cfg), apath)
    srv = forge.activate("voice")
    before_rev = reg.revision

    # Flipping media_probe (used by streamable_http 'voice'/'media') to transport: stdio must be refused!
    original_tools = tpath.read_text("utf-8")
    flipped = original_tools.replace(
        "  - id: media_probe\n" + original_tools.split("  - id: media_probe\n")[1].split("  - id: media_thumbnail")[0],
        ("  - id: media_probe\n" + original_tools.split("  - id: media_probe\n")[1].split("  - id: media_thumbnail")[0]).replace("transport: any", "transport: stdio"),
    )
    tpath.write_text(flipped, "utf-8")
    applied, msg = reg.reload_validated(forge)
    assert not applied and "stdio-only" in msg
    assert reg.revision == before_rev and forge.active is srv

    # Restore valid tools.yaml and verify atomic AppForge.reload() keeps prior state if server build raises.
    tpath.write_text(original_tools, "utf-8")
    before_app_rev = forge.revision
    before_apps = forge.apps
    apath.write_text(apath.read_text("utf-8").replace("Prepare recordings", "Updated recordings"), "utf-8")
    monkeypatch.setattr(forge, "_build_server", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("boom")))
    applied_a, msg_a = forge.reload()
    assert not applied_a and "previous settings are still active" in msg_a
    assert forge.revision == before_app_rev and forge.apps == before_apps and forge.active is srv


def test_streamable_http_origin_bearer_unknown_app_middleware_403_and_ipv6(cfg, monkeypatch):
    reg = ToolRegistry(cfg / "tools.yaml")
    apath = cfg / "apps.yaml"
    # Add an IPv6 loopback app to verify bracketed URL formatting.
    apath.write_text(
        apath.read_text("utf-8")
        + """
  voice_v6:
    description: Loopback IPv6 test app.
    transport:
      kind: streamable_http
      host: "::1"
      port: 8799
      path: /mcp
      allowed_origins: ["http://[::1]:8799"]
      token_env: HIVE_VOICE_MCP_TOKEN
    tools: [media_probe, media_extract_audio, media_trim, vram_probe, hive_selftest]
    a2ui_catalogs: ["hexGenieOS:showme-v1"]
""",
        encoding="utf-8",
    )
    forge = AppForge(reg, path=apath)
    assert forge.transport("code") == {"kind": "stdio", "clients": 1}
    t = forge.transport("voice")
    assert t["kind"] == "streamable_http" and t["host"] == "127.0.0.1" and t["url"] == "http://127.0.0.1:8798/mcp"
    t6 = forge.transport("voice_v6")
    assert t6["url"] == "http://[::1]:8799/mcp"

    # Unknown app returns (False, "unknown app"), never KeyError.
    assert forge.check_request("no_such_app", {}) == (False, "unknown app")

    good = {"Origin": "http://127.0.0.1:8798", "Authorization": "Bearer " + "t" * 32}
    monkeypatch.delenv("HIVE_VOICE_MCP_TOKEN", raising=False)
    assert forge.check_request("voice", good) == (False, "no access token is set in HIVE_VOICE_MCP_TOKEN")
    monkeypatch.setenv("HIVE_VOICE_MCP_TOKEN", "t" * 32)
    assert forge.check_request("voice", good) == (True, "allowed")
    assert not forge.check_request("voice", {**good, "Origin": "http://evil.example"})[0]
    assert not forge.check_request("voice", {**good, "Origin": "http://127.0.0.1:8796"})[0]
    assert not forge.check_request("voice", {**good, "Authorization": "Bearer wrong"})[0]
    assert not forge.check_request("voice", {"Origin": good["Origin"]})[0]
    assert not forge.check_request("code", good)[0]

    # Sync request middleware wrapper returns HTTP 403 on failure and delegates on success.
    called = []
    wrapped = forge.wrap_http_handler("voice", lambda h, b: (called.append(True), {"status": 200, "body": "ok"})[1])
    bad_resp = wrapped({"Origin": "http://evil.example"})
    assert bad_resp["status"] == 403 and not called
    ok_resp = wrapped(good)
    assert ok_resp["status"] == 200 and called == [True]

    # ASGI HttpAuthMiddleware returns HTTP 403 on failure and delegates on success.
    sent = []

    async def inner(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    mw = forge.wrap_asgi("voice", inner)
    assert isinstance(mw, HttpAuthMiddleware)

    async def run_asgi(hdrs):
        sent.clear()
        scope = {"type": "http", "headers": [(k.encode(), v.encode()) for k, v in hdrs.items()]}
        await mw(scope, lambda: None, lambda msg: asyncio.sleep(0, result=sent.append(msg)))
        return sent[0]["status"]

    assert asyncio.run(run_asgi({"Origin": "http://evil.example"})) == 403
    assert asyncio.run(run_asgi(good)) == 200


# ---- A2UI 1.0 covers ------------------------------------------------------------------------------------
def _cover(**over):
    c = {"version": "1.0", "kind": "cover", "id": "neon-desk", "title": "Neon desk", "author": "ian",
         "catalogId": "hexGenieOS:covers-v1",
         "theme": {"palette": {"accent": "#ff00aa", "base": "#101018"}, "font": "rounded", "motion": "none"},
         "components": [{"id": "root", "component": "Cover", "children": ["bg", "gal"]},
                        {"id": "bg", "component": "Backdrop"},
                        {"id": "gal", "component": "Gallery", "label": "Pictures", "action": {"event": {"name": "browse"}}}],
         "private": {"gallery_folder": "Pictures/Mine", "slot": 2}}
    c.update(over)
    return c


def _b(obj) -> bytes:
    return json.dumps(obj).encode()


def test_valid_cover_and_showme_surface_accepted():
    assert covers.validate_cover(_b(_cover())).id == "neon-desk"
    # Benign colons after word chars ("Profile: Neon", "Metadata: x") must NOT false-positive on file:/data:.
    assert covers.validate_cover(_b(_cover(title="Profile: Neon"))).title == "Profile: Neon"
    assert covers.validate_cover(_b(_cover(title="Metadata: x"))).title == "Metadata: x"

    surface = [{"version": "1.0", "createSurface": {"surfaceId": "help", "catalogId": "hexGenieOS:showme-v1"}},
               {"version": "1.0", "updateComponents": {"surfaceId": "help", "components": [
                   {"id": "root", "component": "ShowMe", "children": ["s"]},
                   {"id": "s", "component": "Steps", "action": {"event": {"name": "next"}}}]}}]
    assert covers.validate_surface(_b(surface), {"hexGenieOS:showme-v1"}) == ("help", "hexGenieOS:showme-v1")
    with pytest.raises(covers.CoverError, match="not allowed here"):
        covers.validate_surface(_b(surface), {"hexGenieOS:media-v1"})


@pytest.mark.parametrize("raw, phrase", [
    (b'{"version":"1.0","version":"1.0"}', "appears twice"),
    (b'{"a": NaN}', "not allowed"),
    (b"x" * (17 * 1024), "larger"),
    (_b(_cover(title="<script>alert(1)</script>")), "code, markup or a link"),
    (_b(_cover(title="see https://evil.example/x")), "code, markup or a link"),
    (_b(_cover(title="javascript:void(0)")), "code, markup or a link"),
    (_b(_cover(title="data:text/html,hi")), "code, markup or a link"),
    (_b(_cover(title="see file:///etc/passwd")), "code, markup or a link"),
    (_b(_cover(title="blob:https://evil")), "code, markup or a link"),
    (_b(_cover(title="java\u200bscript:void(0)")), "code, markup or a link"),
    (_b(_cover(title="\uff4a\uff41\uff56\uff41\uff53\uff43\uff52\uff49\uff50\uff54:void(0)")), "code, markup or a link"),
    (_b(_cover(title="Last chance! 3-day streak")), "timer, streak, badge or push"),
    (_b(_cover(title="Limited time offer")), "timer, streak, badge or push"),
    (_b(_cover(title="3 unread messages")), "timer, streak, badge or push"),
    (_b(_cover(title="Enable push notification")), "timer, streak, badge or push"),
    (_b(_cover(title="L\u200bast chance! 3-day str\u200beak")), "timer, streak, badge or push"),
    (_b(_cover(onclick="go")), "executable"),
    (_b(_cover(background_url="x")), "executable"),
    (_b(_cover(expires_at="2026-12-31")), "timer, streak, badge or push"),
    (_b(_cover(limited_time=True)), "timer, streak, badge or push"),
    (_b(_cover(countdown=60)), "timer, streak, badge or push"),
    (_b(_cover(daily_streak=7)), "timer, streak, badge or push"),
    (_b(_cover(private={"streak": 3})), "timer, streak, badge or push"),
    (_b(_cover(private={"str\u200beak": 3})), "timer, streak, badge or push"),
    (_b(_cover(badge_count=3)), "timer, streak, badge or push"),
    (_b(_cover(unread_count=9)), "timer, streak, badge or push"),
    (_b(_cover(notification_count=1)), "timer, streak, badge or push"),
    (_b(_cover(push_notify=True)), "timer, streak, badge or push"),
    (_b(_cover(unprompted_push={"at": "08:00"})), "timer, streak, badge or push"),
    (_b(_cover(mystery_field="x")), "Extra inputs"),
    (_b(_cover(catalogId="evil:catalog")), "not allowed here"),
    (_b(_cover(components=[{"id": "root", "component": "Cover", "action": {"event": {"name": "rm"}}}])), "only sends"),
    (_b(_cover(components=[{"id": "root", "component": "Script"}])), "not in catalog"),
    (_b(_cover(components=[{"id": "root", "component": "Cover", "children": ["root"]}])), "unknown child"),
])
def test_bad_cover_payloads_rejected(raw, phrase):
    with pytest.raises(covers.CoverError, match=phrase):
        covers.validate_cover(raw)


def test_covers_user_initiated_and_private_never_exported():
    reg = covers.CoverRegistry()
    with pytest.raises(covers.CoverError, match="only installed when you choose"):
        reg.install(_b(_cover()), user_initiated=False)
    assert reg.install(_b(_cover()), user_initiated=True) == ["neon-desk"]
    assert reg.private_setup("neon-desk") == {"gallery_folder": "Pictures/Mine", "slot": 2}
    raw = reg.export("my-pack", ["neon-desk"], title="My pack")
    assert b"gallery_folder" not in raw and b"private" not in raw and b"Pictures/Mine" not in raw
    pack = covers.validate_cover(raw)
    assert pack.kind == "pack" and pack.covers[0].id == "neon-desk"
    # A pack that smuggles a private setup is refused on import.
    smuggled = json.loads(raw)
    smuggled["covers"][0]["private"] = {"gallery_folder": "x"}
    with pytest.raises(covers.CoverError, match="Extra inputs"):
        covers.validate_cover(_b(smuggled))
    # Installing a shared pack never overwrites my private setup.
    reg.install(raw, user_initiated=True)
    assert reg.private_setup("neon-desk")["slot"] == 2


def test_cover_tools_require_user_initiated_and_long_id_export(cfg):
    long_id = "a" * 40
    (cfg / "c.json").write_bytes(_b(_cover(id=long_id)))
    eng = ExecutionEngine(ToolRegistry(cfg / "tools.yaml"), cwd=cfg)
    assert json.loads(eng.run("cover_validate", {"path": "c.json"}).output)["ok"] is True
    # Without explicit user_initiated=True, cover_export refuses!
    refused = json.loads(eng.run("cover_export", {"path": "c.json", "out": "shared.json"}).output)
    assert refused["ok"] is False and "only installed when you choose" in refused["why"]
    # With explicit user_initiated=True, even a 40-char cover id exports cleanly without overflowing Pack.id.
    out = json.loads(eng.run("cover_export", {"path": "c.json", "out": "shared.json", "user_initiated": True}).output)
    assert out["ok"] and b"private" not in (cfg / "shared.json").read_bytes()
    exported = json.loads((cfg / "shared.json").read_text("utf-8"))
    assert len(exported["id"]) <= 40


def test_research_catalog_parity_with_genie_surface(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scaffold" / "workspace"))
    import genie_surface as gs

    cat_id = gs.CREATE["createSurface"]["catalogId"]
    expected = {"Research": ""}
    for entry in gs.CATALOG.values():
        expected[entry["component"]] = entry["action"]["event"]["name"]
    assert covers.CATALOGS[cat_id] == expected
    assert covers.validate_surface(json.dumps(gs.messages()).encode("utf-8"), {cat_id}) == ("research", cat_id)


# ---- preferences.yaml -----------------------------------------------------------------------------------
@pytest.fixture()
def prefs(cfg):
    key = Ed25519PrivateKey.generate()
    seen = []

    def regression(before, after):
        seen.append((before, after))
        if after["transcript_visible"] is False and before["transcript_visible"] is True:
            return "transcripts are now hidden; voice answers can't be reviewed later"
        return None

    def broken(before, after):
        raise RuntimeError("checker crashed")

    store = PreferencesStore(cfg / "preferences.yaml", public_key=key.public_key(), hooks=[regression, broken])
    return store, key, seen, cfg


def test_prefs_require_key_and_signature(prefs):
    store, key, _, cfg = prefs
    with pytest.raises(ConfigError, match="public key is required"):
        PreferencesStore(cfg / "preferences.yaml", public_key=None)
    with pytest.raises(ConfigError, match="not signed"):
        store.edit("default", {"brevity": "detailed"}, None)
    forged = Ed25519PrivateKey.generate()
    with pytest.raises(ConfigError, match="not yours"):
        store.edit("default", {"brevity": "detailed"}, sign_edit(forged, "default", {"brevity": "detailed"}, store.revision, store.seq))
    # Signature binds the exact change: a signed change can't be swapped for another.
    sig = sign_edit(key, "default", {"brevity": "detailed"}, store.revision, store.seq)
    with pytest.raises(ConfigError, match="not yours"):
        store.edit("default", {"brevity": "short", "formatting": "plain"}, sig)
    assert store.effective_setting("brevity") == "short"


def test_prefs_edit_undo_nonblocking_warning_and_anti_replay(prefs):
    store, key, seen, cfg = prefs
    r0, s0 = store.revision, store.seq
    change = {"transcript_visible": False, "routing": {"model_preference": "qwen3-8b"}}
    sig0 = sign_edit(key, "default", change, r0, s0)
    out = store.edit("default", change, sig0)
    assert out["applied"] and out["saved"] and store.effective_setting("transcript_visible") is False
    assert store.seq == s0 + 1
    assert "transcripts are now hidden" in out["warnings"][0]
    assert any("could not run" in w for w in out["warnings"])      # crashing check is a warning, not a block
    assert "model_preference: qwen3-8b" in (cfg / "preferences.yaml").read_text("utf-8")
    assert store.effective_setting("routing.prefer_local") is True   # sibling keys survive a nested edit
    with pytest.raises(ConfigError, match="not signed"):
        store.undo(None)
    store.undo(sign_undo(key, store.revision, store.seq))
    assert store.revision == r0 and store.effective_setting("transcript_visible") is True
    assert store.seq == s0 + 2
    # Edit-then-undo returns to r0, but monotonic seq prevents replaying sig0!
    with pytest.raises(ConfigError, match="not yours"):
        store.edit("default", change, sig0)
    # Persisted seq survives reload/restart so replay remains impossible.
    reopened = PreferencesStore(cfg / "preferences.yaml", public_key=key.public_key())
    assert reopened.seq == s0 + 2
    with pytest.raises(ConfigError, match="not yours"):
        reopened.edit("default", change, sig0)
    with pytest.raises(ConfigError, match="nothing to undo"):
        store.undo(sign_undo(key, store.revision, store.seq))


@pytest.mark.parametrize("change, phrase", [
    ({"brevity": "verbose"}, "brevity"),
    ({"quiet_hours": {"start": "25:00", "end": "07:00"}}, "quiet_hours"),
    ({"reduced_motion": "yes"}, "reduced_motion"),
    ({"routing": {"max_cloud_data_class": "P9"}}, "max_cloud_data_class"),
    ({"routing": {"max_cloud_data_class": "P3"}}, "max_cloud_data_class"),
    ({"routing": {"max_cloud_data_class": "P1"}}, "only tighten"),
    ({"surprise": 1}, "surprise"),
])
def test_prefs_invalid_edit_rejected_state_unchanged(prefs, change, phrase):
    store, key, _, cfg = prefs
    raw, rev, eff = (cfg / "preferences.yaml").read_bytes(), store.revision, store.effective()
    with pytest.raises(ConfigError, match=phrase) as e:
        store.edit("default", change, sign_edit(key, "default", change, store.revision, store.seq))
    assert "previous settings are still active" in str(e.value)
    assert (cfg / "preferences.yaml").read_bytes() == raw and store.revision == rev and store.effective() == eff


def test_dataclass_p3_removed_and_prefs_tighten_only(cfg):
    assert VALID_DATA_CLASSES == harmonia_egress.VALID_DATA_CLASSES == ("P0", "P1", "P2")
    key = Ed25519PrivateKey.generate()
    # Baseline cap P2: tightening P2 -> P1 -> P0 allowed; raising above baseline P1 -> P2 refused.
    p = cfg / "preferences.yaml"
    p.write_text(p.read_text("utf-8").replace("max_cloud_data_class: P0", "max_cloud_data_class: P1", 1), "utf-8")
    store = PreferencesStore(p, public_key=key.public_key())
    # Raising above baseline P1 -> P2 is refused.
    raise_ch = {"routing": {"max_cloud_data_class": "P2"}}
    with pytest.raises(ConfigError, match="only tighten"):
        store.edit("default", raise_ch, sign_edit(key, "default", raise_ch, store.revision, store.seq))
    # Tightening P1 -> P0 succeeds.
    tighten_ch = {"routing": {"max_cloud_data_class": "P0"}}
    assert store.edit("default", tighten_ch, sign_edit(key, "default", tighten_ch, store.revision, store.seq))["applied"]
    assert store.effective_setting("routing.max_cloud_data_class") == "P0"
    # Even a learned value above baseline cap is clamped.
    unset_ch = {"routing": {"max_cloud_data_class": None}}
    store.edit("default", unset_ch, sign_edit(key, "default", unset_ch, store.revision, store.seq))
    assert store.effective_setting("routing.max_cloud_data_class", learned_value="P2") == "P1"


def test_prefs_hand_edit_reload_needs_signature(prefs):
    store, key, _, cfg = prefs
    path = cfg / "preferences.yaml"
    rev = store.revision
    path.write_text(path.read_text("utf-8").replace("brevity: short", "brevity: detailed"), "utf-8")
    applied, msg = store.reload()
    assert not applied and "no valid preferences.yaml.sig" in msg and store.revision == rev
    (cfg / "preferences.yaml.sig").write_text(sign_file(key, path.read_bytes()).hex(), "ascii")
    assert store.reload()[0] and store.effective_setting("brevity") == "detailed"
    # Signed but schema-invalid hand edit: refused, prior state kept.
    path.write_text(path.read_text("utf-8").replace("brevity: detailed", "brevity: chatty"), "utf-8")
    (cfg / "preferences.yaml.sig").write_text(sign_file(key, path.read_bytes()).hex(), "ascii")
    applied, msg = store.reload()
    assert not applied and "brevity" in msg and store.effective_setting("brevity") == "detailed"


def test_prefs_guest_isolation_and_signed_owner_unlock(prefs):
    store, key, _, cfg = prefs
    forged = Ed25519PrivateKey.generate()
    raw = (cfg / "preferences.yaml").read_bytes()
    assert store.profile == "default" and store.effective_setting("brevity") == "short"
    store.switch("guest")
    assert store.effective_setting("brevity") == "normal" and store.effective_setting("formatting") == "plain"
    assert store.effective_setting("quiet_hours") is None               # default's quiet hours don't leak
    assert store.effective_setting("routing.model_preference", learned_value="owner-tuned") is None
    change = {"brevity": "detailed"}
    out = store.edit("guest", change, sign_edit(key, "guest", change, store.revision, store.seq))
    assert out["saved"] is False and store.effective_setting("brevity") == "detailed"
    assert (cfg / "preferences.yaml").read_bytes() == raw              # guest leaves no trace on disk

    # Guest -> default WITHOUT unlock token is REFUSED!
    with pytest.raises(ConfigError, match="owner unlock token"):
        store.switch("default")
    assert store.profile == "guest"

    # Guest -> default with FORGED unlock token is REFUSED!
    bad_unlock = sign_unlock(forged, "default", store.revision, store.seq)
    with pytest.raises(ConfigError, match="unlock token is invalid"):
        store.switch("default", unlock_signature=bad_unlock)
    assert store.profile == "guest"

    # Guest -> default with VALID signed owner unlock token SUCCEEDS!
    unlock_sig = sign_unlock(key, "default", store.revision, store.seq)
    assert store.switch("default", unlock_signature=unlock_sig) == "default"
    store.switch("guest")
    assert store.effective_setting("brevity") == "normal"              # guest session was discarded

    # Replaying the already-used unlock token fails because seq advanced!
    with pytest.raises(ConfigError, match="unlock token is invalid"):
        store.switch("default", unlock_signature=unlock_sig)

    # Fresh unlock token succeeds.
    unlock_sig2 = sign_unlock(key, "default", store.revision, store.seq)
    assert store.switch("default", unlock_signature=unlock_sig2) == "default"
    assert store.effective_setting("brevity") == "short"
    with pytest.raises(ConfigError, match="no profile"):
        store.switch("admin")


def test_prefs_writable_state_dir(cfg, tmp_path):
    key = Ed25519PrivateKey.generate()
    seed = cfg / "preferences.yaml"
    seed_before = seed.read_bytes()
    state_dir = tmp_path / "writable_state"

    store = PreferencesStore(seed, public_key=key.public_key(), state_dir=state_dir)
    change = {"brevity": "detailed"}
    out = store.edit("default", change, sign_edit(key, "default", change, store.revision, store.seq))
    assert out["saved"] is True
    # Read-only seed file untouched; writes went exclusively to state_dir.
    assert seed.read_bytes() == seed_before
    assert (state_dir / "preferences.yaml").exists()
    assert (state_dir / "preferences.yaml.seq").exists()
    assert not (cfg / "preferences.yaml.seq").exists()

    # Re-opening with the same state_dir restores both edited settings and seq.
    reopened = PreferencesStore(seed, public_key=key.public_key(), state_dir=state_dir)
    assert reopened.effective_setting("brevity") == "detailed"
    assert reopened.seq == 1


def test_user_preference_overrides_learned_router_weights(prefs):
    store, key, _, _ = prefs
    # Not set by the user: the learned router weight applies.
    assert store.effective_setting("routing.model_preference", learned_value="router-pick", with_source=True) \
        == ("router-pick", "learned")
    change = {"routing": {"model_preference": "my-choice", "prefer_local": False}}
    store.edit("default", change, sign_edit(key, "default", change, store.revision, store.seq))
    for learned in ("router-pick", "", 0, "my-choice-v2"):
        assert store.effective_setting("routing.model_preference", learned_value=learned) == "my-choice"
    assert store.effective_setting("routing.prefer_local", learned_value=True, with_source=True) == (False, "user")
    # Unsetting hands control back to the learned value.
    unset = {"routing": {"model_preference": None}}
    store.edit("default", unset, sign_edit(key, "default", unset, store.revision, store.seq))
    assert store.effective_setting("routing.model_preference", learned_value="router-pick") == "router-pick"


# ---- Charter §12 annotations ----------------------------------------------------------------------------
def test_charter_handsfree_h0_and_linux_uds_note():
    for mod in (v4_forge, tools_registry, execution_engine, apps_forge, preferences_store, covers):
        assert mod.HANDSFREE_LEVEL == "H0"
    assert "AF_UNIX" in (CONFIG_DIR / "apps.yaml").read_text("utf-8")


def test_a2ui_covers_rejects_plurals_and_closed_compounds():
    for text in ("7-day streaks", "lastchance", "limitedtime"):
        with pytest.raises(covers.CoverError):
            covers.scan({"label": text})
