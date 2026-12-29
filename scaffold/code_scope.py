"""Common source-snapshot policy for the native picker and isolated code reader.

Path and content filtering is a precaution, not a secret-discovery guarantee.
No imports of coordinator, models, user projects or third-party code here.
"""
from __future__ import annotations

from pathlib import PureWindowsPath
import re


MAX_FILES = 1000
MAX_BYTES = 8 << 20
MAX_FILE = 512 << 10
MAX_DEPTH = 20
_SUFFIXES = frozenset("""
    py pyi js jsx mjs cjs ts tsx mts cts vue svelte astro html htm css sass scss less
    c h cc hh cxx hxx cpp hpp inl m mm cs fs fsx vb java kt kts scala groovy dart swift
    rs go rb php lua pl pm r jl ex exs erl hrl hs ml mli clj cljs elm zig nim sol
    sql graphql gql proto sh bash zsh fish ps1 gd glsl vert frag hlsl wgsl
""".split())
_IGNORE = frozenset("""
    node_modules bower_components jspm_packages vendor vendors vendored third_party third-party
    thirdparty dependencies deps external venv env virtualenv site-packages pods __pycache__
    target build builds dist out bin obj coverage generated cache caches logs tmp temp
    config configs configuration settings secrets credentials private keys
""".split())
_SEGMENT = re.compile(r"[\w@+,()\[\] .-]{1,128}")
_PRIVATE = re.compile(r"(?:secret|credential|password|passwd|api[_-]?key|private[_-]?key|"
                      r"(?:^|[._-])(?:env|config|settings|token|tokens|auth|key|keys|id_rsa|id_ed25519)(?:[._-]|$))",
                      re.I)
_MARKER = re.compile(rb"""-----BEGIN[ ][A-Z ]*PRIVATE[ ]KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}|
    (?:gh[pousr]_|github_pat_|\bsk-|xox[baprs]-)[\w-]{16,}|
    ://[^\s/"'\x60?#@]{1,1024}@|
    (?:api[_-]?key|access[_-]?key|secret(?:[_-]?key)?|passwd|password|token|authorization|private[_-]?key)
    ["']?[ \t]{0,32}(?::[ \t]{0,32}[a-z_][\w.\[\]| \t]{0,63})?[:=]
    [ \t]{0,32}[rbuf]{0,2}["'\x60][^"'\x60\r\n]+""", re.I | re.X)


_MANIFESTS = frozenset("""
    pyproject.toml requirements.txt requirements.lock poetry.lock uv.lock pipfile pipfile.lock
    package.json package-lock.json pnpm-lock.yaml yarn.lock cargo.toml cargo.lock go.mod go.sum
    pom.xml build.gradle build.gradle.kts pubspec.yaml gemfile gemfile.lock cmakelists.txt
    dockerfile makefile manifest.json registry.json capabilities.json model_index.json
""".split())


def allowed_path(path: str, *, directory=False, technology=False) -> bool:
    """Use only literal relative path components, including inside archives."""
    if not isinstance(path, str) or not path or len(path) > 512:
        return False
    parts = path.split("/")
    if len(parts) > MAX_DEPTH:
        return False
    for name in parts:
        if (not _SEGMENT.fullmatch(name) or name.startswith((".", " ", "-")) or name.endswith((".", " "))
                or len(name.encode("utf-8")) > 255 or PureWindowsPath(name).is_reserved()
                or name.casefold() in _IGNORE or _PRIVATE.search(name)):
            return False
    if directory:
        return True
    filename = parts[-1].casefold()
    if technology and filename in _MANIFESTS:
        return True
    return ("." in filename and filename.rsplit(".", 1)[1] in _SUFFIXES
            and not filename.endswith((".min.js", ".min.css", ".bundle.js", ".generated.ts")))


def safe_source(data: bytes) -> bool:
    if not isinstance(data, bytes) or not 0 < len(data) <= MAX_FILE or b"\0" in data:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return not _MARKER.search(data)


def audit_metadata(path):
    """Narrow exceptions for explicitly attached project ZIPs. Never collect these from a folder."""
    if not allowed_path(path, directory=True):
        return False
    path = path.casefold()
    name = path.rsplit("/", 1)[-1]
    return (path.endswith((".dist-info/metadata", ".egg-info/pkg-info"))
            or name in {"hive_capabilities_501-550.md", "hive_capabilities_551-600.md",
                        "pins.yaml", "readme.md", "catalog.json"}
            or (name.endswith((".json", ".yaml", ".yml", ".csv"))
                and bool(re.search(r"(?:^|/)(?:receipts?|evidence|recipes?|catalogs?|snapshots|model-cache|models--[^/]+)/", path))))
