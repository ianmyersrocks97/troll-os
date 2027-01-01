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

import csv
import io
import os
import subprocess
import json
import re
import sys
import tarfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import check_build_slot, checked_output, write_output
import common
from common import host_path, GENESIS_HTML, GUEST, HERE, HIVE_SRC, OVERLAY, ROOM_INSTALL, REPORTS, RUNTIME, SCAFFOLD, canonical, need, sha256_bytes

EPOCH = 1797292800  # 2026-12-16T00:00:00Z, same SOURCE_DATE_EPOCH as builder8
SKIP_DIRS = {"__pycache__", "node_modules", ".git", ".pytest_cache", ".mypy_cache"}
SKIP_SUFFIX = (".pyc", ".pyo")
EXEC_DIRS = ("usr/libexec/hexgenie/",)
CATALOG = "catalog/HIVE_catalog_620_flagged_v2.csv"
SUPPLEMENT = "catalog/HIVE_catalog_supplement_621_720.csv"
CATALOG_IDS = {CATALOG: range(1, 621), SUPPLEMENT: range(621, 721)}
# Test drivers for one fixed Windows PC, with its paths and hashes inside. Nothing in the image runs them, and most are
# pinned by hash in the ledger, so they stay as they are and stay out.
HOST_ONLY = ("durable/regression_verifier.py", "durable/run_real_route.py", "durable/verified_city_route.py",
             "gateway/measure_s003.py", "runner/continuation.py", "runner/lanes.yaml", "runner/tool_primitives.py")
HIVE_HOST_ONLY = ("mom_capture_tools.py", "mom_work_tools.py")
# The files beside its code that HIVE needs to load, from its pinned commit. Its idle jobs ship switched off ("enabled": false).
# Without pyproject.toml it does not look in configs/. test_hive_files.py fails when its code names a file that is neither
# here nor left out for a reason.
HIVE_FILES = ("pyproject.toml", "configs/agent_context_policy.yaml", "configs/capability_types.json", "configs/idle_jobs.json",
              "configs/pantheon-verifiers.yaml", "configs/slots.yaml", "configs/theme-packs/greek.yaml", "configs/theme-packs/starship.yaml")
REPO_FILES = ("tools/telemetry.py", CATALOG, SUPPLEMENT)
CATALOG_COLUMNS = ("id", "capability", "level", "resource_tags", "family", "example_route", "input",
                   "output", "minimum_proof", "research_tracks", "review_flag")
# Proof-only guest scripts (entries(test=True)); the product payload never carries them.
PROOF_GUEST_FILES = ("focus6_journeys.py", "focus6_proof.py", "h1a_kiosk_gates.py")
VLOCK = Path(__file__).resolve().parent / "vendor-wheels.lock.json"
SCULTA_CLI = "usr/libexec/hexgenie/sculta"
SCULTA_PIN = "usr/lib/hexgenie/scaffold/creative/sculta/pins.yaml"
SCULTA_NOTICE = "usr/share/doc/hexgenie-sculta/copyright"
SD_DIR = "usr/libexec/hexgenie/sd/"
SD_DOC = "usr/share/doc/troll-sd/"
LLAMA_DIR = "usr/libexec/hexgenie/llama/"
CBM_CLI = "usr/libexec/hexgenie/codebase-memory-mcp"
CBM_PATHS = {
    "codebase-memory-mcp": CBM_CLI,
    "LICENSE": "usr/share/doc/codebase-memory-mcp/copyright",
    "THIRD_PARTY_NOTICES.md": "usr/share/doc/codebase-memory-mcp/THIRD_PARTY_NOTICES.md",
}


def cbm_pin():
    pin = json.loads((SCAFFOLD.parent / "pins.yaml").read_bytes())["codebase_memory"]
    need(pin["archive"] == "codebase-memory-mcp-linux-amd64-portable.tar.gz"
         and set(pin["files"]) == set(CBM_PATHS), "invalid Codebase Memory pin")
    return pin


