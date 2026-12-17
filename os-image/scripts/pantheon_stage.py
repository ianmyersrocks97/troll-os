"""Offline WO-18. Verify the existing a2 package and stage inert source for both builders.

This never unpacks a caller path, runs an input, installs an image or modifies overlay2.
The supplement is a content inventory, not authorization to run a changed file.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "artifacts/HexGenieOS-a2-overlay2.tar"
PIN = "197352e19344ee1dff932919f33352903cf3a1ad5abe3503b1dc2cfb5a0de452"
MANIFEST = "3b45fb072077f639d8b642bae00bbd4d8f2f5d7e9826bf63b785b4489b7ee55e"
TARGETS = ("fedora-bootc", "debian-live-build")
PREFIX = "usr/share/hexgenie/pantheon-review/"
PREVIOUS_SOURCES = (
    "scaffold/workspace/seat_sheet.py", "scaffold/workspace/poseidon.py", "scaffold/workspace/notes_panel.py", "scaffold/workspace/forge_desk.py",
    "scaffold/workspace/test_poseidon.py", "scaffold/workspace/genie.py",
    "scaffold/workspace/test_genie.py", "scaffold/workspace/test_genie_notes.py",
    "scaffold/durable/genie_notes.py", "scaffold/durable/executor_dependencies.json",
    "scaffold/runner/genie_notes.py", "scaffold/runner/processes.py",
    "scaffold/interface/poses.mts", "scaffold/interface/HexGenie.html",
    "scaffold/interface/session15.mts", "os-image/t3/job_review.py",
    "os-image/t3/lock.json", "os-image/t3/LICENSE.t3", "os-image/hive/payload.json",
    "os-image/scripts/rollback_drill.py", "os-image/scripts/update_rehearsal.py",
) + tuple("scaffold/interface/grid05a/" + name for name in (
    "build.mjs", "card.js", "forge.mjs", "forge-city.mjs", "city-sha256.json", "guide.mjs", "layer.js", "shell.html"
)) + tuple("ledger/overseer/packets/HX-MASTER/a1/fixtures/" + name for name in (
    "manifest.json", "atlas-v1.txt", "atlas-v2.txt", "harbor-v1.txt", "harbor-v2.txt",
    "orchard-v1.txt", "orchard-v2.txt"
))

SOURCES = PREVIOUS_SOURCES + (
    "scaffold/interface/grid05a/text-view.mjs",
    "scaffold/runner/genie_documents.py", "scaffold/workspace/meeting_prep.py",
    "scaffold/workspace/meeting_sources.py", "scaffold/workspace/meeting_panel.py",
    "scaffold/creative/adapters.py", "scaffold/creative/build.py",
    "scaffold/creative/calendar_scene.py", "scaffold/creative/inspect_scene.py",
    "scaffold/creative/voice.py", "scaffold/creative/w28-event.json",
    "scaffold/durable/freefall.py", "scaffold/durable/pantheon_guide.py",
    "scaffold/runner/resource_window.py", "scaffold/durable/receipt_effect.py",
)
PREVIOUS_PIN = "009d3d0d02d967e38c4bce4bb34048173baf27cb0eb0dc866d5b2a613022064e"

def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1
            and path.stat().st_size <= 2 << 20, "indirect or oversized input")
    return path.read_bytes()


def base(folder=None):
    folder = ROOT / "artifacts" if folder is None else folder
    archive = folder / BASE.name
    manifest = read(folder / "overlay2.manifest.json")
    require(sha(manifest) == MANIFEST, "manifest drift")
    files = json.loads(manifest)
    require(len(files) == 4510 and all(not n.startswith(PREFIX) for n in files), "base collision")
    require(archive.resolve(strict=True) == archive and archive.stat().st_size == 671662080, "wrong package")
    with archive.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == PIN, "package drift")
        stream.seek(0)
        seen = {}
        with tarfile.open(fileobj=stream, mode="r:") as tar:
            for member in tar:
                if member.isdir():
                    require(member.mode == 0o755, "unsafe directory")
                    continue
                require(member.isfile() and member.name in files and member.name not in seen,
                        "unexpected base entry")
                seen[member.name] = [hashlib.file_digest(tar.extractfile(member), "sha256").hexdigest(),
                                     bool(member.mode & 0o111)]
        require(seen == files, "base payload mismatch")
    return files


def bundle():
    inputs = {name: read(ROOT / name) for name in SOURCES}
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for name, data in sorted(inputs.items()):
            entry = tarfile.TarInfo(PREFIX + name)
            entry.size, entry.mode = len(data), 0o444
            tar.addfile(entry, io.BytesIO(data))
    return raw.getvalue(), {name: sha(data) for name, data in inputs.items()}


def stage(raw, expected, target, dest):
    require(target in TARGETS and not dest.exists() and not dest.is_symlink()
            and dest.parent.resolve(strict=True) == dest.parent, "new private destination required")
    require(len(raw) <= 8 << 20, "oversized package")
    sources = PREVIOUS_SOURCES if sha(raw) == PREVIOUS_PIN else SOURCES
    require(set(expected) == set(sources), "bad source set")
    payload = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
        for entry in tar:
            key = entry.name.removeprefix(PREFIX)
            require(entry.name == PREFIX + key and key in expected and key not in payload
                    and entry.type == tarfile.REGTYPE and entry.mode == 0o444
                    and 0 <= entry.size <= 2 << 20, "bad entry")
            data = tar.extractfile(entry).read()
            require(sha(data) == expected[key], "payload drift")
            payload[key] = data
    require(set(payload) == set(expected), "missing input")
    dest.mkdir(mode=0o700)
    for key, data in payload.items():
        path = dest / PREFIX / key
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as out:
            out.write(data)
        require(sha(read(path)) == expected[key], "stage drift")
    return dict(target=target, supplement=sha(raw), sources=len(payload), installed=False,
                booted=False, permissions="tar 0444, host staging bytes only")


def check(export=False):
    files = base()
    raw, hashes = bundle()
    require(bundle() == (raw, hashes), "changing inputs")
    result = []
    for target in TARGETS:
        with tempfile.TemporaryDirectory(prefix="pantheon-guest-") as folder:
            root = Path(folder).resolve() / target
            result.append(stage(raw, hashes, target, root))
        require(not root.parent.exists(), "scratch retained")
    report = dict(base=PIN, manifest=MANIFEST, files=len(files), staged=result, hashes=hashes,
                rollback="scratch removed", t3=json.loads(read(ROOT / "os-image/t3/lock.json"))["source"],
                systems_built=0, reviewed_supplement=False)
    if export:
        folder = ROOT / "artifacts"
        require(folder.resolve(strict=True) == folder and not (ROOT / "STOP").exists()
                and not (ROOT / "ledger/overseer/STOP").exists(), "export blocked")
        name = "pantheon-source-" + sha(raw)
        report["artifact"] = name + ".tar"
        for ext, data in ((".tar", raw), (".json", json.dumps(report, indent=2).encode())):
            path = folder / (name + ext)
            if not path.exists():
                with path.open("xb") as out:
                    out.write(data)
            require(read(path) == data, "export drift")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", action="store_true")
    print(json.dumps(check(parser.parse_args().export), indent=2))
