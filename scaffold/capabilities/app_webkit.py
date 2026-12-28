"""Private Debian 13 WebKit check for two HIVE-authored app templates only.

WebKit uses its normal 4.1 defaults inside the enforcing coordinator unit.
This is not a general renderer. No HTML, scripts, URLs or local input paths
enter the subprocess protocol. Only the fixed pages in app_web may run.
"""
from __future__ import annotations

import hashlib
import html
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

from . import app_gtk, app_web, permission_guard, process_lease
from .buildkit import isolated
from .core import Blocked
from .execution import cancelled, stopped

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_NEED = "Layout checks need the approved Debian 13 desktop runtime and isolated coordinator."
_LIB = app_gtk._USR / app_gtk._LIB
_WORKER = Path("/usr/lib/hexgenie/scaffold/capabilities/webkit_checks.py")
_LINKS = {
    "libwebkit2gtk-4.1.so.0": "libwebkit2gtk-4.1.so.0.21.10",
    "libjavascriptcoregtk-4.1.so.0": "libjavascriptcoregtk-4.1.so.0.10.14",
}
_PINS = {
    "libwebkit2gtk-4.1.so.0.21.10":
        (96302176, "e5145df62121ee186c4a9bdaebe2ebebb706d8ce400675b131449ecf8bd94889"),
    "libjavascriptcoregtk-4.1.so.0.10.14":
        (32417936, "e1a28c0edccdec2c964154f7cac85770d37fc4c45112bbf40b4de394f305bd96"),
    "girepository-1.0/WebKit2-4.1.typelib":
        (145520, "85dd1782f8199eb92ea4200ea4fcd1e9409ce53464c19eeeff7373f46f91fd1c"),
    "girepository-1.0/JavaScriptCore-4.1.typelib":
        (18720, "40edbb1fe71a964067e9bf607bace29c9ced456ac6c7c5dfb5c1c2de824b5428"),
    "webkit2gtk-4.1/WebKitWebProcess":
        (14408, "c39f4bd3efcef47e2b0f19911d44c3cbb97e75ebd237cbb26e6bdf607cc927c1"),
    "webkit2gtk-4.1/WebKitNetworkProcess":
        (14408, "c46b720e9f2c295dd96ae95fbbe299554f444c3d4ebd77d04e8a8349a0570091"),
}


_REAL_LINKS = {
    "libwebkit2gtk-4.1.so.0": "libwebkit2gtk-4.1.so.0.24.8",
    permission_guard._SONAME: permission_guard._REAL_IMAGE,
}
_REAL_PINS = {
    **permission_guard._REAL_PINS,
    "libwebkit2gtk-4.1.so.0.24.8":
        (97185552, "4b5048871bcb0502933257a42be22dc598db9a8a6f4358be7ce54a6d241d67af"),
    "girepository-1.0/WebKit2-4.1.typelib":
        (146320, "fed6386acc07c71d61f1e753ad0d2460ceaaa5022dcf863a963ca01b5c314246"),
    **{k: v for k, v in _PINS.items() if k.startswith("webkit2gtk-4.1/")},
}


def _confined():
    status = Path("/proc/self/status").read_text(encoding="ascii", errors="replace")
    return (sys.platform == "linux" and os.geteuid() != 0
            and Path("/proc/self/attr/current").read_text().strip() == "hexgenie-coordinator (enforce)"
            and re.search(r"(?m)^NoNewPrivs:\s+1$", status) is not None
            and re.search(r"(?m)^CapEff:\s+0+$", status) is not None
            and re.search(r"(?m)^Seccomp:\s+2$", status) is not None)


def _admit():
    if not _confined() or Path(__file__).parent / _WORKER.name != _WORKER:
        raise Blocked(_NEED)
    app_gtk._admit()
    for directory in (*_WORKER.parents, _LIB / "webkit2gtk-4.1"):
        app_gtk._owned(directory, stat.S_ISDIR)
    app_gtk._owned(_WORKER, stat.S_ISREG)
    real = os.readlink(_LIB / permission_guard._SONAME) == permission_guard._REAL_IMAGE
    links, pins = (_REAL_LINKS, _REAL_PINS) if real else (_LINKS, _PINS)
    for name, target in links.items():
        alias = _LIB / name
        info = alias.lstat()
        if not stat.S_ISLNK(info.st_mode) or info.st_uid != 0 or os.readlink(alias) != target:
            raise Blocked(_NEED)
    for name, (size, expected) in pins.items():
        path = _LIB / name
        info = app_gtk._owned(path, stat.S_ISREG)
        if info.st_size != size:
            raise Blocked(_NEED)
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            if not os.path.samestat(info, os.fstat(stream.fileno())):
                raise Blocked(_NEED)
            for block in iter(lambda: stream.read(1 << 20), b""):
                stopped(cancelled)
                digest.update(block)
        if digest.hexdigest() != expected:
            raise Blocked(_NEED)


