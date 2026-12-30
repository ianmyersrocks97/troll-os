"""Build and test the real-PC Troll OS disk in WSL. Only writes ordinary files under ~/hx-real-os.

  python3 build.py build [--proof]   # --proof adds a test login and self-report; never put that one on a PC
  python3 build.py build --owner   # private installable image with private speech and reranking, normal setup and no proof account
  python3 build.py boot              # put the proof image on a pretend NVMe drive, start it twice as a UEFI PC
  python3 build.py prove usb         # 500 GB USB drive, Windows drive first, locked files, wrong passphrase, slot A breaks
  python3 build.py prove power-cut   # power lost while storage is made and while the second slot is filled
  python3 build.py prove two-drives  # a Troll OS USB drive and a Troll OS NVMe drive in one PC, each started twice
  python3 build.py prove slots       # slot A is marked unusable; the power goes while B repairs it, and again before B is approved
  python3 build.py prove lanes [download]   # Trollie's pages, camera, models, apps, Offline Switch, drives; download adds OBS from Flathub
  python3 build.py prove welcome     # needs a real image (no --proof): nobody has an account, the welcome screens open
  python3 build.py prove account     # needs a real image: make an account on the welcome screens, restart, log in again

Every start uses a throwaway layer over the image, so the image itself never changes. The layer grows by about the size
of one system copy; the run stops by itself if D: falls under 5 GB.
"""
from __future__ import annotations

import gzip
import json
import lzma
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import disk_builder as disk
import kvm_runner
import licences
import payload_packager
import pins
import senses_files
from common import BUILDER8, RUNTIME, need, sha256_file

WORK = disk.WORK if os.environ.get("HX_LOCAL_TOOLS") else pins.WORK
RAW, PRIVATE = WORK / "troll-os.raw", WORK / "troll-os-private.raw"   # the second is made by --owner and never leaves this PC
ROOT_MIB, STATE_MIB = 30720, 20480
MODULES = Path("/home/hexgenie/hx-focus19-compiler/run-p8qdzskn")


def repo_index(lock, vol):
    want = {(p["name"], p["version"], p["sha256"]): p for p in lock["packages"]}
    blocks = {}
    texts = [lzma.decompress(b).decode() for b in (*pins.apt.verified_indexes()[3:], (pins.LISTS / "security-Packages.xz").read_bytes())]
    texts.append(gzip.decompress((RUNTIME / "nv-Packages.gz").read_bytes()).decode())
    for block in "\n\n".join(texts).split("\n\n"):
        f = dict(re.findall(r"(?m)^(Package|Version|SHA256): (.+)$", block))
        key = (f.get("Package"), f.get("Version"), f.get("SHA256"))
        if key in want and key not in blocks:
            blocks[key] = re.sub(r"(?m)^Filename: .*$", "Filename: debs/" + want[key]["url"].rsplit("/", 1)[1], block.strip())
    need(blocks.keys() == want.keys(), "package list incomplete")
    (vol / "Packages").write_text("\n\n".join(blocks.values()) + "\n", encoding="utf8")
    (vol / "names.txt").write_text("\n".join(p["name"] for p in lock["packages"]) + "\n")


def committed():
    """Only what is committed goes into an image. Returns the commit. Ignored files count too inside the image folders."""
    repo = HERE.parents[2]
    left = payload_packager.git(repo, "status", "--porcelain", "--untracked-files=all").decode()
    folders = [f.relative_to(repo).as_posix() for f in (HERE / "overlay", HERE / "proof", payload_packager.OVERLAY)]
    left += payload_packager.git(repo, "ls-files", "--others", "--ignored", "--exclude-standard", "--", *folders).decode()
    need(not left.strip(), "not committed, so nothing was built: " + left[:600])
    return payload_packager.git_head(repo)


def inputs(lock):
    """The files made elsewhere that go into the image or build it, each with its reviewed SHA-256 or commit."""
    files = {"vmlinuz": BUILDER8 / "vmlinuz", "root.cpio.gz": BUILDER8 / "root.cpio.gz", "modules.json": MODULES / "modules.json",
             "HexGenieOS.html": payload_packager.GENESIS_HTML}
    want = lock["inputs"]
    need(want.keys() == {*files, "hive-ai"}, "the list of build inputs is not the reviewed one")
    for name, path in files.items():
        need(path.is_file() and sha256_file(path) == want[name], "build input changed: " + name)
    need(payload_packager.git_head(payload_packager.HIVE_SRC.parents[1]) == want["hive-ai"], "build input changed: hive-ai")
    return files


def tree(root):
    def data(p):
        raw = p.read_bytes()
        return raw if p.suffix in (".png", ".jpg") else raw.replace(b"\r\n", b"\n")
    return {p.relative_to(root).as_posix(): (data(p), "real-os") for p in root.rglob("*") if p.is_file() and p.parent != HERE / "proof"}


def speech_packages(lock, proof, owner=False):
    """Extend only an explicit private build, with the already reviewed signed Debian closure."""
    from common import check_build_slot
    check_build_slot()
    need(proof != owner and WORK == disk.WORK and WORK != pins.WORK, "private speech requires an isolated --proof or --owner build")
    extras = Path(os.environ.get("HX_LOCAL_DEBS", ""))
    need(extras.is_relative_to("/mnt/d") and extras.resolve() == extras and extras != pins.CACHE,
         "keep the separate private speech archives on D:")
    apt = pins.apt
    rows = [p for p in apt.image_lock()["packages"] if p["name"] in apt.LOCAL_EXTRA]
    # GNOME already needs psutil. Reuse identical packages, never replace a host pin.
    present = {p["name"]: p["sha256"] for p in lock["packages"]}
    need({p["name"] for p in rows} == apt.LOCAL_EXTRA and
         all(p["sha256"] == present.get(p["name"], p["sha256"]) for p in rows), "speech archive conflict")
    return [p for p in rows if p["name"] not in present]


def private_reranker(proof, owner=False):
    """Never search host model caches or use the ordinary build directory."""
    source = os.environ.get("HX_PRIVATE_RERANK_DIR")
    if owner:
        need(not proof and source and not os.environ.get("HX_GUIDED_TEST_SAMPLES"),
             "--owner requires the private reranker, without proof or test samples")
    if source is None:
        return None
    from common import check_build_slot
    need((proof or owner) and os.environ.get("HX_LOCAL_TOOLS") == pins.apt.LOCAL_TOOLS
         and WORK == disk.WORK and WORK != pins.WORK, "private reranking requires an isolated speech --proof or --owner build")
    check_build_slot()
    directory = Path(source)
    need(directory.is_absolute() and directory.is_relative_to("/mnt/d") and directory.resolve() == directory
         and directory.is_dir(), "use a separate private reranker folder on D:")
    return directory


def stage_reranker(source, vol):
    # The destination, never a mutable external manifest, is checked against
    # the same four committed pins used by the guest. Stream the large file.
    sys.path.insert(0, str(HERE.parents[2]))
    try:
        from scaffold.gateway.local_reranker import FILES
    finally:
        sys.path.pop(0)
    target = vol / "private-reranker"
    target.mkdir()
    shutil.copyfile(HERE / "install_reranker.py", vol / "install_reranker.py")
    for name, (size, digest) in FILES.items():
        path = source / name
        need(not path.is_symlink() and path.is_file() and path.stat().st_size == size,
             "missing or invalid private reranker file: " + name)
        out = target / name
        shutil.copyfile(path, out)
        need(out.stat().st_size == size and sha256_file(out) == digest, "private reranker pin mismatch: " + name)


DECISIONS = HERE.parents[2] / "decisions"
YES = re.compile(r"I approve the model file with SHA-256 ([0-9a-f]{64}) for these private images: (owner|proof|owner, proof)\.")


def approved(digest, mode, folder=None):
    """Ian's own yes for exactly this model file in this kind of image: the sentence in YES, alone on a line of a decisions/OWNER_*.md.
    committed() makes sure that the file is part of the reviewed commit. Only Ian writes one."""
    for path in sorted((folder or DECISIONS).glob("OWNER_*.md")):
        for line in path.read_text("utf-8").splitlines():
            yes = YES.fullmatch(line.strip())
            if yes and yes[1] == digest and mode in yes[2].split(", "):
                return True
    return False


def private_whisper(proof, owner=False):
    """The folder with troll-listen, LICENSE and ggml-base.en.bin. Its files are checked against pins.yaml when they are staged.
    Optional: without it an owner image listens with the approved small.en pack. It needs a yes of its own."""
    source = os.environ.get("HX_WHISPER_DIR")
    if source is None:
        return None
    digest = json.loads((HERE.parents[2] / "pins.yaml").read_bytes())["whisper_linux"]["model"]["sha256"]
    need(proof != owner and approved(digest, "owner" if owner else "proof"),
         "Ian has not approved this Whisper model for this image (unset HX_WHISPER_DIR, or see os-image/debian13_desktop/whisper/README.md): " + digest)
    directory = Path(source)
    need((proof or owner) and os.environ.get("HX_LOCAL_TOOLS") == pins.apt.LOCAL_TOOLS, "Whisper goes only in a private --proof or --owner build")
    need(directory.is_relative_to("/mnt/d") and directory.resolve() == directory and directory.is_dir(), "use a separate Whisper folder on D:")
    return directory


