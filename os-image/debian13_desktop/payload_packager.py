"""Stage the HexGenie payload into one deterministic tar + SHA-256 manifest (read-only on every source).

Layout inside the tar (extracted at / of ROOT_A by the offline builder):
  usr/lib/hexgenie/scaffold/...              unified Focus 1-5 scaffold/ (no caches)
  usr/lib/hexgenie/hive-ai/src/hive/...      read-only copy of D:/Repos/hive-ai/src/hive
  usr/lib/hexgenie/interface/genesis/HexGenieOS.html   flat desk page (served by the Coordinator)
  usr/lib/hexgenie/interface/genesis/HomeRoom.html     3D Home Room: the page the kiosk loads (pinned build)
  usr/lib/hexgenie/vendor/...                unzipped hash-pinned wheels (vendor-wheels.lock.json)
  <rootfs_overlay>/...                       etc/, usr/libexec/hexgenie/, boot/grub/grub.cfg

  python3 payload_packager.py [OUT.tar] [--include-test-overlay]   prints {tar_sha256, files, bytes, manifest_sha256}
"""
from __future__ import annotations

import io
import os
import subprocess
import json
import sys
import tarfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
from common import host_path, GENESIS_HTML, GUEST, HERE, HIVE_SRC, OVERLAY, ROOM_INSTALL, RUNTIME, SCAFFOLD, canonical, need, sha256_bytes

EPOCH = 1797292800  # 2026-12-16T00:00:00Z, same SOURCE_DATE_EPOCH as builder8
SKIP_DIRS = {"__pycache__", "node_modules", ".git", ".pytest_cache", ".mypy_cache"}
SKIP_SUFFIX = (".pyc", ".pyo")
EXEC_DIRS = ("usr/libexec/hexgenie/",)
REPO_FILES = ("tools/telemetry.py",)
# Proof-only guest scripts (entries(test=True)); the product payload never carries them.
PROOF_GUEST_FILES = ("focus6_journeys.py", "focus6_proof.py", "h1a_kiosk_gates.py")
VLOCK = Path(__file__).resolve().parent / "vendor-wheels.lock.json"


def walk(root: Path, prefix: str):
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if SKIP_DIRS.intersection(rel.parts) or p.suffix in SKIP_SUFFIX or not p.is_file() or p.is_symlink():
            continue
        yield prefix + rel.as_posix(), p.read_bytes()