def _spec(document, screens, style, cfg, data):
    if cfg is None:
        values = {key: [{k: row[k] for k in fields} for row in data[key]]
                  for key, fields in (("samples", ("class", "color")), ("test_swatches", ("color", "expected")))}
    else:
        tone = next(k for k, v in app_web.ACCENTS.items() if v == style["accent"])
        values = {"scale": cfg, "mockup": {"heading": html.unescape(style["heading"]),
                  "accent": tone, "card_width": style["width"]}}
    payload = dict(values=values, screens=screens, digest=hashlib.sha256(document.encode()).hexdigest())
    body = json.dumps(payload, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode()
    if len(body) > 24576:
        raise ValueError("Oversized offline layout request.")
    return body


def reconstruct(body):
    """Revalidate in the worker and generate the exact same content locally."""
    if not 0 < len(body) <= 24576:
        raise ValueError("Invalid layout request.")
    packet = json.loads(body)
    if not isinstance(packet, dict) or set(packet) != {"values", "digest", "screens"}:
        raise ValueError("Invalid layout request.")
    values = packet["values"]
    if isinstance(values, dict) and set(values) == {"scale", "mockup"}:
        scale = values["scale"]
        if not isinstance(scale, dict) or set(scale) != {"multiplier", "offset"}:
            raise ValueError("Invalid scale.")
        cfg = app_web.config({"template": "scale", **scale})
        page = app_web.utility_page(cfg, values["mockup"])
        cases = app_web.scale_cases(cfg)
    elif isinstance(values, dict) and set(values) == {"samples", "test_swatches"}:
        for name, fields in (("samples", {"class", "color"}), ("test_swatches", {"color", "expected"})):
            if any(not isinstance(row, dict) or set(row) != fields for row in values[name]):
                raise ValueError("Invalid samples.")
        page, cases, _ = app_web._classifier(values)
    else:
        raise ValueError("Unknown app template.")
    if hashlib.sha256(page.encode()).hexdigest() != packet["digest"]:
        raise ValueError("App content differs from template.")
    screens = app_web.items(packet["screens"], 1, 5)
    for pair in screens:
        w, h = app_web.items(pair, 2, 2)
        if (type(w) is not int or type(h) is not int or not 320 <= w <= 1440
                or not 610 <= h <= 1440 or screens.count(pair) != 1):
            raise ValueError("Invalid layout size.")
    return page, cases, screens


def _probe(folder, body):
    env = app_gtk._session(folder)
    env.update(XDG_DATA_HOME=str(folder), XDG_STATE_HOME=str(folder), JSC_useJIT="false",
               LIBGL_ALWAYS_SOFTWARE="1")
    with (folder / "config").open("x", encoding="ascii") as file:
        file.write("xwayland disable\n")
    stopped(cancelled)
    with process_lease.launch([app_gtk._USR / "bin/sway", "--config", folder / "config"],
                              folder, env, max_mib=512) as compositor:
        display = app_gtk._display(folder, compositor)
        result = isolated(["/usr/bin/python3.13", "-ISBu", _WORKER], folder,
                          {**env, "WAYLAND_DISPLAY": display}, timeout=100, data=body)
        stopped(cancelled)
        if compositor.poll() is not None or result.returncode == 69:
            raise Blocked(_NEED)
        if result.returncode or not 0 < len(result.stdout) <= 32768:
            raise ValueError("The isolated WebKit app check failed.")
        return json.loads(result.stdout)


def check_layout(root, document, screens, style, cfg, data):
    try:
        stopped(cancelled)
        _admit()
        body = _spec(document, screens, style, cfg, data)
        with tempfile.TemporaryDirectory(dir=root, prefix=".view-") as temp:
            folder = Path(temp)
            views = _probe(folder, body)
            if not isinstance(views, list) or len(views) != len(screens):
                raise ValueError("Missing WebKit results.")
            files = []
            for i, record in enumerate(views):
                stopped(cancelled)
                name = f"layout-{i}.png"
                if record["file"] != name:
                    raise ValueError("Unexpected WebKit output.")
                image = app_web.source(folder, name, (".png",), 4 << 20)
                files.append(app_web.emit(root, name, image.read_bytes()))
        return views, files
    except InterruptedError:
        raise
    except OSError:
        raise Blocked(_NEED) from None