def stage_whisper(source, vol):
    pin = json.loads((HERE.parents[2] / "pins.yaml").read_bytes())["whisper_linux"]
    target = vol / "private-whisper"
    target.mkdir()
    shutil.copyfile(HERE / "install_whisper.py", vol / "install_whisper.py")
    for name, digest in {**pin["files"], pin["model"]["file"]: pin["model"]["sha256"]}.items():
        need((source / name).is_file() and not (source / name).is_symlink(), "missing Whisper file: " + name)
        shutil.copyfile(source / name, target / name)
        need(sha256_file(target / name) == digest, "Whisper pin mismatch: " + name)


def stage_chat(vol):
    """Owner-approved private copy only. Import still uses the normal keeper."""
    need((vol / "owner").is_file() and not (vol / "proof").exists(), "private owner image required")
    pin = json.loads((HERE.parents[2] / "pins.yaml").read_bytes())["models"]["nanbeige"]
    source = Path("/mnt/c/hexGenieOS/models/Nanbeige4.3-3B-Q4_K_M.gguf")
    need(pin["status"] == "ADMITTED" and source.resolve() == source and source.is_file()
         and source.stat().st_size == pin["size_bytes"], "missing approved Nanbeige chat file")
    target = vol / source.name
    shutil.copyfile(source, target)
    need(sha256_file(target) == pin["sha256"], "private chat model pin mismatch")


def stage_dictation(vol):
    """The owner build always takes the one approved snapshot. Never search other caches."""
    need((vol / "owner").is_file() and not (vol / "proof").exists(), "private owner image required")
    sys.path.insert(0, str(HERE.parents[2]))
    try:
        from scaffold.voice import private_dictation as pack
    finally:
        sys.path.pop(0)
    model = Path("/mnt/d/hf-cache/hub/models--Systran--faster-whisper-small.en/snapshots/"
                 "d1d751a5f8271d482d14ca55d9e2deeebbae577f")
    cache = Path(os.environ.get("HX_DICTATION_CACHE", "/mnt/d/outputs/Troll-OS-2026-12-28/whisper-private"))
    for folder in (cache, model):
        need(folder.is_relative_to("/mnt/d") and folder.resolve() == folder and folder.is_dir(),
             "missing private English speech inputs on D")
    directory = vol / "dictation"
    directory.mkdir()
    for name, pin in {**pack.FILES, pack.WHEEL: pack.WHEEL_PIN}.items():
        source = (cache if name == pack.WHEEL else model) / name
        need(not source.is_symlink() and source.is_file() and source.stat().st_size == pin[0],
             "missing private English speech file: " + name)
        shutil.copyfile(source, directory / name)
        pack.checked(directory / name, pin)
    stage_kokoro(vol)
    shutil.copyfile(HERE / "install_dictation.py", vol / "install_dictation.py")


def stage_kokoro(vol):
    """Include the approved Heart pair on the private installable image only."""
    need((vol / "owner").is_file() and not (vol / "proof").exists(), "private owner image required")
    sys.path.insert(0, str(HERE.parents[2]))
    try:
        from scaffold.voice import kokoro_linux, private_dictation
    finally:
        sys.path.pop(0)
    source = Path(os.environ.get("HX_KOKORO_CACHE", "/mnt/d/outputs/Troll-OS-2026-12-28/kokoro-private"))
    need(source.is_relative_to("/mnt/d") and source.resolve() == source and source.is_dir(),
         "use the separate approved Kokoro pair on D")
    directory = vol / "kokoro"
    directory.mkdir()
    for name, pin in kokoro_linux.FILES.items():
        private_dictation.checked(source / name, pin)
        shutil.copyfile(source / name, directory / name)
        private_dictation.checked(directory / name, pin)


def models(owner, reranker, whisper):
    """{where: SHA-256} of every model file this image may hold. licences.py looks through the finished system for any other."""
    senses = json.loads((HERE / "senses/senses.lock.json").read_bytes())["files"]
    out = {senses_files.INTO + name: row["sha256"] for name, row in senses.items() if name.endswith(".task")}
    sys.path.insert(0, str(HERE.parents[2]))
    try:
        from scaffold.gateway import local_reranker
        from scaffold.voice import kokoro_linux, private_dictation
    finally:
        sys.path.pop(0)
    pinned = json.loads((HERE.parents[2] / "pins.yaml").read_bytes())
    packs = [(local_reranker.PACK, local_reranker.FILES)] if reranker is not None else []
    if owner:
        packs += [(private_dictation.PACK, private_dictation.FILES), (kokoro_linux.PACK, kokoro_linux.FILES)]
        out["usr/share/troll-os/private-chat/" + pinned["models"]["nanbeige"]["filename"]] = pinned["models"]["nanbeige"]["sha256"]
    for folder, files in packs:
        out.update({f"{folder.as_posix().lstrip('/')}/{name}": digest for name, (_, digest) in files.items()})
    if whisper is not None:
        model = pinned["whisper_linux"]["model"]
        out[f"usr/share/hexgenie/models/{model['name']}/{model['file']}"] = model["sha256"]
    return out


def build(proof, owner=False):
    need(owner or "HX_KOKORO_CACHE" not in os.environ, "Kokoro requires the private owner build")
    reranker = private_reranker(proof, owner)
    whisper = private_whisper(proof, owner)
    if owner:
        os.environ.setdefault("HX_SD_CACHE", "/mnt/d/outputs/Troll-OS-2026-12-28/sd-runtime")
        need(os.environ.get("HX_SD_CACHE"), "owner builds require the pinned picture runtime")
        need(os.environ.get("HX_SCULTA_CACHE") and os.environ.get("HX_MEDIAPIPE"),
             "owner builds require the CAD and hand tracking caches")
    need(os.environ.get("HX_CBM_CACHE"), "set HX_CBM_CACHE to the offline Codebase Memory release directory")
    need(os.environ.get("HX_LLAMA_CACHE"), "set HX_LLAMA_CACHE to the folder with the pinned llama.cpp Linux archive")
    disk.guard()
    lock = pins.load()
    private = os.environ.get("HX_LOCAL_TOOLS")
    extra = speech_packages(lock, proof, owner) if private else []
    pins.verify(lock)
    source, made_elsewhere = committed(), inputs(lock)
    if private:
        WORK.mkdir(exist_ok=False)
    vol = WORK / "vol"
    shutil.rmtree(vol, ignore_errors=True)
    (vol / "debs").mkdir(parents=True)
    for p in lock["packages"]:
        shutil.copyfile(pins.path_of(p), vol / "debs" / p["url"].rsplit("/", 1)[1])
    for p in extra:
        dest = vol / "debs" / pins.apt.deb_name(p)
        need(not dest.exists(), "duplicate local archive")
        shutil.copyfile(pins.apt.package_path(p), dest)
        need(sha256_file(dest) == p["sha256"], "speech archive changed: " + p["name"])
    repo_index({"packages": lock["packages"] + [dict(p, url=p["filename"]) for p in extra]}, vol)
    rows = payload_packager.entries()
    rows.update(tree(HERE / "overlay"))
    rows.update(senses_files.rows())
    rows.update({path: (text, "licences") for path, text in licences.rows(reranker is not None, owner).items()})
    shutil.copyfile(HERE / "licences.py", vol / "licences.py")
    (vol / "models.json").write_text(json.dumps(models(owner, reranker, whisper)))
    if owner:
        from hand_lab.bundle import assets
        from games.bundle import assets as game_assets
        client_tree = payload_packager.git(HERE.parents[2], "rev-parse", "HEAD:client").decode().strip()
        for path, data in game_assets(client_tree).items():
            need(path not in rows, "duplicate owner payload path " + path)
            rows[path] = (data, "owner-games")
        for path, data in assets(HERE.parents[2], Path(os.environ["HX_MEDIAPIPE"])).items():
            need(path not in rows, "duplicate owner payload path " + path)
            rows[path] = (data, "gesture-lab")
        (vol / "owner").touch()
        stage_dictation(vol)
        stage_chat(vol)
    if proof:
        rows.update(tree(HERE / "proof"))
        rows.update({path: (data, "speech-test") for path, data in payload_packager.speech_samples()})   # none, unless HX_GUIDED_TEST_SAMPLES says so
        (vol / "proof").touch()
    payload_packager.checked_engines({path: data for path, (data, _) in rows.items()})
    payload_packager.write_tar(rows, vol / "payload.tar")
    if reranker is not None:
        stage_reranker(reranker, vol)
    if whisper is not None:
        stage_whisper(whisper, vol)
    shutil.copyfile(BUILDER8 / "root.cpio.gz", vol / "root.cpio.gz")
    (vol / "sizes").write_text(f"{ROOT_MIB} {STATE_MIB}\n")
    (vol / "version").write_text(time.strftime("%Y%m%d%H%M", time.gmtime()))   # an update is only taken when this is higher
    (vol / "nvidia").mkdir()
    made = json.loads((MODULES / "modules.json").read_bytes())
    need(made["version"] == lock["nvidia"], "driver and libraries differ in version")
    for name, digest in made["files"].items():
        need(sha256_file(MODULES / name) == digest, "driver module changed: " + name)
        shutil.copyfile(MODULES / name, vol / "nvidia" / name)
    (vol / "nvidia/VERSION").write_text(made["version"])
    img = WORK / "payload.ext4"
    img.unlink(missing_ok=True)
    mib = int(sum(f.stat().st_size for f in vol.rglob("*") if f.is_file()) / disk.MIB * 1.12) + 64
    subprocess.run(["/usr/sbin/mkfs.ext4", "-q", "-F", "-d", str(vol), str(img), f"{mib}M"], check=True)
    initrd = WORK / "initrd"
    with initrd.open("wb") as out:
        out.write((BUILDER8 / "root.cpio.gz").read_bytes())
        out.write(b"\0" * (-out.tell() % 512))
        out.write(disk.newc([("hx-init", 0o100755, (HERE / "builder.sh").read_bytes().replace(b"\r\n", b"\n"))]))
    shutil.rmtree(vol)
    raw = PRIVATE if owner else RAW
    for old in (RAW, PRIVATE):
        old.unlink(missing_ok=True)
    with raw.open("wb") as f:
        f.truncate((2 * ROOT_MIB + STATE_MIB + 1040) * disk.MIB)
    serial = WORK / "build.log"
    rc, err, wall, log = disk.run_qemu(disk.qemu_base(serial, 8192) + [
        "-kernel", str(BUILDER8 / "vmlinuz"), "-initrd", str(initrd), "-append", "rdinit=/hx-init console=ttyS0,115200 panic=-1 loglevel=4",
        "-drive", f"file={raw},format=raw,if=virtio,cache=unsafe,discard=unmap",
        "-drive", f"file={img},format=raw,if=virtio,readonly=on"], serial, 5400)
    img.unlink(); initrd.unlink()
    res = disk.marker(log, "HX_BUILD:")
    ok = bool(res and res["pass"] and not res["not_installed"] and rc == 0)
    digest = sha256_file(raw) if ok and not proof else None  # what the installer asks for
    print(json.dumps(dict(ok=ok, image=raw.name, proof=proof, owner=owner, source=source, sha256=digest, wall=wall, result=res, fail=disk.marker(log, "HX_BUILD_FAIL:"), err=err,
                          disk_gb=round(raw.stat().st_blocks * 512 / 1e9, 1))))
    if not ok:
        print(log[-3000:])
    return 0 if ok else 1