def cbm_assets(cache):
    """Read only the pinned Linux CLI and both licence texts. Never run the installer."""
    pin = cbm_pin()
    path = Path(cache) / pin["archive"]
    need(path.is_file() and not path.is_symlink() and path.resolve() == path.absolute()
         and path.stat().st_size <= 96 << 20, "missing or invalid Codebase Memory archive in HX_CBM_CACHE")
    with path.open("rb") as src:
        raw = src.read((96 << 20) + 1)
    need(sha256_bytes(raw) == pin["sha256"], "Codebase Memory archive digest mismatch")
    assets = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        for member in tar:
            if member.name not in CBM_PATHS:
                continue
            target = CBM_PATHS[member.name]
            need(target not in assets and member.isfile() and 0 < member.size <= 400 << 20,
                 "invalid Codebase Memory archive member")
            assets[target] = tar.extractfile(member).read()
    checked_cbm(assets, required=True)
    return assets


def checked_cbm(files, *, required=False):
    if not required and not any(p in files for p in CBM_PATHS.values()):
        return []
    pin = cbm_pin()
    for name, dest in CBM_PATHS.items():
        need(dest in files and sha256_bytes(files[dest]) == pin["files"][name],
             "missing or altered Codebase Memory asset: " + dest)
    return [dict(name="codebase-memory-mcp", executable=CBM_CLI, version=pin["version"], license=pin["license"],
                 revision=pin["revision"], source=pin["url"], archive_sha256=pin["sha256"],
                 sha256=pin["files"]["codebase-memory-mcp"], notice=CBM_PATHS["LICENSE"],
                 third_party=CBM_PATHS["THIRD_PARTY_NOTICES.md"])]


def sd_paths(pin):
    return {name: (SD_DOC if name.endswith(".txt") else SD_DIR) + name for name in pin["files"]}


