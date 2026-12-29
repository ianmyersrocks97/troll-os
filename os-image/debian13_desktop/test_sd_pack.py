"""Exercise precisely the same offline package checks used by build.py."""
import json
import os
from pathlib import Path
import sys
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import payload_packager as pack
import image_audit as audit


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    pin = json.loads((pack.SCAFFOLD.parent / "pins.yaml").read_bytes())["sd_linux"]
    assert set(pin["files"]) >= {"sd-cli", "libstable-diffusion.so", "libggml-vulkan.so", "stable-diffusion.cpp.txt"}
    assert all(name.endswith((".txt", ".so", ".so.1")) or name == "sd-cli" for name in pin["files"])
    archive = tmp_path / pin["archive"]
    with zipfile.ZipFile(archive, "w") as out:
        for name in [*pin["files"], "sd-server", "start-server.sh"]:
            out.writestr(name, name.encode())
    pin.update(files={name: pack.sha256_bytes(name.encode()) for name in pin["files"]},
               bytes=archive.stat().st_size, sha256=pack.sha256_bytes(archive.read_bytes()))
    (tmp_path / "pins.yaml").write_text(json.dumps({"sd_linux": pin}))
    monkeypatch.setattr(pack, "SCAFFOLD", tmp_path / "scaffold")
    return archive


def test_only_cli_notices_and_libraries(bundle):
    files = pack.sd_assets(bundle.parent)
    engine, = pack.checked_sd(files)
    assert files[engine["executable"]] == b"sd-cli" and files[engine["notice"]] == b"stable-diffusion.cpp.txt"
    assert pack.mode_for(engine["executable"]) == 0o755
    assert not any("server" in name for name in files)
    for key in files:
        with pytest.raises(ValueError):
            pack.checked_sd({**files, key: b"tampered"})
    with pytest.raises(ValueError):
        pack.checked_sd({**files, pack.SD_DIR + "sd-server": b"no"})


def test_missing_or_altered_archive_fails(bundle):
    bundle.write_bytes(bytes(bundle.stat().st_size))
    with pytest.raises(ValueError):
        pack.sd_assets(bundle.parent)
    with pytest.raises(ValueError):
        pack.checked_sd({}, required=True)
    assert pack.checked_sd({}) == []


@pytest.mark.skipif(not os.getenv("HX_SD_CACHE"), reason="requires the pinned archive")
def test_actual_cli_bundle():
    files = pack.sd_assets(os.environ["HX_SD_CACHE"])
    assert pack.checked_sd(files, required=True)
    stats = {}
    hits, secrets, _ = audit.audit_files(files, stats=stats)
    assert not hits and not secrets
    assert stats["sd_vocab_match"]["sha256"] == audit.SD_VOCAB_SHA



def test_exact_vocabulary_collision_only(monkeypatch):
    name = pack.SD_DIR + "libstable-diffusion.so"
    sample = b'"signale":129574,"\xe2\x96\x81mellow":129575,"\xe8\x87\xb4\xe5\x8a\x9b":129576, AGPL'
    offset = sample.index(b"mellow")
    monkeypatch.setattr(audit, "SD_VOCAB_SHA", pack.sha256_bytes(sample))
    monkeypatch.setattr(audit, "SD_VOCAB_OFFSET", offset)
    assert audit.scan_chunked(name, sample)[0][0]["match"] == "mellow"
    stats = {}
    assert [x["match"] for x in audit.scan_chunked(name, sample, stats=stats)[0]] == ["AGPL"]
    assert stats["sd_vocab_match"]["offset"] == offset
    assert not audit.sd_vocab_match(name, sample + b"x", offset, "mellow")
    assert not audit.sd_vocab_match("other", sample, offset, "mellow")
    assert not audit.sd_vocab_match(name, sample, offset + 1, "mellow")