def qmp(sock, *cmds, patience=15):
    s = socket.socket(socket.AF_UNIX); s.settimeout(patience); s.connect(str(sock)); f = s.makefile("rw")
    f.readline()
    for c in ({"execute": "qmp_capabilities"}, *cmds):
        f.write(json.dumps(c) + "\n"); f.flush(); f.readline()
    s.close()


def colours(ppm):
    """How many different colours a screenshot holds. A black or blank screen has one or two."""
    if not ppm.exists():
        return 0
    raw = ppm.read_bytes()[15:]
    return len({raw[i:i + 3] for i in range(0, len(raw) // 3 * 3, 3 * 7)})


def keys(line):
    """'meta_l+home a b' as QEMU key presses, in order."""
    return [{"execute": "send-key", "arguments": {"keys": [{"type": "qcode", "data": k} for k in chord.split("+")]}}
            for chord in line.split()]


def refused(row, codes, *words):
    """A refusal counts only when the try really started and ended with the refusal we expect. A time limit, a missing tool
    or a namespace that could not be entered is a failed check."""
    return isinstance(row, dict) and row.get("ran") is True and row.get("code") in codes and all(w in str(row.get("says")) for w in words)


def worked(row):
    return isinstance(row, dict) and row.get("ran") is True and row.get("code") == 0


def home_checks(d):
    """Trollie as the home screen, judged from one start's facts. A missing fact is a failure."""
    h = d.get("home") or {}
    uid, net, token = h.get("uid"), h.get("net") or {}, h.get("token") or {}
    trollie, settings, screen = "troll-home.desktop", "org.gnome.Settings.desktop", h.get("screen")

    def front(name, app):
        rows = [w for w in h.get(name) or [] if w.get("has-focus") and not w.get("is-hidden")]
        return bool(rows) and all(w.get("app-id") == app for w in rows)

    def full(name):
        return front(name, trollie) and bool(screen) and any(
            w.get("has-focus") and not w.get("is-hidden") and [w.get("width"), w.get("height")] == screen for w in h[name])

    def ask(name):
        return front(name, trollie) and all(w.get("title") == "Ask Trollie" for w in h[name] if w.get("has-focus"))

    procs, page = net.get("procs") or [], h.get("page") or {}
    opened, back = h.get("open") or {}, h.get("after_kill") or {}
    loop, look = h.get("crash_loop") or {}, h.get("look") or {}
    return {
        "trollie_full_screen": full("windows"),
        "trollie_is_the_person": bool(procs) and bool(uid) and all(p.get("uid") == uid for p in procs)
        and any("WebKitWebProces" in p.get("comm", "") for p in procs),
        "trollie_ready_from_core": page.get("room") == "true" and page.get("frames", 0) > 0
        and page.get("ok") is True and page.get("live") is True and str(page.get("uri")).endswith("/HomeRoom.html"),
        "trollie_has_no_network": bool(procs) and all(p.get("net") == ["lo"] for p in procs)
        and refused(net.get("web"), (6, 7), "Could") and val(d, "web") == [0, "200"]
        and refused(net.get("bus_inside"), (1,)) and worked(net.get("bus_outside")),
        "token_only_for_the_person": len(token.get("person") or {}) == 3 and all(worked(x) for x in token["person"].values())
        and no_way_in(token.get("other")) and token.get("named") == [f"user:{uid}:r--"],
        "app_opens_by_id": opened.get("listed") == [] and opened.get("reply") == {"ok": True}
        and front("windows_app", settings),
        "only_installed_apps_open": len(opened.get("refused") or []) == 4
        and all(r == {"ok": False, "error": "not_installed"} for r in opened["refused"]),
        "key_returns_to_trollie": full("windows_key"),
        "app_opens_from_trollies_menu": front("windows_menu", settings),
        "home_after_menu": full("windows_key2"),
        "ask_has_keyboard_focus": ask("windows_ask") and ask("windows_ask_again")
        and front("windows_menu_again", settings) and ask("windows_ask_from_app") and full("windows_after_ask"),
        "trollie_comes_back": bool(back.get("old")) and bool(back.get("new")) and back["old"] != back["new"]
        and back.get("live") is True and full("windows_back"),
        "crash_loop_leaves_desktop": loop.get("state") == "failed" and loop.get("notice") == "success"
        and bool(loop.get("shell")) and loop.get("shell") == h.get("shell") and loop.get("windows") == []
        and full("windows_again"),
        "message_goes_away_by_itself": (gone := h.get("notice_gone") or {}).get("state") == "inactive" and gone.get("result") == "success"
        and "could not open" in str(loop.get("messages")) and str(gone.get("messages")).startswith("(true")
        and "could not open" not in gone["messages"],
        "troll_os_look": look.get("name") == "Troll OS" and look.get("id") == "debian"
        and "troll-os/wallpaper.png" in str(look.get("wallpaper")) and look.get("idle") == "uint32 900"
        and look.get("lock") == "true",
    }


# the rows of 621 to 720 that cannot run in this image, and why
WAITING = {f"HIVE-{n}": "needs a model" for n in (*range(663, 671), *range(716, 721))}


def technology_ok(t):
    """Each report has all its 100 rows, and the word is found where it is and only there."""
    of = lambda k, what: ((t or {}).get(k) or {}).get(what)
    word = str(of("word", "says"))
    return of("installed", "rows") == of("project", "rows") == 100 and "1 matching lines in 2 selected files" in word \
        and "app.py:1" in word and "notes.py" not in word


def update_checks(proofs):
    """The update of 28 December, over every start that reported. What was saved in one start must be there in the next."""
    U = [(p or {}).get("update") or {} for p in proofs]
    every = lambda good: bool(U) and all(good(u) for u in U)
    ours = ("fontTools", "ml_dtypes", "networkx", "onnx", "cv2", "shapely", "google.protobuf", "typing_extensions")

    def libs(u):
        rows = u.get("libs") or {}
        return "numpy" in rows and all(str((rows.get(n) or ["", ""])[1]).startswith("/usr/lib/hexgenie/vendor/") for n in ours)

    def speech(u):
        record = u.get("speech") or {}
        pack = record.get("pack") or {}
        return (pack.get("ready") is True and pack.get("engine") in ("whisper-base.en", "debian-pocketsphinx-en-us")
                and all(record.get(key) is True for key in ("HIVE-334", "HIVE-408")))

    def hears(u, *when):
        """Two recordings became exactly their words, and the near miss was refused."""
        return all(sum(v is True for k, v in (u.get(w) or {}).items() if k.endswith("_right")) == 3 for w in when)

    def label(u):
        try:
            made = json.loads((u.get("ability") or {}).get("output", ""))
        except ValueError:
            return False
        return u["ability"].get("state") == "done" and made.get("text_fits") is True and made.get("clearance", 0) > 1.4

    def rows(u, when):
        """(how many runs are written down, the oldest one)"""
        code, text = u.get(when) or [None, ""]
        n, _, first = text.partition(" ")
        return (int(n), first) if code == 0 and n.isdigit() else (0, "")

    def flight():
        pairs = list(zip(U, U[1:]))
        return bool(pairs) and every(lambda u: rows(u, "flight_at_end")[0] > 0) and all(
            rows(b, "flight_at_start")[0] >= rows(a, "flight_at_end")[0] and rows(b, "flight_at_start")[1] == rows(a, "flight_at_end")[1]
            for a, b in pairs)

    tuning = lambda u: u.get("tuning") or {}
    shows = lambda u, page, *words: all(w.lower() in str(u.get(page)).lower() for w in words)  # headings are drawn in capitals
    look = "look for new models"
    lens = ((U[0].get("door") or {}).get("camera") or {}) if U else {}
    camera = {k: lens.get(k) for k in ("before", "used", "still")}
    return {
        "new_libraries_in_the_core": every(libs),
        **({"offline_voice_in_the_core": every(speech), "she_hears_recordings": len(U) > 1 and every(lambda u: hears(u, "hears", "hears_later"))
            and all(hears(u, "hears_restarted") for u in U[1:])} if os.environ.get("HX_LOCAL_TOOLS") else {}),
        "new_ability_runs": every(label),
        "camera_turns_on_from_trollies_page": camera == {"before": [1, []], "used": [1, ["trollie"]], "still": [1, ["trollie"]]},
        "camera_turns_off_again": bool(U) and lens.get("after") == [1, []] and camera["used"] == [1, ["trollie"]],
        "technology_scout_searches": technology_ok(U[0].get("technology") if U else None),
        "code_map_across_boots": len(U) > 1 and every(lambda u: u.get("code_memory") is True),
        "all_new_abilities_run_their_example": bool(U) and U[0].get("rows") == WAITING,
        "self_tuning_page_open": every(lambda u: shows(u, "page_tuning", "Self-tuning is paused", "What I may tune")),
        "scout_page_open": every(lambda u: shows(u, "page_scout", look, "What I am looking for", "Punctuat")
                                 and "no internet on purpose" not in u["page_scout"]),
        "scout_asks_first": every(lambda u: (u.get("scout") or {}).get("status") == "planned" and look in u["scout"].get("says", "").lower()
                                  and u["scout"].get("seconds", 99) < 30),
        "page_reads_only_its_list": every(lambda u: [r[-1] for r in u.get("refused") or []] == [False] * 4 + [True]),
        "home_room_opens_again": every(lambda u: (u.get("home_again") or {}).get("old_page") is False and u["home_again"].get("room") is True),
        "tuning_setting_kept": len(U) > 1 and [tuning(u).get("paused_at_start") for u in U] == [False] + [True] * (len(U) - 1)
        and tuning(U[0]).get("saved") is True and every(lambda u: tuning(u).get("paused") is True),
        "flight_record_kept": flight(),
        "kept_in_the_persons_storage": every(lambda u: len(u.get("kept_on") or []) == 4 and len(set(u["kept_on"])) == 1 and bool(u["kept_on"][0])),
    }


def no_way_in(ways):
    """Another account of this PC, at the owner's three doors."""
    return len(ways or {}) == 3 and all(refused(x, (1,), "ermission") for x in ways.values())


def door_checks(d):
    """Self-tuning's eyes and the Model Scout's download service, from the first start only."""
    u = (d or {}).get("update") or {}
    w, s = u.get("watching") or {}, u.get("door") or {}
    get = lambda name: s.get(name) if isinstance(s.get(name), dict) else {}
    says = lambda name, *words: all(x in str(get(name).get("says")) for x in words) and get(name).get("state") == "failed" \
        and get(name).get("left") == ""
    store, site = "us.aws.cdn.hf.co", "huggingface.co"
    trial, sealed, stop, gone = get("fetch").get("trial") or {}, get("sealed"), get("stop"), get("missing")
    fire, hand, core, second, owner = get("firewall"), get("handoff"), get("core_sealed"), get("second_person"), get("owner")
    all_are = lambda row, n, *words: len(row or {}) == n and set(row.values()) <= set(words)
    no, heard = "did not approve", lambda row, ok: worked(row) and json.dumps({"ok": ok}) in row["says"]
    window = lambda row: all(x in str(row) for x in ("wants to download one AI model", "maker/tiny-punctuation", "bytes"))
    notes = ("/home/trolltest/open-note.txt", "/state/home/trolltest/open-note.txt")
    shut = lambda row: all(row.get(n) in ("EACCES", "ENOENT") for n in notes) and row.get("/usr/lib/hexgenie") == "ok"
    out, blocked = ("deb.debian.org:443",), ("deb.debian.org:80", "1.1.1.1:53", "10.0.2.2:22", "127.0.0.1:443", "203.0.113.1:443", "10.0.2.15:443")
    no_from_wall = ("EHOSTUNREACH", "EACCES")
    service, person = fire.get("service") or {}, fire.get("person") or {}
    return {
        "tuning_watches": "watching" in str(w.get("nothing_full_screen")) and "watching" in str(w.get("closed_again")),
        "tuning_waits_for_a_full_screen_app": "waiting because a game or another full-screen app" in str(w.get("app_full_screen"))
        and any(x.get("app-id") == "org.gnome.Terminal.desktop" and x.get("has-focus") for x in w.get("windows") or []),
        "no_search_without_the_persons_yes": no in str(get("search_without_yes").get("error")) and no in str(get("still_no_yes").get("error")),
        "first_account_is_the_owner": owner.get("is") == {"name": "trolltest", "uid": 1000} and owner.get("setup_open") is False,
        "others_cannot_reach_the_service": refused(s.get("other_person"), (1,), "PermissionError") and heard(s.get("person_says_yes"), True),
        "service_is_sealed": sealed.get("as") == "hxscout:hxhandoff" and set(str(sealed.get("caps"))) == {"0"}
        and all_are(sealed.get("reads"), 6, "EACCES", "ENOENT") and all_are(sealed.get("reads_control"), 6, "ok")
        and all_are(sealed.get("writes"), 3, "EACCES", "EROFS") and all_are(sealed.get("writes_control"), 3, "ok"),
        "service_asks_the_system_only_two_things": refused(sealed.get("bus"), (1,), "Access denied") and worked(sealed.get("bus_control")),
        # The firewall's own no is EHOSTUNREACH on IPv4 and EACCES on IPv6. A closed port or a silent one says something else.
        "service_reaches_only_https_outside": all(service.get(a) == "ok" for a in out) and all(service.get(a) in no_from_wall for a in blocked)
        and all(person.get(a) == "ok" for a in (*out, *blocked) if a != "10.0.2.2:22") and person.get("10.0.2.2:22") not in (None, *no_from_wall),
        "service_asks_only_this_networks_dns": "10.0.2.3" in str(fire.get("resolvers")) and "nameserver 10.0.2.3" in str(fire.get("resolv_conf")),
        "finished_file_only_for_the_core": hand.get("made") == 0 and list((hand.get("hexgenie") or {}).values()) == ["ok"]
        and all(list((hand.get(who) or {}).values()) == ["EACCES"] for who in ("trollother", "trolltest"))
        and hand.get("modes") == ["750 hxscout:hxhandoff"] * 2,
        "core_cannot_read_the_persons_files": all((core.get("rights_alone") or {}).get(n) == "ok" for n in notes)
        and shut(core.get("apparmor") or {}) and shut(core.get("service") or {}),
        "second_person_at_the_screen_gets_nothing": (second.get("front") or [""] * 2)[1] == "trollother" and no_way_in(second.get("ways"))
        and refused(second.get("yes"), (1,), "PermissionError") and second.get("token_is_open_for") == [],
        "switching_user_drops_the_yes": heard(second.get("yes_before"), True) and (second.get("back") or [""] * 2)[1] == "trolltest"
        and no in str((second.get("old_yes") or {}).get("error")) and worked(second.get("owner_from_behind")) is False,
        "download_asks_for_the_password": window(s.get("scout-try_window")),
        "download_without_the_password_refused": says("no_password", no) and get("no_password").get("hosts") == [] and window(get("no_password").get("window")),
        "a_yes_works_when_nobody_left": get("held_yes").get("state") == "done" and window((get("held_yes").get("held") or {}).get("window")),
        "locking_drops_the_yes": says("locked", no) and get("locked").get("hosts") == [] and window((get("locked").get("held") or {}).get("window"))
        and (get("locked").get("locked") or [""] * 3)[2] == "yes" and (get("locked").get("unlocked") or [""] * 3)[2] == "no"
        and heard(get("locked").get("yes_while_locked"), False),
        "scout_searches_after_a_yes_by_keyboard": [r[0] for r in get("look").get("candidates") or []] == ["maker/tiny-punctuation"]
        and get("look")["candidates"][0][1] == "",
        "scout_fetches_and_tests": trial.get("passed") is True and get("fetch").get("can_keep") is True and get("fetch").get("left_in_service") == "",
        "download_without_yes_refused": says("no_yes", no) and get("no_yes").get("hosts") == [],
        "wrong_hash_refused": says("wrong_hash", "did not match its published hash") and store in (get("wrong_hash").get("hosts") or []),
        "host_off_the_list_refused": says("off_the_list", "outside its fixed list") and get("off_the_list").get("hosts") == [site],
        "stop_ends_a_download": stop.get("state") == "cancelled" and "/part/" in str(stop.get("half")) and stop.get("left") == ""
        and stop.get("connection_closed") is True and stop.get("seconds", 99) < 30 and "STOP cleared" in str((stop.get("cleared") or {}).get("then")),
        "missing_service_says_so": "download service is not running" in str(gone.get("says")) and gone.get("can_look") is False
        and gone.get("seconds", 99) < 10 and worked(gone.get("back")) and gone.get("can_look_again") is True,
        "nothing_about_the_person_is_sent": s.get("sent") == ['[["accept-encoding", "connection", "host", "user-agent"], "model-scout"]']
        and s.get("hosts") == [site, store],
    }


def qemu_tool(tool, *args):
    subprocess.run([str(disk.QROOT / "usr/bin" / tool), *map(str, args)], env=disk.QENV, check=True, stdout=subprocess.DEVNULL)


def live_search(runs):
    """The one search on the real site, reported apart from the checks: those use a pretend site inside the virtual PC."""
    rows = [x for r in runs if (x := (((r.get("proof") or {}).get("update") or {}).get("door") or {}).get("real_search"))]
    if not rows:
        return {"status": "NOT_RUN", "why": "this run does not search the real site"}
    good = rows[0].get("ok") is True and rows[0].get("models", 0) > 0 and not rows[0].get("error")
    return {"status": "PASS" if good else "FAIL", "facts": rows[0]}


def made():
    """The image of the last build. There is only one of the two."""
    return PRIVATE if PRIVATE.is_file() else RAW


def installed(size, image=None, work=None, name="target"):
    """The image as the Windows installer leaves it on a drive of this size. The partition table is made by the
    installer's own code; the rest is a layer over the image, because a full copy would not fit on D:."""
    image, work = image or made(), work or WORK
    target, head, tail = work / f"{name}.qcow2", work / "head.bin", work / "tail.bin"
    with image.open("rb") as f:
        head.write_bytes(f.read(1 << 20))
    win = lambda p: subprocess.run(["wslpath", "-w", str(p)], capture_output=True, text=True, check=True).stdout.strip().replace("'", "''")
    subprocess.run(["/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                    f"$ErrorActionPreference='Stop'; . '{win(HERE / 'install/Install-TrollOS.ps1')}'; $h=[IO.File]::ReadAllBytes('{win(head)}'); "
                    f"$t=[TrollDisk]::Grow($h,{size}); [IO.File]::WriteAllBytes('{win(head)}',$h); [IO.File]::WriteAllBytes('{win(work)}\\tail.bin',$t)"],
                   check=True, stdin=subprocess.DEVNULL, timeout=120)
    target.unlink(missing_ok=True)
    qemu_tool("qemu-img", "create", "-q", "-f", "qcow2", "-F", "raw", "-b", image, target, size)
    qemu_tool("qemu-io", "-f", "qcow2", "-c", f"write -s {head} 0 {1 << 20}",
              "-c", f"write -s {tail} {size - tail.stat().st_size} {tail.stat().st_size}", target)
    head.unlink(); tail.unlink()
    return target


def windows_drive():
    """A small drive laid out like a Windows one. It is attached first and must stay the same to the last byte."""
    path = WORK / "other-drive.raw"
    path.unlink(missing_ok=True)
    with path.open("wb") as f:
        f.truncate(256 * disk.MIB)
    subprocess.run(["/usr/sbin/sgdisk", "-n1:2048:+50M", "-t1:ef00", "-n2:0:+16M", "-t2:0c01", "-n3:0:+128M", "-t3:0700",
                    "-n4:0:0", "-t4:2700", str(path)], check=True, stdout=subprocess.DEVNULL)
    with path.open("r+b") as f:
        for at in (1, 51, 67, 195):
            f.seek(at * disk.MIB); f.write(b"\xebR\x90NTFS    " + os.urandom(1 << 20))
    return path


SHIFTED = dict(zip('~!@#$%^&*()_+{}|:"<>?', "`1234567890-=[]\\;',./"))
NAMED = dict(zip(" `-=[]\\;',./", ("spc grave_accent minus equal bracket_left bracket_right backslash semicolon apostrophe "
                                     "comma dot slash").split()))


def presses(text):
    """Any text as the keys of a US keyboard, for keys()."""
    def one(c):
        plain = SHIFTED.get(c, c.lower())
        return ("shift+" if plain != c else "") + NAMED.get(plain, plain)
    return " ".join(map(one, text))


PASSPHRASE, WRONG = "troll test lock", "troll test luck"
typed = lambda text: presses(text) + " ret"
LOCK = {"choose": ["1 ret"], "new_passphrase": [typed(PASSPHRASE)], "again": [typed(PASSPHRASE)], "passphrase": [typed(PASSPHRASE)]}
OPEN = {"choose": ["2 ret"]}
DRIVE = {"nvme": "nvme", "usb": "usb-storage"}


def turn_on(name, target, other, bus="nvme", cut=None, smbios=None, serial_no="TROLL1", second=None, memory=6144, slow=""):
    """Start the pretend PC. Returns its process, its serial log and its control socket."""
    serial, mon = WORK / f"{name}.log", WORK / "qmp"
    for f in (serial, mon):
        f.unlink(missing_ok=True)
    argv = disk.qemu_base(serial, memory)
    i = argv.index("-nic"); argv[i:i + 2] = []
    argv[argv.index("-machine") + 1] = "q35,accel=kvm"
    argv += ["-drive", f"if=pflash,format=raw,unit=0,readonly=on,file={WORK}/OVMF_CODE_4M.fd",
             "-drive", f"if=pflash,format=raw,unit=1,file={WORK}/OVMF_VARS_4M.fd",
             # the other drive comes FIRST, so "first disk" assumptions fail this test
             "-drive", f"file={other},format=raw,if=none,id=win", "-device", "ide-hd,drive=win", "-device", "qemu-xhci",
             # writethrough: what the guest was told is saved really is saved when the plug is pulled
             "-drive", f"file={target},format=qcow2,if=none,id=os,cache={'writethrough' if cut else 'unsafe'},discard=unmap{slow}",
             "-device", DRIVE[bus] + f",drive=os,serial={serial_no},bootindex=0",
             "-device", "VGA,xres=1280,yres=800,edid=on", "-device", "usb-kbd", "-device", "usb-tablet",
             "-netdev", "user,id=n", "-device", "e1000,netdev=n,romfile=", "-qmp", f"unix:{mon},server=on,wait=off"]
    if second:   # (file, bus, serial number): another Troll OS drive, not the one the PC is told to start from
        argv += ["-drive", f"file={second[0]},format=qcow2,if=none,id=os2,cache=unsafe,discard=unmap{slow}", "-device", DRIVE[second[1]] + f",drive=os2,serial={second[2]}"]
    if smbios:
        argv += ["-smbios", "type=11,value=" + smbios]
    return subprocess.Popen(argv, env=disk.QENV, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=(WORK / "qemu.err").open("w")), serial, mon


def answer(mon, log, asked, answers):
    """Type the answer to every first-start question that is new in the log. Returns how many were asked so far."""
    first = re.findall(r"(?m)^HX_TROLL_FIRST:(\w+)\r?$", log)
    for k, mark in list(enumerate(first))[asked:]:
        lines = answers.get(mark)
        if lines:
            time.sleep(1)
            for press in keys(lines[min(first[:k].count(mark), len(lines) - 1)]):
                qmp(mon, press); time.sleep(0.2)
    return len(first)


def start(name, target, other, bus="nvme", answers=LOCK, cut=None, smbios=None, welcome=False, limit=3000, **drives):
    """One start of the pretend PC. answers: what to type at each first-start question. cut: (line, seconds) pulls the plug."""
    screen = WORK / f"{name}.ppm"
    screen.unlink(missing_ok=True)
    t = time.monotonic()
    p, serial, mon = turn_on(name, target, other, bus, cut, smbios, **drives)
    shot, shot_at, picture_after, pressed, asked, was_cut, full, kept = False, 0, None, 0, 0, False, False, 0
    log = ""
    while p.poll() is None and time.monotonic() - t < limit:
        time.sleep(1 if cut else 3)
        log = serial.read_text("utf8", "replace") if serial.exists() else ""
        if shutil.disk_usage("/mnt/d").free < 5e9:
            full = True
            break
        asked = answer(mon, log, asked, answers)
        if cut and re.search(r"(?m)^" + cut[0], log):
            time.sleep(cut[1]); was_cut = True
            break
        lines = re.findall(r"(?m)^HX_TROLL_KEY:([a-z0-9_+ ]+)\r?$", log)
        for line in lines[pressed:]:
            for press in keys(line):
                qmp(mon, press); time.sleep(0.4)
        pressed = len(lines)
        pages = re.findall(r"(?m)^HX_TROLL_SHOT:([a-z-]+)\r?$", log)
        for page in pages[kept:]:
            qmp(mon, {"execute": "screendump", "arguments": {"filename": str(WORK / f"{name}-{page}.png"), "format": "png"}})
        kept = len(pages)
        if ("HX_TROLL_HEALTH:" if welcome else "HX_TROLL_PROOF:") in log and not shot:
            shot_at = shot_at or time.monotonic()
            qmp(mon, {"execute": "screendump", "arguments": {"filename": str(screen)}})
            time.sleep(1)
            if colours(screen) > 50:
                shot, picture_after = True, round(time.monotonic() - t)
            elif time.monotonic() - shot_at > 80:
                shot = True
        if welcome and shot and "HX_TROLL_SPARE:" in log:
            break
    timed_out = p.poll() is None and not (was_cut or full or welcome and shot)
    if timed_out:
        qmp(mon, {"execute": "screendump", "arguments": {"filename": str(screen)}}); time.sleep(1)
    if p.poll() is None:
        p.kill()  # for a cut this is the plug being pulled
    p.wait()
    need(not full, "D: fell under 5 GB free, stopped")
    log = serial.read_text("utf8", "replace")
    return dict(name=name, seconds=round(time.monotonic() - t), timed_out=timed_out, cut=was_cut, picture_after=picture_after,
                colours=colours(screen), first=re.findall(r"(?m)^HX_TROLL_FIRST:(\w+)\r?$", log),
                grub=(re.findall(r"HX_GRUB: (.*?default=\d)", log) or [None])[-1], health=disk.marker(log, "HX_TROLL_HEALTH:"), spare=disk.marker(log, "HX_TROLL_SPARE:"),
                broke=disk.marker(log, "HX_TROLL_BROKE_A:"), proof=disk.marker(log, "HX_TROLL_PROOF:"))


class Person:
    """Someone at the pretend PC. They see only the screen and use only the keyboard and mouse: a real image has no way in
    for a test. The facts come from commands they type in a terminal of their own account."""

    def __init__(self, name, target, other):
        self.name, self.asked, self.seen, self.tries, self.slowest, self.t = name, 0, [], {}, 0, time.monotonic()
        self.pc, self.serial, self.mon = turn_on(name, target, other)

    def log(self):
        return self.serial.read_text("utf8", "replace") if self.serial.exists() else ""

    def tell(self, *cmds):
        """While the slow drive is busy the virtual PC itself can stop answering for a while. How long is reported."""
        t = time.monotonic()
        qmp(self.mon, *cmds, patience=180)
        self.slowest = max(self.slowest, round(time.monotonic() - t, 1))

    def look(self):
        ppm = WORK / "person.ppm"
        self.tell({"execute": "screendump", "arguments": {"filename": str(ppm)}}); time.sleep(0.5)
        return ppm.read_bytes()

    def until(self, good, seconds, what):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            need(shutil.disk_usage("/mnt/d").free > 10e9, "D: fell under 10 GB free, stopped")
            need(self.pc.poll() is None, f"the PC turned off while waiting for {what}")
            got = good()
            if got:
                return got
            time.sleep(2)
        self.keep("stuck")
        raise TimeoutError(f"{what}: not seen in {seconds} s, load {os.getloadavg()}")

    def booted(self):
        def good():
            self.asked = answer(self.mon, self.log(), self.asked, LOCK)
            return "HX_TROLL_HEALTH:" in self.log()
        self.until(good, 2400, "the start check")

    def keep(self, name):
        """One picture for a person to look at afterwards."""
        png = WORK / f"{self.name}-{len(self.seen) + 1:02}-{name}.png"
        self.tell({"execute": "screendump", "arguments": {"filename": str(png), "format": "png"}})
        self.seen.append([name, round(time.monotonic() - self.t)])

    def page(self, name, before):
        """Wait for a new screen that has stopped moving, and keep it."""
        def good():
            one = self.look(); time.sleep(2); two = self.look()
            return two if differ(one, two) < 0.002 and all(differ(two, b) > 0.01 for b in before) and busy(two) else None
        got = self.until(good, 600, name)
        self.keep(name)
        return got

    def room(self, before):
        """Trollie's room moves all the time, so it is known by having replaced everything else."""
        away = lambda: all(differ(self.look(), b) > 0.35 for b in before) and busy(self.look(), 300)
        self.until(lambda: away() and not time.sleep(8) and away(), 900, "Trollie's room")
        time.sleep(5); self.keep("home-room")

    def press(self, chords):
        for k in keys(chords):
            self.tell(k); time.sleep(0.15)

    def write(self, text):
        self.press(presses(text))

    def click(self, x, y):
        send = lambda *e: self.tell({"execute": "input-send-event", "arguments": {"events": list(e)}})
        send(*({"type": "abs", "data": {"axis": a, "value": v * 32767 // m}} for a, v, m in (("x", x, 1280), ("y", y, 800))))
        time.sleep(0.4)
        for down in (True, False):
            send({"type": "btn", "data": {"button": "left", "down": down}}); time.sleep(0.15)

    def facts(self, then):
        """Open a terminal from the desktop's own search, report over the serial port with the person's own sudo, then do more."""
        self.press("meta_l"); time.sleep(5)
        self.write("terminal"); time.sleep(6)
        # Enter does nothing while a slow PC is still searching, so it is pressed again. Every try is reported.
        for left in (2, 1, 0):
            self.tries["terminal"] = self.tries.get("terminal", 0) + 1
            self.press("ret")
            try:
                self.until(lambda: plain(self.look(), 320, 420, 940, 620), 150, "the terminal")
                break
            except TimeoutError:
                if not left:
                    raise
        time.sleep(6)
        self.write(REPORT); self.press("ret"); time.sleep(4)
        self.keep("terminal")
        self.write(ACCOUNT["password"]); self.press("ret")
        self.until(lambda: re.search(r"HX_ACCOUNT:refused=\d", self.log()), 120, "the person's own report")
        time.sleep(1); self.keep("report")
        self.write(then); self.press("ret")

    def off(self):
        end = time.monotonic() + 300
        while self.pc.poll() is None and time.monotonic() < end:
            time.sleep(1)
        need(self.pc.poll() is not None, "the PC did not turn off")

    def result(self):
        log = self.log()
        return dict(name=self.name, seconds=round(time.monotonic() - self.t), timed_out=False, seen=self.seen, tries=self.tries,
                    slowest_answer=self.slowest, load=os.getloadavg(),
                    first=re.findall(r"(?m)^HX_TROLL_FIRST:(\w+)\r?$", log), health=disk.marker(log, "HX_TROLL_HEALTH:"),
                    proof=disk.marker(log, "HX_TROLL_PROOF:"), facts=dict(re.findall(r"(?m)^HX_ACCOUNT:(\w+)=(.*?)\r?$", log)))


def differ(one, two):
    """Which share of two screenshots is different. A sample is enough."""
    if len(one) != len(two):
        return 1.0
    a, b = one[16::21], two[16::21]
    return sum(x != y for x, y in zip(a, b)) / len(a)


def busy(ppm, least=50):
    return len({ppm[i:i + 3] for i in range(16, len(ppm) - 3, 21)}) > least


def plain(ppm, x1, y1, x2, y2, colour=b"\x1e\x1e\x1e"):
    """The box holds one single colour. This one is an empty terminal in the dark look."""
    row = lambda y: ppm[16 + (y * 1280 + x1) * 3:16 + (y * 1280 + x2) * 3]
    return all(row(y) == colour * (x2 - x1) for y in range(y1, y2, 9))


def next_is_on(ppm):
    """The Next button is bright blue when it can be pressed, and dim when it cannot."""
    return ppm[16 + (55 * 1280 + 1086) * 3 + 2] > 190


ACCOUNT = {"name": "Troll Tester", "user": "tester", "password": "Purple-Goat-4271"}
FILE, TEXT = "Documents/first-day.txt", "made on day one"
REPORT = ("""cd; . /etc/os-release; printf 'HX_ACCOUNT:%s\\n' "who=$(getent passwd $(id -un))" "groups=$(id -Gn)" "lang=$LANG" """
          """"saved=$(cat /etc/locale.conf)" "zone=$(readlink /etc/localtime)" "os=$NAME, $PRETTY_NAME, $ID" """
          """"core=$(systemctl show -P Environment hexgenie-coordinator)" "room=$(cat $XDG_RUNTIME_DIR/troll-home/kiosk-state.json)" """
          """"boot=$(cat /proc/sys/kernel/random/boot_id)" "location=$(gsettings get org.gnome.system.location enabled)" """
          f'"file=$(cat {FILE} 2>/dev/null)" | sudo tee /dev/ttyS0; '
          "echo HX_ACCOUNT:refused=$(sudo journalctl -b | grep -c 'gdm-password:auth): authentication failure') | sudo tee /dev/ttyS0")
NEXT = (1112, 55)
PAGES = ["language", "typing", "time-zone", "about-you", "password", "all-done", "signing-in"]


def first_day(p):
    """Every welcome page, in GNOME's order. The network page exists only on a PC with Wi-Fi."""
    p.booted()
    def into(x, y, text):
        p.click(x, y); time.sleep(2); p.press("ctrl+a"); p.write(text); time.sleep(3)

    fill = {
        "time-zone": lambda: (into(640, 307, "Los Angeles"), time.sleep(3), p.press("down ret")),
        "about-you": lambda: (into(660, 387, ACCOUNT["name"]), into(620, 433, ACCOUNT["user"])),
        "password": lambda: (into(600, 355, ACCOUNT["password"]), into(600, 490, ACCOUNT["password"])),
    }
    p.until(lambda: next_is_on(p.look()), 600, "the Welcome window")  # before it, only the wallpaper is there
    last = []
    for name in PAGES:
        last = [p.page(name, last)]
        if name in fill:
            # Next stays grey until the page is filled in. Typing that got lost is typed again, and every try is reported.
            for _ in range(3):
                p.tries[name] = p.tries.get(name, 0) + 1
                fill[name](); time.sleep(5)
                if next_is_on(p.look()):
                    break
                p.keep(name + "-not-taken")
            p.keep(name + "-filled"); last = [p.look()]
        if name != "signing-in":
            p.click(*((640, 570) if name == "all-done" else NEXT))
    p.room(last)
    p.facts(f"echo {TEXT} > {FILE}; systemctl poweroff")
    p.off()
    return last


def next_day(p, desktop):
    p.booted()
    people = p.page("login", [])
    p.press("ret")
    ask = p.page("login-password", [people])
    p.write("Wrong-Goat-4271"); p.press("ret"); time.sleep(12)
    p.keep("login-wrong")
    refused = differ(p.look(), ask) < 0.05
    p.write(ACCOUNT["password"]); p.press("ret")
    p.room([ask, *desktop])
    p.facts("systemctl poweroff")
    p.off()
    return refused


def account_checks(runs, refused, unchanged):
    F = [r["facts"] for r in runs]
    both = lambda k, good: all(good(f.get(k, "")) for f in F)

    def room(text):
        try:
            row = json.loads(text)
        except ValueError:
            return False
        return row.get("phase") == "live" and row.get("live") is True

    return {
        "healthy": all(healthy(r) for r in runs),
        "asked_about_locking_once": runs[0]["first"] == ["choose", "new_passphrase", "again", "formatting", "ready"]
        and runs[1]["first"] == ["passphrase"],
        "every_page_seen": [n for n, _ in runs[0]["seen"] if n in PAGES] == PAGES,
        "account_made_and_kept": both("who", lambda v: re.match(r"tester:x:1000:\d+:Troll Tester,*:/home/tester:/bin/bash$", v)),
        "person_can_manage_the_pc": both("groups", lambda v: "sudo" in v.split()),
        "language_kept": both("lang", lambda v: v == "en_US.UTF-8") and both("saved", lambda v: v == "LANG=en_US.UTF-8"),
        "time_zone_kept": both("zone", lambda v: v.endswith("/America/Los_Angeles")),
        "file_kept": F[0].get("file") == "" and F[1].get("file") == TEXT,
        "really_restarted": both("boot", bool) and F[0]["boot"] != F[1]["boot"],
        "wrong_password_refused": refused is True and [f.get("refused") for f in F] == ["0", "1"],
        "home_room_open": both("room", room),
        "location_off": both("location", lambda v: v == "false"),
        "called_troll_os": both("os", lambda v: v == "Troll OS, Troll OS, debian"),
        "ai_core_language_fixed": both("core", lambda v: "LC_ALL=C.UTF-8" in v.split()),
        "not_a_test_image": all(r["proof"] is None for r in runs),
        "windows_drive_unchanged": unchanged,
    }


def account(target, other):
    runs = []

    def day(name, live):
        p = Person(name, target, other)
        try:
            return live(p)
        finally:
            if p.pc.poll() is None:
                p.pc.kill()
            p.pc.wait()
            runs.append(p.result()); print(json.dumps(runs[-1]), flush=True)

    desktop = day("account1", first_day)
    return runs, day("account2", lambda p: next_day(p, desktop))


def val(d, k):
    return d.get(k) or [None, ""]


def healthy(r, slot="A"):
    h = r["health"] or {}
    return h.get("pass") is True and h.get("slot") == slot and not r["timed_out"]


def spare_checks(r):
    """After a healthy start both slots are ready, and the storage reaches the end of the drive."""
    slots = val(r["proof"] or {}, "slots")[1]
    return (r["spare"] or {}).get("pass") is True and all(x in slots.split() for x in ("A_OK=1", "B_OK=1", "A_TRY=0", "B_TRY=0", "success"))


def usb_checks(runs, size, unchanged):
    a, b, c, d = runs
    store = val(a["proof"] or {}, "storage")[1].split()
    kept = lambda r: (r["proof"] or {}).get("kept_from_last_start")
    return {
        "asked_before_anything_was_saved": a["first"] == ["choose", "new_passphrase", "again", "formatting", "ready"],
        "healthy_from_usb": healthy(a) and healthy(b),
        "files_are_locked": "crypto_LUKS" in store and "crypt" in store,
        "storage_fills_the_drive": any(x.isdigit() and int(x) > (size - (2 * ROOT_MIB + 2048) * disk.MIB) * 0.97 for x in store),
        "second_slot_filled": spare_checks(a),
        "wrong_passphrase_opens_nothing": b["first"] == ["passphrase", "wrong", "passphrase"],
        "files_kept": kept(a) is False and kept(b) is True and kept(d) is True,
        "slot_a_broken": bool(b["broke"]) and (c["health"] or {}).get("slot") == "A" and (c["health"] or {}).get("pass") is False,
        "restarted_by_itself": not c["timed_out"],
        "slot_b_started": healthy(d, "B") and d["colours"] > 50,
        **update_checks([r["proof"] for r in (a, b, d)]),
        "windows_drive_unchanged": unchanged,
    }


def cut_checks(runs, unchanged):
    a, b, c = runs
    return {
        "cut_while_making_storage": a["cut"] and a["first"][-1:] == ["formatting"],
        "asked_again_and_finished": b["first"] == ["choose", "new_passphrase", "again", "formatting", "ready"] and b["cut"],
        "cut_while_filling_slot": b["cut"] and healthy(b) and b["spare"] is None,
        "not_asked_a_third_time": c["first"] == ["passphrase"],
        "healthy_after_both_cuts": healthy(c) and spare_checks(c),
        "windows_drive_unchanged": unchanged,
    }


def two_drives_checks(runs, untouched, unchanged):
    """runs: USB, NVMe, USB, NVMe, each with the other drive attached. untouched: that other drive's file was the same before and after."""
    P = [r["proof"] or {} for r in runs]
    want = ["TROLLUSB", "TROLLNVME"] * 2
    own = lambda p, no: all((p.get("drives") or {}).get(k) == [no] for k in ("root", "boot", "state", "home", "slot_a", "slot_b"))
    return {
        "both_drives_attached": all({"TROLLUSB", "TROLLNVME"} <= {x.split()[0] for x in (p.get("drives") or {}).get("attached") or [] if x} for p in P),
        "same_names_on_both": all(len((p.get("drives") or {}).get("copies") or []) == 2 for p in P),
        "everything_from_the_drive_it_started_on": len(P) == 4 and all(own(p, no) for p, no in zip(P, want)),
        "healthy": all(healthy(r) for r in runs),
        "each_asks_its_own_first_question": [r["first"][:1] for r in runs] == [["choose"], ["choose"], [], []],
        "each_keeps_its_own_files": [p.get("marks") for p in P] == [[], [], ["TROLLUSB"], ["TROLLNVME"]],
        "each_fills_its_own_second_slot": all(spare_checks(r) for r in runs[:2]) and all((r["spare"] or {}).get("already") is True for r in runs[2:]),
        "other_drive_never_written": untouched == [True] * 4,
        "windows_drive_unchanged": unchanged,
    }


def slots_checks(runs, unchanged):
    a, c, d, e = runs
    return {
        "slot_a_broken": healthy(a) and spare_checks(a) and bool(a["broke"]) and "A_OK=0" in str(c["grub"]),
        "cut_while_b_repairs_a": c["cut"] and healthy(c, "B") and c["spare"] is None,
        "cut_before_b_is_approved_again": d["cut"] and d["health"] is None and "A_OK=0" in str(d["grub"]) and "B_TRY=1 default=1" in str(d["grub"]),
        # The case of the review: A is half written, B was tried. The old menu started A here.
        "b_is_tried_again_not_a": "A_OK=0" in str(e["grub"]) and "default=1" in str(e["grub"]) and healthy(e, "B"),
        "a_is_repaired_in_the_end": (e["spare"] or {}).get("pass") is True and (e["spare"] or {}).get("from") == "B" and spare_checks(e),
        "files_kept": (e["proof"] or {}).get("kept_from_last_start") is True,
        "windows_drive_unchanged": unchanged,
    }


def welcome_checks(r, unchanged):
    return {"healthy": healthy(r), "picture_on_screen": r["colours"] > 50, "not_a_test_image": r["proof"] is None,
            "second_slot_filled": (r["spare"] or {}).get("pass") is True, "windows_drive_unchanged": unchanged}


def lanes_checks(runs, unchanged):
    P = [r["proof"] or {} for r in runs]
    own = lambda d, k, word="pass", good=True: (d.get(k) or {}).get("code") == 0 and (d[k].get("says") or {}).get(word) == good
    seen = P[0].get("pictures") or {}
    opened = lambda name, row: (row.get("before"), row.get("page"), row.get("closed")) == ("ask", name, True) and any(
        w.get("has-focus") and w.get("title") == "Ask Trollie" for w in row.get("windows") or [])
    return {
        "healthy_every_time": all(healthy(r) for r in runs),
        "trollies_pages_open": set(seen) == {"ask", "apps", "models", "safety", "camera"} and all(opened(*x) for x in seen.items()),
        "camera": own(P[0], "senses"), "models": own(P[0], "models"), "apps": own(P[1], "apps"), "left_offline": own(P[1], "left_offline", "left_offline", "PASS"),
        "still_offline_after_restart": own(P[2], "after_restart"), "other_drive_unchanged": unchanged,
    }


def report(name, checks, runs, **more):
    (WORK / f"{name}-result.json").write_text(json.dumps(dict(checks=checks, runs=runs, **more), indent=1))
    print(json.dumps(checks, indent=1)); print(json.dumps(runs, indent=1)[:14000])
    return 0 if all(checks.values()) else 1


def prove(what, download=False):
    os.environ.setdefault("HX_BUILD_SLOT", "")
    kvm_runner.WORK = WORK
    fw = kvm_runner.firmware_files()
    other = windows_drive(); before = sha256_file(other)
    same = lambda: sha256_file(other) == before
    size = made().stat().st_size if what == "boot" else 500 * 10**9
    target = installed(size)
    try:
        if what == "usb":
            wrong_once = {**LOCK, "passphrase": [typed(WRONG), typed(PASSPHRASE)]}
            runs = [start("usb1", target, other, "usb"), start("usb2", target, other, "usb", wrong_once, smbios="troll-break-a"),
                    start("usb3", target, other, "usb"), start("usb4", target, other, "usb")]
            checks = usb_checks(runs, size, same())
        elif what == "power-cut":
            runs = [start("cut1", target, other, cut=("HX_TROLL_FIRST:formatting", 0.1)),
                    start("cut2", target, other, cut=("HX_TROLL_SPARE_START:", 5)), start("cut3", target, other)]
            checks = cut_checks(runs, same())
        elif what == "lanes":
            runs = [start("lanes1", target, other, answers=OPEN, smbios="troll-lanes-one", memory=10240),   # 3 GiB always stays free for the desktop, so a model needs a bigger PC
                    start("lanes2", target, other, answers=OPEN, smbios="troll-lanes-two" + " troll-download" * download, limit=7000),
                    start("lanes3", target, other, answers=OPEN, smbios="troll-lanes-three")]
            checks = lanes_checks(runs, same())
        elif what == "two-drives":
            nvme = installed(size, name="target2")
            drives = [(target, "usb", "TROLLUSB"), (nvme, "nvme", "TROLLNVME")]
            runs, untouched = [], []
            for n in range(4):
                (file, bus, no), rest = drives[n % 2], drives[1 - n % 2]
                was = sha256_file(rest[0])
                runs.append(start(f"two{n + 1}", file, other, bus, OPEN, smbios="troll-short", serial_no=no, second=rest))
                untouched.append(sha256_file(rest[0]) == was)
            checks = two_drives_checks(runs, untouched, same())
        elif what == "slots":
            short = dict(answers=OPEN, smbios="troll-short")
            runs = [start("slots1", target, other, answers=OPEN, smbios="troll-short troll-break-a troll-distrust-a"),
                    start("slots2", target, other, cut=("HX_TROLL_SPARE_START:", 5), **short),
                    start("slots3", target, other, cut=(".*HX_GRUB: .*default=1", 6), **short), start("slots4", target, other, **short)]
            checks = slots_checks(runs, same())
        elif what == "welcome":
            runs = [start("welcome", target, other, answers=LOCK, welcome=True)]
            checks = welcome_checks(runs[0], same())
        elif what == "account":
            for old in WORK.glob("account?-*.png"):
                old.unlink()
            runs, refused = account(target, other)
            checks = account_checks(runs, refused, same())
        else:
            runs = [start(f"boot{n}", target, other, answers=OPEN) for n in (1, 2)]
            checks = boot_checks(runs, same())
    finally:
        for name in ("target", "target2"):
            (WORK / f"{name}.qcow2").unlink(missing_ok=True)
    live = live_search(runs)
    print("LIVE_SEARCH (apart from the checks):", json.dumps(live))
    return report(what, checks, runs, firmware=fw, graphics_card="NOT_RUN: no card in a VM", live_search=live)


def service_checks(d):
    s = d.get("services") or {}
    holds = dict(r for r in s.get("apparmor") or [] if isinstance(r, list))
    return {
        "printing_starts_when_asked": (s.get("cups_before") or [])[:2] == ["active", "active"]
        and s.get("cups_enabled") == "disabled" and worked(s.get("lpstat"))
        and "scheduler is running" in s["lpstat"]["says"] and s.get("cups_after") == "active",
        "printing_is_held_by_apparmor": (s.get("apparmor") or [""])[0] == "active" and s.get("cups_held_by") == "/usr/sbin/cupsd (enforce)"
        and holds.get("/usr/sbin/cupsd") == holds.get("hexgenie-coordinator") == "enforce",
        "printers_page_opens": "Proof-Printer" in val(s, "queue")[1]
        and any(w.get("has-focus") and w.get("app-id") == "org.gnome.Settings.desktop" for w in s.get("printers_page") or []),
        "wifi_helper_wakes_up": s.get("wifi_card") == [0, ""] and "wifi:disconnected" in str(s.get("wifi")) and s.get("wifi_after") == "active",
        "helpers_start_when_asked": len(s.get("on_call") or {}) == 5 and all(row == [0, "active"] for row in s["on_call"].values()),
    }


def boot_checks(runs, unchanged):
    P = [r["proof"] or {} for r in runs]
    return {
        "healthy_twice": all(healthy(r) for r in runs),
        "second_slot_filled": spare_checks(runs[0]),
        "internet": all(val(d, "web") == [0, "200"] for d in P),
        "ai_core_has_no_internet": all(refused(d.get("core_web"), (6, 7), "Could") and val(d, "web") == [0, "200"] for d in P),
        "updates_are_off_and_say_so": all("switched off" in val(d, "updates_off")[1] and ".pem" not in val(d, "updates_off")[1]
                                          and val(d, "updates_off")[1].endswith("\n0") for d in P),
        "desktop": all("gnome-shell" in val(d, "shell")[1] for d in P),
        "picture_on_screen": all(r["colours"] > 50 for r in runs),
        "nvme": all("nvme0n1p3 nvme HEXGENIE_ROOT_A" in val(d, "disk")[1] for d in P),
        "system_read_only": all("Read-only" in val(d, "root_write")[1] for d in P),
        "files_kept": P[0].get("kept_from_last_start") is False and P[1].get("kept_from_last_start") is True,
        "other_drive_unchanged": unchanged,
        "nothing_left_out_at_start": all(d.get("loops") == "" for d in P),
        "nothing_failed": all(val(d, "failed") == [0, ""] for d in P),
        "nothing_turned_itself_on": all(val(d, "extra_services") == [0, ""] for d in P),
        "network_firmware": all("8125" in val(d, "firmware")[1] and "7961" in val(d, "firmware")[1] for d in P),
        **{k: all(home_checks(d)[k] for d in P) for k in home_checks({})},
        **update_checks(P),
        **door_checks(P[0]),
        **service_checks(P[0]),
        "nvidia_files_match": all(val(d, "nvidia_files") == [0, "620.70.10\n620.70.10"] for d in P),
    }


if __name__ == "__main__":
    if sys.argv[1:] in (["build"], ["build", "--proof"], ["build", "--owner"]):
        sys.exit(build("--proof" in sys.argv, "--owner" in sys.argv))
    if sys.argv[1:] == ["boot"]:
        sys.exit(prove("boot"))
    if sys.argv[1:2] == ["prove"] and sys.argv[2:] in (["usb"], ["power-cut"], ["two-drives"], ["slots"], ["welcome"], ["account"]):
        sys.exit(prove(sys.argv[2]))
    if sys.argv[1:3] == ["prove", "lanes"] and sys.argv[3:] in ([], ["download"]):
        sys.exit(prove("lanes", sys.argv[3:] == ["download"]))
    raise SystemExit(__doc__)
