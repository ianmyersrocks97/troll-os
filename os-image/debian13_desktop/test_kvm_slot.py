"""KVM evidence preflight on synthetic scratch paths only. Never launch a guest."""
from pathlib import Path
import json
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
import kvm_runner as kvm
import trixie_pins as pins


@pytest.fixture
def image(tmp_path, monkeypatch):
    shared = (tmp_path / "stock", tmp_path / "runtime")
    isolated = (tmp_path / "work", shared[1] / "proofs" / "proof-1")
    for path in (*shared, *isolated):
        path.mkdir(parents=True)
    monkeypatch.setattr(common, "build_paths", lambda slot: isolated if slot == "proof-1" else shared)
    monkeypatch.setattr(common, "RUNTIME", shared[1])
    monkeypatch.setattr(kvm, "guard", lambda: None)
    monkeypatch.setattr(kvm, "create_trial", lambda *_: pytest.fail("a trial was started"))
    monkeypatch.setattr(kvm, "firmware_files", lambda *_: pytest.fail("firmware was written"))
    monkeypatch.setattr(kvm, "run_qemu", lambda *_: pytest.fail("attempted to run a guest"))
    monkeypatch.setattr(pins, "check_lock", lambda obj: obj["lock_sha256"] in (pins.LOCAL_LOCK_SHA, pins.LOCAL_BASE_SHA))
    state = SimpleNamespace(shared=shared, isolated=isolated)

    def setup(local=True, slot="proof-1", built_local=True):
        monkeypatch.setenv("HX_BUILD_SLOT", slot)
        monkeypatch.setenv("HX_LOCAL_TOOLS", pins.LOCAL_TOOLS if local else "")
        monkeypatch.setattr(pins, "image_lock", lambda: {
            "lock_sha256": pins.LOCAL_LOCK_SHA if local else pins.LOCAL_BASE_SHA})
        state.work, state.reports = common.build_paths(slot)
        for module in (common, kvm):
            monkeypatch.setattr(module, "WORK", state.work)
            monkeypatch.setattr(module, "REPORTS", state.reports)
        state.target = state.reports / "focus6-kvm-evidence.json"
        monkeypatch.setattr(kvm, "EVIDENCE", state.target)
        for tag in ("RAW", "ART"):
            target = state.work / (tag + ".raw")
            target.write_bytes(b"dummy")
            monkeypatch.setattr(kvm, tag, target)
        build = {"pass": True, "raw": str(kvm.RAW), "raw_sha256": common.sha256_file(kvm.RAW),
                 "lock_sha256": pins.LOCAL_LOCK_SHA if built_local else pins.LOCAL_BASE_SHA}
        (state.work / "build-result.json").write_text(json.dumps(build))

    state.setup = setup
    return state


@pytest.mark.parametrize("local,slot,built_local", [(True, "", False), (False, "", True),
                                                  (True, "proof-1", False), (False, "proof-1", True)])
@pytest.mark.parametrize("firmware", ["bios", "uefi"])
def test_variant_and_stock_never_write_each_others_evidence(image, local, slot, built_local, firmware, monkeypatch):
    image.setup(local, slot, built_local)
    monkeypatch.setattr(kvm.sys, "argv", ["kvm_runner.py"] + (["--uefi"] if firmware == "uefi" else []))
    for folder in (image.shared[1], image.isolated[1]):
        for file in ("focus6-kvm-evidence.json", "focus19-uefi-kvm-evidence.json", "focus6-boot1-console.log"):
            (folder / file).write_bytes(b"keep")
    with pytest.raises(ValueError, match="HX_BUILD_SLOT|package lock differs"):
        kvm.main()
    for folder in (image.shared[1], image.isolated[1]):
        assert all(p.read_bytes() == b"keep" for p in folder.iterdir() if p.is_file())
    assert not any(p.is_dir() for p in image.work.iterdir())


@pytest.mark.parametrize("local", [True, False])
@pytest.mark.parametrize("location", ["evidence", "console", "work-console", "firmware", "receipt", "artifact"])
def test_symlink_refused_before_first_write(image, local, location, monkeypatch, tmp_path):
    image.setup(local, "proof-1" if local else "", local)
    monkeypatch.setattr(kvm.sys, "argv", ["kvm_runner.py", "--uefi"])
    target = {"evidence": image.reports / "focus19-uefi-kvm-evidence.json",
              "console": image.reports / "focus19-uefi-boot3-console.log",
              "work-console": image.work / "uefi-boot2-console.log",
              "firmware": image.work / "OVMF_VARS_4M.fd",
              "receipt": image.work / "build-result.json", "artifact": kvm.ART}[location]
    other = tmp_path / "outside"
    other.write_bytes(target.read_bytes() if target.exists() else b"keep")
    original = other.read_bytes()
    target.unlink(missing_ok=True)
    try:
        target.symlink_to(other)
    except OSError:
        pytest.skip("This test needs symlinks")
    with pytest.raises(ValueError, match="unsafe output|invalid build input"):
        kvm.main()
    assert other.read_bytes() == original and target.is_symlink()
    assert not any(p.is_dir() for p in image.work.iterdir())


@pytest.mark.parametrize("local,slot", [(True, "proof-1"), (False, "proof-1"), (False, "")])
def test_console_publication_uses_fresh_scratch_with_matching_build(image, local, slot, monkeypatch):
    image.setup(local, slot, local)
    build = kvm._check_trial_inputs(image.target, "focus6", "bios")
    assert build["lock_sha256"] == (pins.LOCAL_LOCK_SHA if local else pins.LOCAL_BASE_SHA)
    scratch = image.work / "private"
    scratch.mkdir()
    trial = scratch / "trial.qcow2"
    payload = b"synthetic console only\n\xff"

    def simulated(argv, serial, timeout):
        assert serial.parent == scratch and not serial.exists()
        serial.write_bytes(payload)
        return 1, "simulated", 0.0, payload.decode("utf-8", errors="replace")

    monkeypatch.setattr(kvm, "run_qemu", simulated)
    boots, markers = kvm.run_boots(trial, "focus6", False, "bios")
    assert len(boots) == 1 and markers == {1: None}
    assert boots[0]["console_sha256"] == common.sha256_bytes(payload)
    assert (image.work / "bios-boot1-console.log").read_bytes() == payload
    assert (image.reports / "focus6-boot1-console.log").read_bytes() == payload
    assert not image.target.exists()
