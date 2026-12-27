"""Extra admission for the standalone image's optional resource sampler.

The OS supplies Python, its loader and its root-owned compiled caches. Verify
every package source and native extension from the separately selected Debian
closure before using the sampler, including if another system module imported it.
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import sys

_ROOT = Path("/")
_BASE = "usr/lib/python3/dist-packages/psutil"
_RECEIPT = "usr/share/hexgenie/local-tools.lock"
_LOCK = b"ec04184e932c305138d83e20acff0373ae639ca8df5ae4a309e30d5f9426dc1b\n"
_SHA = "08bde8f61be0cdca08de8f7fc8855eb5973030c6bc87af608b01149f331f3bca"
_ERROR = "The verified Debian resource sampler is unavailable."


def _check(condition):
    if not condition:
        raise ImportError(_ERROR)


def _trusted(path, kind):
    info = path.lstat()
    _check(info.st_uid == 0 and not info.st_mode & 0o022 and kind(info.st_mode))
    return info


def _entries(folder, limit):
    with os.scandir(folder) as rows:
        for i, entry in enumerate(rows):
            _check(i < limit)
            yield Path(entry.path)


def _verify():
    base = _ROOT / _BASE
    receipt = _ROOT / _RECEIPT
    for path in (_ROOT, _ROOT / "usr", _ROOT / "usr/share", receipt.parent, _ROOT / "usr/lib",
                 _ROOT / "usr/lib/python3", base.parent, base, base / "tests"):
        _trusted(path, stat.S_ISDIR)
    _check(_trusted(receipt, stat.S_ISREG).st_size == len(_LOCK) and receipt.read_bytes() == _LOCK)
    files = {}
    for folder in (base, base / "tests"):
        for path in _entries(folder, 32):
            if path == base / "tests":
                continue
            if path.name == "__pycache__":
                _trusted(path, stat.S_ISDIR)
                for cached in _entries(path, 84):
                    _check(_trusted(cached, stat.S_ISREG).st_size <= 512 * 1024)
                    match = re.fullmatch(r"([A-Za-z_][A-Za-z_0-9]*)\.cpython-313(?:\.opt-[12])?\.pyc", cached.name)
                    _check(match and _trusted(folder / (match[1] + ".py"), stat.S_ISREG))
                continue
            _check(_trusted(path, stat.S_ISREG).st_size <= 88895)
            files[path.relative_to(_ROOT).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest = {"files": files, "dirs": [_BASE + "/tests"], "links": {}}
    encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    _check(len(files) == 30 and hashlib.sha256(encoded).hexdigest() == _SHA)
    return files


def admitted_psutil():
    """Regular desktop installs retain normal psutil import semantics."""
    if sys.platform != "linux" or not (os.path.lexists(_ROOT / _RECEIPT) or
                                      os.path.lexists(_ROOT / "usr/lib/hexgenie/scaffold")):
        return importlib.import_module("psutil")
    try:
        files = _verify()
        spec = importlib.util.find_spec("psutil")
        base = _ROOT / _BASE
        _check(spec and spec.origin == str(base / "__init__.py")
               and list(spec.submodule_search_locations or []) == [str(base)])
        module = importlib.import_module("psutil")
        _check(module.__version__ == "7.0.0" and list(module.__path__) == [str(base)])
        for name, sub in tuple(sys.modules.items()):
            if (name == "psutil" or name.startswith("psutil.")) and sub is not None:
                _check(Path(sub.__file__).relative_to(_ROOT).as_posix() in files)
        return module
    except (OSError, AttributeError, TypeError, ValueError) as exc:
        raise ImportError(_ERROR) from exc