def sd_assets(cache):
    """Only the pinned offline CLI, its libraries and notices. Exclude server and launch scripts."""
    pin = json.loads((SCAFFOLD.parent / "pins.yaml").read_bytes())["sd_linux"]
    path = Path(cache) / pin["archive"]
    need(path.is_file() and not path.is_symlink() and path.stat().st_size == pin["bytes"], "invalid SD archive in HX_SD_CACHE")
    raw = path.read_bytes()
    need(sha256_bytes(raw) == pin["sha256"], "stable-diffusion.cpp archive digest mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        assets = {dst: archive.read(name) for name, dst in sd_paths(pin).items()}
    checked_sd(assets, required=True)
    return assets


def checked_sd(files, *, required=False):
    found = {name for name in files if name.startswith((SD_DIR, SD_DOC))}
    if not required and not found:
        return []
    pin = json.loads((SCAFFOLD.parent / "pins.yaml").read_bytes())["sd_linux"]
    paths = sd_paths(pin)
    need(found == set(paths.values()) and all(sha256_bytes(files[path]) == pin["files"][name] for name, path in paths.items()),
         "missing or altered stable-diffusion.cpp file")
    return [dict(name="stable-diffusion.cpp", executable=SD_DIR + "sd-cli", version=pin["version"], license=pin["license"],
                 revision=pin["version"], source=pin["url"], archive_sha256=pin["sha256"], sha256=pin["files"]["sd-cli"],
                 notice=SD_DOC + "stable-diffusion.cpp.txt")]


def llama_paths(pin):
    """{file in the archive: file in the image}. A library gets the short name the others look for."""
    return {name: "usr/share/doc/troll-llama/copyright" if name.endswith("/LICENSE") else
            LLAMA_DIR + re.sub(r"(\.so\.\d+)\.\d+\.\d+$", r"\1", name.rpartition("/")[2]) for name in pin["files"]}


def llama_assets(cache):
    """llama-server and its libraries from the pinned official archive. Nothing is run."""
    pin = json.loads((SCAFFOLD.parent / "pins.yaml").read_bytes())["llama_linux"]
    path, paths, assets = Path(cache) / pin["archive"], llama_paths(pin), {}
    need(path.is_file() and not path.is_symlink() and path.stat().st_size == pin["bytes"], "missing or invalid llama.cpp archive in HX_LLAMA_CACHE")
    raw = path.read_bytes()
    need(sha256_bytes(raw) == pin["sha256"], "llama.cpp archive digest mismatch")
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        for member in tar:
            if member.name in paths:
                need(member.isfile() and paths[member.name] not in assets, "invalid llama.cpp archive member")
                assets[paths[member.name]] = tar.extractfile(member).read()
    checked_llama(assets, required=True)
    return assets


def checked_llama(files, *, required=False):
    if not required and not any(p.startswith(LLAMA_DIR) for p in files):
        return []
    pin = json.loads((SCAFFOLD.parent / "pins.yaml").read_bytes())["llama_linux"]
    paths = llama_paths(pin)
    need({p for p in files if p.startswith(LLAMA_DIR)} == {p for p in paths.values() if p.startswith(LLAMA_DIR)}
         and all(dest in files and sha256_bytes(files[dest]) == pin["files"][name] for name, dest in paths.items()),
         "missing or altered llama.cpp file")
    return [dict(name="llama-server", executable=LLAMA_DIR + "llama-server", version=pin["version"], license=pin["license"],
                 revision=pin["revision"], source=pin["url"], archive_sha256=pin["sha256"],
                 sha256=sha256_bytes(files[LLAMA_DIR + "llama-server"]), notice="usr/share/doc/troll-llama/copyright")]


def sculta_notice(meta):
    return (f"Sculta {meta['version']} · https://github.com/wrong-nebula/sculta\n"
            "Copyright the Sculta contributors\n"
            f"License: {meta['license']}\n"
            "This program comes without warranty. See /usr/share/common-licenses/GPL-3 on this system.\n"
            "The unmodified CLI is a separate executable. No server or MCP service is included.\n"
            f"Corresponding source at revision {meta['revision']}\n{meta['source_url']}\n"
            f"SHA-256 {meta['source_sha256']}\n").encode("utf-8")


def sculta_assets(cache, raw_lock):
    """Offline, unmodified, standalone executable. Stage neither an installer nor a daemon."""
    sys.path.insert(0, str(SCAFFOLD.parent))
    try:
        from scaffold.creative.sculta.admission import bundle, lock
    finally:
        sys.path.pop(0)
    verified = bundle(Path(cache), "linux-x86_64", raw_lock)
    return {SCULTA_CLI: verified["sculta"], SCULTA_NOTICE: sculta_notice(lock(raw_lock))}


def checked_engines(files):
    return checked_sculta(files) + checked_cbm(files, required=bool(os.environ.get("HX_CBM_CACHE"))) \
        + checked_sd(files, required=bool(os.environ.get("HX_SD_CACHE"))) \
        + checked_llama(files, required=bool(os.environ.get("HX_LLAMA_CACHE")))


def checked_sculta(files):
    if SCULTA_CLI not in files and SCULTA_NOTICE not in files:
        need(not os.environ.get("HX_SCULTA_CACHE"), "requested Sculta missing from image")
        return []
    need(all(name in files for name in (SCULTA_CLI, SCULTA_NOTICE, SCULTA_PIN)),
         "incomplete Sculta executable, copyright or pin")
    sys.path.insert(0, str(SCAFFOLD.parent))
    try:
        from scaffold.creative.sculta.admission import lock
    finally:
        sys.path.pop(0)
    meta = lock(files[SCULTA_PIN])
    pin = meta["platforms"]["linux-x86_64"]
    need(sha256_bytes(files[SCULTA_CLI]) == pin["binary_sha256"]
         and files[SCULTA_NOTICE] == sculta_notice(meta), "Sculta binary or copyright mismatch")
    return [dict(name="sculta", version=meta["version"], license=meta["license"], executable=SCULTA_CLI,
                 sha256=pin["binary_sha256"], source=meta["source_url"], source_sha256=meta["source_sha256"],
                 notice=SCULTA_NOTICE, advisories=meta["advisories"])]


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
    # Exclude the bundled interface and launcher at source. The GLBs alone can
    # otherwise consume hundreds of MiB before the filters below see a member.
    excluded = [f":(exclude,literal){sub}/{d.rstrip('/')}" for d in drop if d.endswith("/")]
    out = git(root, "archive", "--format=tar", "HEAD", sub, *excluded)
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
                if name.startswith(("greenlet/tests/", "croniter/tests/", "sqlalchemy/testing/",
                                    "onnx/backend/test/", "shapely/tests/")) \
                        or name.startswith("networkx/") and "/tests/" in name:
                    continue
                if name.endswith("/") or ".data/scripts/" in name:
                    continue
                yield "usr/lib/hexgenie/vendor/" + name, z.read(info)


def runtime_catalog(source: bytes, ids: range = CATALOG_IDS[CATALOG]) -> bytes:
    """Runtime fields only. The authoring sheet's migration commentary stays with the sources."""
    reader = csv.DictReader(io.StringIO(source.decode("utf-8-sig"), newline=""))
    need(tuple(reader.fieldnames or ()) == CATALOG_COLUMNS + ("suggested_linux_or_open_route", "v2_change"),
         "unexpected capability catalog schema")
    rows = list(reader)
    need(len(rows) == len(ids) and {row["id"] for row in rows} == {f"HIVE-{i:03}" for i in ids}
         and all(None not in row and None not in row.values() for row in rows),
         f"expected {len(ids)} unique, complete capability catalog rows")
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=CATALOG_COLUMNS, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode("utf-8")


# These synthetic samples are optional, private verification inputs. Never
# package a recording supplied by a user, or add a sample to a product image.
_SPEECH_SAMPLES = {
    "Zira-2.wav": (114882, "2fe6aac490d167212b1446a2c181cf2e28afe23e96cc6349ba93685a9d38f86c"),
    "Zira-20.wav": (140452, "3cf8c991446c60bee64bac39f44082a44fff5b1c9d9e94616fc7002d41331955"),
    "Zira-25.wav": (73000, "6cbabe481acc98dd551d03eca96e60bf61428e99722831c3458ccf99ba09fef0"),
}


def speech_samples():
    directory = os.environ.get("HX_GUIDED_TEST_SAMPLES", "")
    if not directory:
        return
    import trixie_pins as pins
    check_build_slot()
    need(os.environ.get("HX_LOCAL_TOOLS") == pins.LOCAL_TOOLS, "speech probes require the private image")
    root = Path(directory)
    need(root.is_absolute() and root.is_relative_to(host_path("D:/")) and ".." not in root.parts
         and root.is_dir() and not root.is_symlink() and root.resolve() == root,
         "a private D: speech test folder is required")
    for name, (size, digest) in _SPEECH_SAMPLES.items():
        path = root / name
        need(not path.is_symlink() and path.is_file() and path.resolve() == path
             and path.stat().st_nlink == 1 and path.stat().st_size == size, "invalid speech test sample")
        with path.open("rb") as stream:
            data = stream.read(size + 1)
        need(len(data) == size and sha256_bytes(data) == digest, "speech test digest mismatch")
        yield "usr/libexec/hexgenie/test/" + name, data


DPKG_FILTER = "etc/dpkg/dpkg.cfg.d/hexgenie-excludes"
# The base image trims changelogs. The signed English pack's complete
# file list must survive installation for an unfiltered dpkg --verify.
SPEECH_DOC = b"path-include=/usr/share/doc/pocketsphinx-en-us/changelog.Debian.gz\n"


def image_overlay(overlay):
    local = os.environ.get("HX_LOCAL_TOOLS")
    if local:
        import trixie_pins as pins
        check_build_slot()
        need(local == pins.LOCAL_TOOLS, "unrecognized local tools variant")
        yield pins.LOCAL_RECEIPT, (pins.LOCAL_LOCK_SHA + "\n").encode("ascii"), "local-tools"
    found = False
    for path, blob in walk(overlay, ""):
        if local and path == DPKG_FILTER:
            need(blob.endswith(b"\n") and SPEECH_DOC not in blob, "unexpected dpkg file filter")
            blob += SPEECH_DOC
            found = True
        yield path, blob, "overlay"
    need(not local or found, "missing dpkg file filter for the private speech image")


def hive_files(hive=HIVE_SRC):
    """HIVE as the library it is in this image: its code and HIVE_FILES. No service runs it."""
    repo = hive.parents[1]
    yield from git_tree(repo, hive.relative_to(repo).as_posix(), "usr/lib/hexgenie/hive-ai/src/hive/", drop=HIVE_HOST_ONLY)
    for rel in HIVE_FILES:
        yield "usr/lib/hexgenie/hive-ai/" + rel, git(repo, "show", "HEAD:" + rel)


def entries(scaffold=SCAFFOLD, hive=HIVE_SRC, html=GENESIS_HTML, overlay=OVERLAY, wheels=RUNTIME / "wheels",
            vlock=VLOCK, test=False, room=None, room_pin=None):
    rows = {}

    def put(path, blob, source):
        need(path not in rows, "duplicate payload path " + path)
        rows[path] = (blob, source)
    # genesis/ is the client bundle: only the built HexGenieOS.html ships (below), not its vendored sources
    # desktop-companion/ and mobile-companion/ are host/mobile companion sources and stay out of the OS image
    for path, blob in git_tree(scaffold.parent, "scaffold", "usr/lib/hexgenie/scaffold/", drop=("interface/genesis/", "launcher/", "desktop-companion/", "mobile-companion/", *HOST_ONLY)):
        put(path, blob, "scaffold")
    for path, blob in hive_files(hive):
        put(path, blob, "hive-ai")
    put("usr/lib/hexgenie/interface/genesis/HexGenieOS.html", html.read_bytes(), "genesis")
    put(ROOM_INSTALL, room_html(room, room_pin), "genesis-room")
    for rel in REPO_FILES:  # scaffold/gateway/gwenv.py imports ROOT/tools/telemetry.py
        blob = git(scaffold.parent, "show", "HEAD:" + rel)
        put("usr/lib/hexgenie/" + rel, runtime_catalog(blob, CATALOG_IDS[rel]) if rel in CATALOG_IDS else blob, "repo")
    for path, blob, source in image_overlay(overlay):
        put(path, blob, source)
    if cache := os.environ.get("HX_SCULTA_CACHE"):
        for path, blob in sculta_assets(cache, rows[SCULTA_PIN][0]).items():
            put(path, blob, "sculta")
    if cache := os.environ.get("HX_CBM_CACHE"):
        for path, blob in cbm_assets(cache).items():
            put(path, blob, "codebase-memory-mcp")
    if cache := os.environ.get("HX_SD_CACHE"):
        for path, blob in sd_assets(cache).items():
            put(path, blob, "stable-diffusion.cpp")
    if cache := os.environ.get("HX_LLAMA_CACHE"):
        for path, blob in llama_assets(cache).items():
            put(path, blob, "llama.cpp")
    if test:  # three-boot proof harness; default (product) is test=False, proof builds opt in
        for path, blob in speech_samples():
            put(path, blob, "test-overlay")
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
    checked_output(out)
    companion = out.with_suffix(".manifest.json")
    checked_output(companion)
    need(companion != out, "payload and manifest outputs must be distinct")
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
    manifest = {p: sha256_bytes(b) for p, (b, _s) in sorted(rows.items())}
    sources = {}
    for _p, (_b, s) in rows.items():
        sources[s] = sources.get(s, 0) + 1
    summary = dict(tar=str(out), tar_sha256=sha256_bytes(data), files=len(rows), bytes=len(data), sources=sources,
                   manifest_sha256=sha256_bytes(canonical(manifest)), room_html_sha256=manifest.get(ROOM_INSTALL),
                   source_commits={"unified-v3": git_head(SCAFFOLD.parent), "hive-ai": git_head(HIVE_SRC.parents[1])},
                   provenance=tree_provenance(SCAFFOLD.parent))
    write_output(out, data)
    write_output(companion, json.dumps(dict(summary=summary, files=manifest), indent=0,
                                       sort_keys=True).encode("utf-8"))
    return summary


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--include-test-overlay"]
    target = Path(args[0]) if args else REPORTS / "hexgenie-payload.tar"
    checked_output(target)
    checked_output(target.with_suffix(".manifest.json"))
    if not args:
        need(REPORTS.is_dir() and REPORTS.resolve() == REPORTS,
             "build the fresh isolated slot first, or specify a separate output path for preflight")
    print(json.dumps(write_tar(entries(test="--include-test-overlay" in sys.argv[1:]), target)))
