"""Offline development tools: executable exports, refusal, integrity and rollback."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scaffold.capabilities import buildkit, development as dev, execution, process_lease
from scaffold.capabilities.core import Blocked
from scaffold.capabilities.formula import Rule


TOOLS = {t.number: t for t in dev.TOOLS}


@pytest.mark.parametrize("n", sorted(TOOLS.keys() - {163, 164}))
def test_local_operations_read_back_and_detect_changes(tmp_path, n):
    tool = TOOLS[n]
    data = tool.example(tmp_path)
    result = tool.run(data, tmp_path)
    assert tool.verify(data, result, tmp_path)
    first = tmp_path / result["files"][0]
    first.write_bytes(first.read_bytes() + b"changed")
    assert not tool.verify(data, result, tmp_path)
    assert not list(tmp_path.glob(".office-*"))


@pytest.mark.parametrize("value", [
    "abs(x)", "x.real", "x[0]", "x ** 2", "(x for _ in x)", "2.25", "True", "1 if x else 0",
    "x if 0 < x < 10 else 0", "x if x == 3 else unknown", "x # hi\n    return x",
])
def test_formula_rejects_unsupported_operations(value):
    with pytest.raises(ValueError):
        Rule.build("calculate", value)


@pytest.mark.parametrize("source", [
    "def calc(x=1): return x", "@mark\ndef calc(x): return x", "async def calc(x): return x",
    "def calc(x): return x\nprint(17)", "def calc(x): return x; return 0", "def calc(x): pass",
    "def calc(x): return", "def calc(x): return x >> 8", "def calc(x): return 1000001 * x",
])
def test_formula_rejects_non_numeric_modules(source):
    with pytest.raises(ValueError):
        Rule(source)


def test_boundary_values_and_unmatched_inputs():
    rule = Rule.build("calc", "x * -5 if x < 0 else x // 2")
    assert rule.results([-1_000_000, -1, 0, 1_000_000]) == [5_000_000, 5, 0, 500_000]
    with pytest.raises(ValueError):
        rule.run(False)
    with pytest.raises(ValueError):
        rule.run(-1_000_001)
    with pytest.raises(ValueError):
        Rule.build("calc", "x*x*x").run(1_000_000)
    assert Rule.build("ratio", "1 // x").cases([{"x": 0, "expected": 0}])[0]["error"] == "ZeroDivisionError"


def test_release_is_reproducible_private_and_executable(tmp_path):
    tool = TOOLS[180]
    data = tool.example(tmp_path)
    data["tests"][0]["draft"] = "Only the submitted numbers may leave this job"
    result = tool.run(data, tmp_path)
    assert tool.verify(data, result, tmp_path)
    path = tmp_path / "package.zip"
    second = tmp_path / "other"
    second.mkdir()
    clean = tool.example(second)
    tool.run(clean, second)
    assert path.read_bytes() == (second / "package.zip").read_bytes()
    with ZipFile(path) as z:
        assert json.loads(z.read("tests.json")) == clean["tests"]
        assert set(z.namelist()) == {"main.py", "package/__init__.py", "package/rule.py", "tests.json", "README.txt"}
        for name in z.namelist():
            assert data["tests"][0]["draft"].encode() not in z.read(name)
            dest = tmp_path / name
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(z.read(name))
    for args, rc, needle in [
        (["-4"], 0, b"4"), (["12"], 0, b"25"), (["--check"], 0, b"3 tests passed"),
        (["--help"], 0, b"--check"), ([], 2, b"usage"), (["bad"], 2, b"invalid"),
        (["-1000001"], 2, b"between"), (["5", "--check"], 2, b"usage"),
    ]:
        child = buildkit.isolated([sys.executable, "-S", "-B", "main.py", *args], tmp_path,
                                  buildkit.offline_env(tmp_path))
        assert child.returncode == rc and needle in child.stdout + child.stderr
        assert b"Traceback" not in child.stderr
    # Even a matching transport digest does not make a substituted member valid.
    with ZipFile(path, "a") as z:
        z.writestr("other.py", b"pass")
    result["sha256"][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    assert not tool.verify(data, result, tmp_path)


@pytest.mark.parametrize("n", [161, 163, 164, 180])
def test_local_only_even_for_valid_inputs(tmp_path, n):
    tool = TOOLS[n]
    args = tool.example(tmp_path)
    before = set(tmp_path.iterdir())
    with pytest.raises(Blocked):
        tool.run({**args, "publish": True}, tmp_path)
    assert set(tmp_path.iterdir()) == before


def test_input_and_preexisting_output_preserved(tmp_path):
    tool = TOOLS[171]
    data = tool.example(tmp_path)
    source = (tmp_path / data["source"]).read_bytes()
    existing = tmp_path / "smoke.json"
    existing.write_bytes(b"keep")
    with pytest.raises((ValueError, FileExistsError)):
        tool.run(data, tmp_path)
    assert not (tmp_path / "package.zip").exists()
    assert (tmp_path / data["source"]).read_bytes() == source and existing.read_bytes() == b"keep"
    with pytest.raises(ValueError):
        tool.run({"source": "../other.py", "inputs": [1]}, tmp_path)


@pytest.mark.parametrize("n", [163, 164, 171, 180])
def test_private_scratch_and_stop(tmp_path, monkeypatch, n):
    tool = TOOLS[n]
    data = tool.example(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    monkeypatch.setenv("HIVE_TEST_SECRET", "forbidden")
    monkeypatch.setenv("HTTP_PROXY", "http://unreachable.invalid")
    # No real compiler or Git is needed to test admission of the process lease.
    is_file = Path.is_file
    monkeypatch.setattr(Path, "is_file", lambda p: p.name in {"go", "go.exe", "git", "git.exe"} or is_file(p))
    observed = []

    def stop(command, directory, env, timeout, **kwargs):
        directory = Path(directory)
        observed.append(directory)
        assert directory.is_relative_to(tmp_path) and directory != tmp_path
        for key in ("HOME", "TMP", "TMPDIR", "TEMP", "USERPROFILE"):
            assert Path(env[key]).is_relative_to(tmp_path)
        assert "HIVE_TEST_SECRET" not in env and "HTTP_PROXY" not in env
        if n in (171, 180):
            assert json.loads(kwargs["data"]) == data["inputs"]
            assert json.dumps(data["inputs"]) not in command
        if n == 163:
            assert env["GOPROXY"] == "off" and env["GOTOOLCHAIN"] == "local"
        if n == 164:
            assert env["GIT_CONFIG_NOSYSTEM"] == "1" and env["GIT_ALLOW_PROTOCOL"] == ""
        raise InterruptedError

    monkeypatch.setattr(process_lease, "captured", stop)
    with pytest.raises(InterruptedError):
        execution.execute(tool, data, tmp_path)
    assert observed and not observed[0].exists()
    assert {p: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_build_timeout_is_not_an_input_error(tmp_path, monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(["unused"], 1)

    monkeypatch.setattr(process_lease, "captured", timeout)
    with pytest.raises(Blocked):
        buildkit.isolated(["unused"], tmp_path, {})
