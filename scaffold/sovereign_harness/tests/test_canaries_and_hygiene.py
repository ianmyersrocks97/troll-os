"""Canary runner, telemetry summariser and repository hygiene tests."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from canaries.run_canaries import FixtureError, load_fixture as load_canary, main as canary_main
from observability.summarize_telemetry import summarize
from tests.conftest import FIXTURES, REPO_ROOT


# ------------------------------------------------------------------ canaries
def test_offline_canaries_all_pass(capsys, tmp_path):
    junit = tmp_path / "canaries.xml"
    assert canary_main(["--junit", str(junit)]) == 0
    out = capsys.readouterr().out
    assert "FAIL" not in out
    suite = ET.parse(junit).getroot()
    assert int(suite.get("tests")) == len(list(FIXTURES.glob("*.json")))
    assert suite.get("failures") == "0"


def test_canary_runner_runs_as_script_without_network():
    proc = subprocess.run([sys.executable, str(REPO_ROOT / "canaries" / "run_canaries.py")],
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_canary_detects_wrong_expectation(tmp_path):
    fx = json.loads((FIXTURES / "sticky_fallback_iterations_only.json").read_text("utf-8"))
    fx["expect"] = {"clean": True}
    (tmp_path / "bad.json").write_text(json.dumps(fx), encoding="utf-8")
    assert canary_main(["--fixtures", str(tmp_path)]) == 1


def test_canary_fixture_validation(tmp_path):
    bad = tmp_path / "x.json"
    bad.write_text(json.dumps({"name": "x", "request": {}, "expect": {}}), encoding="utf-8")
    with pytest.raises(FixtureError):
        load_canary(bad)


def test_live_mode_rejects_non_loopback():
    assert canary_main(["--live", "https://api.anthropic.com"]) == 2


# --------------------------------------------------------------- telemetry
def test_summarize_flags_swaps_and_billed_refusals():
    lines = [
        json.dumps({"gen_ai.request.model": "a", "gen_ai.response.model": "b",
                    "sovereign.findings": ["model_mismatch", "sticky_fallback"]}),
        json.dumps({"sovereign.findings": ["refusal", "billed_prestream_bio"]}),
        json.dumps({"sovereign.findings": []}),
        "not json",
    ]
    s = summarize(lines)
    assert s["records"] == 3 and s["invalid_lines"] == 1
    assert s["model_swaps"] == {"a -> b": 1}
    assert set(s["alerts"]) == {"model_mismatch", "sticky_fallback", "billed_prestream_bio"}


# ----------------------------------------------------------------- hygiene
TEXT_SUFFIXES = {".py", ".md", ".json", ".yaml", ".yml", ".sh", ".ps1", ".toml", ".txt", ""}
SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", "logs", "secrets",
             "reports", "models", ".ruff_cache"}
SECRET_PATTERNS = [re.compile(p) for p in (
    r"sk-ant-[A-Za-z0-9_-]{20,}", r"\bsk-[A-Za-z0-9]{32,}", r"AKIA[0-9A-Z]{16}",
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----", r"ghp_[A-Za-z0-9]{30,}")]


def repo_files():
    for path in REPO_ROOT.rglob("*"):
        if path.is_file() and not (set(path.relative_to(REPO_ROOT).parts) & SKIP_DIRS) \
                and path.suffix in TEXT_SUFFIXES:
            yield path


def test_all_files_under_500_lines():
    long = [str(p) for p in repo_files()
            if len(p.read_text(encoding="utf-8").splitlines()) >= 500]
    assert not long


def test_no_hardcoded_secrets():
    hits = [f"{p.name}: {pat.pattern}" for p in repo_files()
            for pat in SECRET_PATTERNS if pat.search(p.read_text(encoding="utf-8"))]
    assert not hits


def test_no_latest_image_tags_in_configs():
    pattern = re.compile(r"(image:\s*\S+:latest\b|[\w./-]+:latest\b)")
    offenders = [str(p) for p in repo_files()
                 if p.suffix in {".yaml", ".yml", ".json", ""} and pattern.search(
                     p.read_text(encoding="utf-8"))]
    assert not offenders


def test_published_ports_are_loopback_only():
    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    ports = re.findall(r'-\s*"([^"]+:\d+:\d+)"', compose)
    assert ports and all(p.startswith("127.0.0.1:") for p in ports)
    for line in (REPO_ROOT / "observability" / "otel-collector.yaml").read_text(
            encoding="utf-8").splitlines():
        if "endpoint:" in line and ":" in line.split("endpoint:")[1]:
            assert "127.0.0.1" in line, line


def test_gitignore_covers_secrets_and_caches():
    gi = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    for entry in ("secrets/", ".env", ".venv/", "__pycache__/", "logs/", "*.gguf"):
        assert entry in gi


def test_agents_md_contains_mandatory_rules():
    text = (REPO_ROOT / "agent" / "AGENTS.md").read_text(encoding="utf-8")
    for needle in ("--assume-unchanged", "--skip-worktree", "git revert --quit", "--no-verify",
                   "contradict", "audit trigger", "Never weaken tests"):
        assert needle.lower() in text.lower(), needle


def test_shell_scripts_use_lf_line_endings():
    for path in REPO_ROOT.rglob("*.sh"):
        assert b"\r\n" not in path.read_bytes(), path
    assert b"\r\n" not in (REPO_ROOT / "sandbox" / "shim" / "git").read_bytes()


def test_kitfile_and_launchers_bind_loopback_8081():
    for name in ("launch_llama_server.sh", "launch_llama_server.ps1"):
        text = (REPO_ROOT / "local-llm" / name).read_text(encoding="utf-8")
        assert "127.0.0.1" in text and "8081" in text and "0.0.0.0" not in text
    kit = (REPO_ROOT / "local-llm" / "Kitfile").read_text(encoding="utf-8")
    assert "manifestVersion" in kit and "model.gguf" in kit


def test_hive_launchers_refuse_without_explicit_flag():
    sh = (REPO_ROOT / "local-llm" / "launch_llama_server.sh").read_text(encoding="utf-8")
    ps = (REPO_ROOT / "local-llm" / "launch_llama_server.ps1").read_text(encoding="utf-8")
    for text in (sh, ps):
        assert "HIVE_ALLOW_ADHOC_MODEL_SERVER" in text
        assert text.index("HIVE_ALLOW_ADHOC_MODEL_SERVER") < text.index("--host")
    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert compose.count('profiles: ["adhoc-not-for-hive"]') == 2
