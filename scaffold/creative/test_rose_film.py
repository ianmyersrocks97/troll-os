"""STOP must interrupt either the video input pipe or its output check."""
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

from scaffold.capabilities import process_lease
from scaffold.capabilities.buildkit import offline_env
from scaffold.creative import rose_studio as studio


def test_cancel_reaps_encoder_with_a_full_input_pipe(tmp_path, monkeypatch):
    real = process_lease.launch
    children = []
    pending = threading.Event()
    caller = threading.get_ident()

    @contextmanager
    def recording(*args, **kwargs):
        with real(*args, **kwargs) as child:
            children.append(child)
            yield child

    def frames():
        pending.set()
        yield bytes(2 * 1024 * 1024)
        pytest.fail("The stalled encoder must not receive another frame")

    polls = []

    def stop():
        assert threading.get_ident() == caller
        if pending.is_set():
            polls.append(time.monotonic())
        return len(polls) >= 3

    monkeypatch.setattr(process_lease, "launch", recording)
    command = [sys.executable, "-ISB", "-c", "import time; time.sleep(30)"]
    with pytest.raises(InterruptedError):
        studio._encode(command, tmp_path, offline_env(tmp_path), frames(), stop)
    assert len(children) == 1 and children[0].poll() is not None and children[0].stdin.closed
    assert polls[-1] - polls[0] < 5
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("scenario", ["stop", "truncated", "bad-metadata", "existing"])
def test_film_only_publishes_a_complete_verified_clip(tmp_path, monkeypatch, scenario):
    from scaffold.adapters_factory import media_paths

    monkeypatch.setenv("HIVE_FILM_TEST_SECRET", "not for children")
    monkeypatch.setattr(media_paths, "find_ffmpeg_binary", lambda name="ffmpeg": name)
    original = tmp_path / "bloom.mp4"
    if scenario == "existing":
        original.write_bytes(b"untouched")
    seen = []
    cancel = threading.Event()

    def encode(command, folder, env, frames, stop):
        assert folder.parent == tmp_path.resolve()
        assert env["HOME"] == env["TMPDIR"] == env["USERPROFILE"] == str(folder)
        assert "HIVE_FILM_TEST_SECRET" not in env
        assert Path(command[-1]) == folder / "bloom.mp4"
        Path(command[-1]).write_bytes(b"candidate")
        seen.append((folder, env))

    def probe(command, folder, env, timeout, *, check, **limits):
        assert (folder, env) == seen[0] and Path(command[-1]).read_bytes() == b"candidate"
        assert timeout > 0 and limits["max_processes"] == 4
        if scenario == "stop":
            cancel.set()
            assert check()
        count = 23 if scenario == "truncated" else 24
        info = {"streams": [{"width": 720, "height": 720, "nb_frames": str(count)}]}
        data = b"{" if scenario == "bad-metadata" else json.dumps(info).encode()
        return subprocess.CompletedProcess(command, 0, data, b"")

    monkeypatch.setattr(studio, "_encode", encode)
    monkeypatch.setattr(process_lease, "captured", probe)
    error = {"stop": InterruptedError, "existing": FileExistsError}.get(scenario, studio.ActionError)
    with pytest.raises(error):
        studio.film({"seconds": 1}, tmp_path, cancel.is_set)
    assert len(seen) == 1 and not seen[0][0].exists()
    if scenario == "existing":
        assert original.read_bytes() == b"untouched"
    else:
        assert not original.exists()


def test_real_rose_film_encodes_and_probes_under_the_job_root(tmp_path):
    from scaffold.adapters_factory.media_paths import find_ffmpeg_binary
    try:
        find_ffmpeg_binary()
        find_ffmpeg_binary("ffprobe")
    except FileNotFoundError:
        pytest.skip("The real video tools are absent")
    output = studio.film({"petal_color": "#F6CE40", "petal_count": 12, "seconds": 1}, tmp_path, lambda: False)
    assert output == tmp_path / "bloom.mp4" and output.read_bytes()[4:8] == b"ftyp"
    assert list(tmp_path.iterdir()) == [output]