def is_test(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    return name.startswith("test_") or name.endswith((".test.mjs", ".test.js", ".test.ts")) or "/tests/" in "/" + rel


def git(root: Path, *args) -> bytes:
    """git on root; a worktree's Windows 'gitdir: D:/...' pointer is mapped for WSL."""
    gd = root / ".git"
    env = None
    if gd.is_file():
        env = dict(os.environ, GIT_DIR=str(host_path(gd.read_text("utf-8").split("gitdir:", 1)[1].strip())))
    return subprocess.run(["git", "-c", "safe.directory=*", "-C", str(root), *args],
                          capture_output=True, check=True, env=env).stdout


def git_tree(root: Path, sub: str, prefix: str, drop=()):
    """Committed HEAD files only: untracked work of other agents never reaches the image."""
    out = git(root, "archive", "--format=tar", "HEAD", sub)
    with tarfile.open(fileobj=io.BytesIO(out)) as t:
        for m in sorted(t.getmembers(), key=lambda m: m.name):
            rel = m.name[len(sub) + 1:]
            if not m.isfile() or SKIP_DIRS.intersection(rel.split("/")) or rel.endswith(SKIP_SUFFIX) \
                    or is_test(rel) or rel.startswith(drop):
                continue
            yield prefix + rel, t.extractfile(m).read()


def git_head(root: Path) -> str:
    return git(root, "rev-parse", "HEAD").decode().strip()


def tree_provenance(root: Path, env=None) -> dict:
    """Which source built this payload: commit, whether the tree had uncommitted changes (and a hash of exactly
    those changes, untracked files included), the patch the operator says was carried in (HX_PATCH_FILE) and a
    free-text variant label (HX_VARIANT). Computed from the tree itself, never trusted from the label."""
    import hashlib
    env = os.environ if env is None else env
    status = git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all").decode("utf-8", "replace")
    rows = sorted(e for e in status.split("\0") if e)
    paths = sorted(e[3:] for e in rows)
    dirty = bool(rows)
    h = hashlib.sha256()
    h.update(git(root, "diff", "HEAD", "--binary"))
    for e in rows:
        if e.startswith("?? "):
            h.update(b"\0untracked:" + e[3:].encode() + b"\0")
            h.update((root / e[3:]).read_bytes())
    patch = env.get("HX_PATCH_FILE")
    return {"source_commit": git_head(root), "tree_dirty": dirty, "dirty_paths": paths[:80],
            "dirty_path_count": len(paths), "tree_diff_sha256": h.hexdigest() if dirty else None,
            "carried_patch_sha256": hashlib.sha256(Path(patch).read_bytes()).hexdigest() if patch else None,
            "variant": (env.get("HX_VARIANT") or "").strip() or None}


def room_pin(pin: Path) -> dict:
    """The pin written by `node build.mjs --spatial`, schema-checked so a damaged pin is a message, not a KeyError."""
    try:
        want = json.loads(pin.read_text("utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("Home Room pin missing or unreadable: %s (%s)" % (pin, type(exc).__name__)) from exc
    hexes = lambda v: isinstance(v, str) and len(v) == 64 and set(v) <= set("0123456789abcdef")  # noqa: E731
    need(isinstance(want, dict) and isinstance(want.get("file"), str) and type(want.get("bytes")) is int
         and hexes(want.get("sha256")) and isinstance(want.get("inputs"), dict) and want["inputs"]
         and all(hexes(v) for v in want["inputs"].values()),
         "malformed Home Room pin %s: rebuild with node build.mjs --spatial" % pin)
    return want


def room_blob_matches(blob: bytes, pin: Path) -> bytes:
    want = room_pin(pin)
    need(len(blob) == want["bytes"] and sha256_bytes(blob) == want["sha256"],
         "stale Home Room build: bytes differ from %s; rebuild with node build.mjs --spatial" % pin.name)
    return blob


def room_sources_match(pin: Path) -> None:
    """Refuse a build made from older sources (the WSL packager has no Node, so it cannot run --spatial --check):
    every input the pin records must hash the same, and no shape or recording may have been added."""
    root, inputs = pin.parent.parent, room_pin(pin)["inputs"]
    for name, sha in inputs.items():
        source = root / name
        need(source.is_file() and sha256_bytes(source.read_bytes().replace(b"\r\n", b"\n")) == sha,
             "stale Home Room build: source %s changed since the pin; rebuild with node build.mjs --spatial" % name)
    for folder in ("shapes", "recordings"):
        for source in (root / folder).glob("*.json"):
            need(folder + "/" + source.name in inputs,
                 "stale Home Room build: new source %s/%s; rebuild with node build.mjs --spatial" % (folder, source.name))


def room_html(path: Path | None = None, pin: Path | None = None) -> bytes:
    """The Home Room build, only if it matches the tracked pin (bytes and the sources it was built from)."""
    path, pin = Path(path or common.ROOM_HTML), Path(pin or common.ROOM_PIN)
    need(path.is_file() and pin.is_file(), "Home Room build or pin missing: run node build.mjs --spatial in scaffold/interface/genesis"
         " (CITY_ROOT=D:/hive-work/city-pin-b42edd3), or set HX_ROOM_HTML")
    room_sources_match(pin)
    return room_blob_matches(path.read_bytes(), pin)


def wheel_members(lock: dict, wheels: Path):
    for w in lock["wheels"]:
        blob = (wheels / w["filename"]).read_bytes()
        need(sha256_bytes(blob) == w["sha256"], "wheel drift " + w["filename"])
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            for info in sorted(z.infolist(), key=lambda i: i.filename):
                name = info.filename
                need(not name.startswith("/") and ".." not in name.split("/"), "unsafe wheel path " + name)
                # DBOS's pinned dependencies bundle their upstream test suites and native test
                # extensions. Keep runtime modules and all third-party metadata and notices.
                if name.startswith(("greenlet/tests/", "croniter/tests/", "sqlalchemy/testing/")):
                    continue
                if name.endswith("/") or ".data/scripts/" in name:
                    continue
                yield "usr/lib/hexgenie/vendor/" + name, z.read(info)


def entries(scaffold=SCAFFOLD, hive=HIVE_SRC, html=GENESIS_HTML, overlay=OVERLAY, wheels=RUNTIME / "wheels",
            vlock=VLOCK, test=False, room=None, room_pin=None):
    rows = {}

    def put(path, blob, source):
        need(path not in rows, "duplicate payload path " + path)
        rows[path] = (blob, source)
    # genesis/ is the client bundle: only the built HexGenieOS.html ships (below), not its vendored sources
    for path, blob in git_tree(scaffold.parent, "scaffold", "usr/lib/hexgenie/scaffold/", drop=("interface/genesis/", "launcher/")):
        put(path, blob, "scaffold")
    hive_repo = hive.parents[1]
    for path, blob in git_tree(hive_repo, hive.relative_to(hive_repo).as_posix(), "usr/lib/hexgenie/hive-ai/src/hive/"):
        put(path, blob, "hive-ai")
    put("usr/lib/hexgenie/interface/genesis/HexGenieOS.html", html.read_bytes(), "genesis")
    put(ROOM_INSTALL, room_html(room, room_pin), "genesis-room")
    for rel in REPO_FILES:  # scaffold/gateway/gwenv.py imports ROOT/tools/telemetry.py
        put("usr/lib/hexgenie/" + rel, (scaffold.parent / rel).read_bytes(), "repo")
    for path, blob in walk(overlay, ""):
        put(path, blob, "overlay")
    if test:  # three-boot proof harness; default (product) is test=False, proof builds opt in
        for path, blob in walk(HERE / "test_overlay", ""):
            put(path, blob, "test-overlay")
        for f in PROOF_GUEST_FILES:
            put("usr/libexec/hexgenie/test/" + f, (GUEST / f).read_bytes(), "test-overlay")
    if vlock and vlock.exists():
        for path, blob in wheel_members(json.loads(vlock.read_text("utf-8")), wheels):
            put(path, blob, "vendor")
    return rows


def mode_for(path: str) -> int:
    return 0o755 if path.startswith(EXEC_DIRS) or path.endswith(".sh") else 0o644


def write_tar(rows: dict, out: Path) -> dict:
    dirs = sorted({"/".join(p.split("/")[:i]) for p in rows for i in range(1, p.count("/") + 1)})
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for d in dirs:
            ti = tarfile.TarInfo(d)
            ti.type, ti.mode, ti.mtime = tarfile.DIRTYPE, 0o755, EPOCH
            tar.addfile(ti)
        for path in sorted(rows):
            blob = rows[path][0]
            ti = tarfile.TarInfo(path)
            ti.size, ti.mode, ti.mtime = len(blob), mode_for(path), EPOCH
            tar.addfile(ti, io.BytesIO(blob))
    data = buf.getvalue()
    out.write_bytes(data)
    manifest = {p: sha256_bytes(b) for p, (b, _s) in sorted(rows.items())}
    sources = {}
    for _p, (_b, s) in rows.items():
        sources[s] = sources.get(s, 0) + 1
    summary = dict(tar=str(out), tar_sha256=sha256_bytes(data), files=len(rows), bytes=len(data), sources=sources,
                   manifest_sha256=sha256_bytes(canonical(manifest)), room_html_sha256=manifest.get(ROOM_INSTALL),
                   source_commits={"unified-v3": git_head(SCAFFOLD.parent), "hive-ai": git_head(HIVE_SRC.parents[1])},
                   provenance=tree_provenance(SCAFFOLD.parent))
    out.with_suffix(".manifest.json").write_text(json.dumps(dict(summary=summary, files=manifest), indent=0,
                                                            sort_keys=True), encoding="utf-8")
    return summary


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--include-test-overlay"]
    target = Path(args[0]) if args else RUNTIME / "hexgenie-payload.tar"
    print(json.dumps(write_tar(entries(test="--include-test-overlay" in sys.argv[1:]), target)))
