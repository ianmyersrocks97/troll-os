"""Synthetic package data only. No packages installed, processes sampled, or psutil code executed."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import stat
import sys
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from scaffold.capabilities import system_psutil as gate


@pytest.fixture
def install(tmp_path, monkeypatch):
    root = tmp_path / "system"
    base = root / gate._BASE
    receipt = root / gate._RECEIPT
    (base / "tests").mkdir(parents=True)
    receipt.parent.mkdir(parents=True)
    receipt.write_bytes(gate._LOCK)
    digests = {}
    for path in [base / "__init__.py", base / "_sample.abi3.so",
                 *(base / "tests" / f"test_{i}.py" for i in range(28))]:
        path.write_bytes(b"unit")
        digests[path.relative_to(root).as_posix()] = hashlib.sha256(b"unit").hexdigest()
    manifest = {"files": digests, "dirs": [gate._BASE + "/tests"], "links": {}}
    digest = hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    monkeypatch.setattr(gate, "_ROOT", root)
    monkeypatch.setattr(gate, "_SHA", digest)
    original = Path.lstat
    altered = {}

    def lstat(path):
        info = original(path)
        if not path.is_relative_to(root):
            return info
        row = SimpleNamespace(st_uid=0, st_mode=info.st_mode & ~0o022, st_size=info.st_size)
        vars(row).update(altered.get(path, {}))
        return row

    monkeypatch.setattr(Path, "lstat", lstat)
    spec = SimpleNamespace(origin=str(base / "__init__.py"), submodule_search_locations=[str(base)])
    sample = SimpleNamespace(__file__=spec.origin, __path__=[str(base)], __version__="7.0.0")
    called = []
    monkeypatch.setattr(gate, "importlib", SimpleNamespace(util=SimpleNamespace(find_spec=lambda _: spec),
                                                           import_module=lambda name: called.append(name) or sample))
    monkeypatch.setattr(gate, "sys", SimpleNamespace(platform="linux", modules={"psutil": sample}))
    assert gate.admitted_psutil() is sample and called == ["psutil"]
    called.clear()
    return SimpleNamespace(base=base, receipt=receipt, spec=spec, called=called, altered=altered, sample=sample)


@pytest.mark.parametrize("case", ["extra", "source", "native", "parent", "owner", "import", "receipt", "cache"])
def test_sampler_checks_every_file_and_location_before_use(install, case):
    s = install
    if case == "extra":
        (s.base / "new.py").write_bytes(b"unit")
    elif case == "source":
        (s.base / "__init__.py").write_bytes(b"edit")
    elif case == "native":
        (s.base / "_sample.abi3.so").write_bytes(b"edit")
    elif case == "parent":
        s.altered[s.base.parent] = {"st_mode": stat.S_IFDIR | 0o775}
    elif case == "owner":
        s.altered[s.base / "__init__.py"] = {"st_uid": 1000}
    elif case == "import":
        s.spec.origin = "other.py"
    elif case == "receipt":
        s.receipt.write_bytes(b"x" * len(gate._LOCK))
    elif case == "cache":
        (s.base / "__pycache__").mkdir()
        (s.base / "__pycache__" / "other.pyc").write_bytes(b"unrecognized")
    with pytest.raises(ImportError):
        gate.admitted_psutil()
    assert not s.called


def test_sampler_rejects_mixed_import_and_preserves_desktop_behavior(install):
    gate.sys.modules["psutil.other"] = SimpleNamespace(__file__="other.py")
    with pytest.raises(ImportError):
        gate.admitted_psutil()
    gate.sys.platform = "win32"
    assert gate.admitted_psutil() is install.sample
