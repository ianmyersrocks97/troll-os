"""Check the no-Git exporter against the actual Git client, in empty private folders."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from scaffold.capabilities import development, revision_bundle
from scaffold.capabilities.buildkit import isolated, offline_env

GIT = Path("C:/Program Files/Git/cmd/git.exe") if os.name == "nt" else Path("/usr/bin/git")


@pytest.mark.parametrize("before,after", [
    ("One line", "One line\n"),
    ("A draft.\n", "A draft.\nReviewed.\n"),
    ("\n\n", "Different\r\nUTF-8 \u03b1\u03b2 and \U0001f33a\r\n"),
    ("@@\n--- a/draft.txt\n+++ b/draft.txt\n", "literal\n+phrase\nno line end"),
    ("z" * 15, "a" * 16),
    ("a" * 2047, "z" * 2048),
    ("\u2600" * 200000, "ok\n" * 60000),
], ids=["new-line", "addition", "utf8-crlf", "markers", "one-byte-size", "two-byte-size", "large"])
@pytest.mark.skipif(not GIT.is_file(), reason="Git interoperability uses the installed host client")
def test_real_git_verifies_both_refs_and_applies_exported_patch(tmp_path, before, after):
    bundle, patch, meta = revision_bundle.export(before, after)
    empty = tmp_path / "empty"
    empty.mkdir()
    project = tmp_path / "job"
    project.mkdir()
    env = offline_env(tmp_path)
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
               GIT_ALLOW_PROTOCOL="", GIT_CEILING_DIRECTORIES=str(tmp_path), GIT_ATTR_NOSYSTEM="1")

    def git(*args):
        run = isolated([GIT, "-c", "core.hooksPath=" + str(empty), "-c", "core.autocrlf=false", *args],
                       project, env)
        assert run.returncode == 0, run.stderr[:256]
        return run.stdout

    (tmp_path / "history.bundle").write_bytes(bundle)
    (tmp_path / "changes.diff").write_bytes(patch)
    git("init", "--object-format=sha1", "--template=" + str(empty), "-b", "main")
    git("bundle", "verify", "../history.bundle")
    refs = git("bundle", "unbundle", "../history.bundle").decode("ascii").splitlines()
    assert refs == [meta["base"] + " refs/heads/main", meta["head"] + " refs/heads/revision"]
    git("fsck", "--strict", "--no-reflogs", meta["head"])
    assert git("show", meta["head"] + "^:draft.txt") == before.encode()
    assert git("show", meta["base"] + ":draft.txt") == before.encode()
    assert git("show", meta["head"] + ":draft.txt") == after.encode()
    (project / "draft.txt").write_bytes(before.encode())
    git("apply", "--whitespace=nowarn", "../changes.diff")
    assert (project / "draft.txt").read_bytes() == after.encode()


@pytest.mark.parametrize("change", ["changes.bundle", "changes.diff", "history.json"])
def test_bundle_rechecked_at_delivery(tmp_path, monkeypatch, change):
    monkeypatch.setattr(development, "_portable_history", lambda: True)
    tool = next(t for t in development.TOOLS if t.number == 164)
    data = tool.example(tmp_path)
    result = tool.run(data, tmp_path)
    assert tool.verify(data, result, tmp_path)
    path = tmp_path / change
    if change == "history.json":
        doc = json.loads(path.read_bytes())
        doc["timestamp"] += 1
        path.write_text(json.dumps(doc), encoding="utf-8")
    else:
        content = path.read_bytes()
        path.write_bytes(content[:-1] + bytes([content[-1] ^ 1]))
    assert not tool.verify(data, result, tmp_path)


@pytest.mark.parametrize("after", ["", "Same", "a\0b", "a" * 200001], ids=["empty", "same", "binary", "large"])
def test_reject_invalid_revision(after):
    with pytest.raises(ValueError):
        revision_bundle.export("Same", after)


def test_stop_removes_partial_outputs(tmp_path, monkeypatch):
    monkeypatch.setattr(development, "_portable_history", lambda: True)
    tool = next(t for t in development.TOOLS if t.number == 164)
    data = tool.example(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    calls = iter((False, False, True))
    monkeypatch.setattr(revision_bundle, "cancelled", lambda: next(calls))
    with pytest.raises(InterruptedError):
        tool.run(data, tmp_path)
    assert {p: p.read_bytes() for p in tmp_path.iterdir()} == before
