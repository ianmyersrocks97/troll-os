"""Offline source-only rehearsal. No host installation or production key."""
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pantheon_stage as stage
import update_rehearsal as update

ORIGINAL = Path("D:/hive-work/hexgenie-tasks/a2/integration/artifacts")
DEST = stage.ROOT / "artifacts"


def guard():
    stage.require(Path.cwd() == stage.ROOT and DEST.resolve() == DEST and
                  not any(os.path.lexists(base / stop) for base in (stage.ROOT, ORIGINAL.parent)
                          for stop in ("STOP", "ledger/overseer/STOP")), "stop or invalid checkout")


def inspect(folder, hashes):
    expected = {folder / stage.PREFIX / name for name in hashes}
    if {p for p in folder.rglob("*") if p.is_file()} != expected:
        return False
    return all(stage.sha(stage.read(folder / stage.PREFIX / name)) == digest for name,digest in hashes.items())


def lifecycle(root, raw, hashes):
    # The update fixture's domain is bootc only. Neither slot is a bootable image.
    previous = ORIGINAL / ("pantheon-source-" + stage.PREVIOUS_PIN)
    old = stage.read(previous.with_suffix(".tar"))
    manifest = stage.read(previous.with_suffix(".json"))
    stage.require(stage.sha(old) == stage.PREVIOUS_PIN and stage.sha(manifest) ==
                  "f255d024eb0a5b477d6cbb704f07d024323a450284ef1fa92039acfb679318dc", "old source drift")
    prior = json.loads(manifest)["hashes"]
    private = Ed25519PrivateKey.generate()
    public = private.public_key()
    ledger = root / "trusted.sqlite"
    with closing(sqlite3.connect(ledger)) as db:
        update.provision(db)
    def admit(seq, data, *, sign=None):
        guard()
        msg = update.manifest(seq, old if seq == 1 else raw)
        signature = (sign or private).sign(update.DOMAIN + msg)
        with closing(sqlite3.connect(ledger.as_uri() + "?mode=rw", uri=True)) as db:
            return update.admit(db, public, msg, signature, data)
    good, candidate = root / "stable", root / "candidate"
    stage.require(admit(1, old) == 1, "first install")
    stage.stage(old, prior, "fedora-bootc", good)
    stage.require(inspect(good, prior), "first inventory")
    stage.require(admit(2, raw) == 2, "candidate update")
    stage.stage(raw, hashes, "fedora-bootc", candidate)
    stage.require(inspect(candidate, hashes), "candidate inventory")
    # Remove only a file created in the candidate's disposable test tree.
    (candidate / stage.PREFIX / "scaffold/workspace/meeting_panel.py").unlink()
    active = candidate if inspect(candidate, hashes) else good
    stage.require(active == good and inspect(good, prior), "failed health rollback")
    denied = []
    for label, seq, data, signer in (("replay",2,raw,None), ("downgrade",1,old,None),
                                    ("tampered",3,raw+b"x",None), ("wrong_key",3,raw,Ed25519PrivateKey.generate())):
        try:
            admit(seq, data, sign=signer)
        except (ValueError, InvalidSignature):
            denied.append(label)
        else:
            raise ValueError("accepted " + label)
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as db:
        stage.require(db.execute("SELECT highest FROM trusted").fetchall() == [(2,)], "rollback altered floor")
    for folder in (candidate, good):
        shutil.rmtree(folder)
    stage.require(set(root.iterdir()) == {ledger}, "unexpected residue")
    return dict(scope="bootc source slots only", previous=stage.sha(old), updated=stage.sha(raw),
                refused=denied, recovery="missing module reverted to intact source slot",
                highest=2, source_slots_removed=True, key_retained=False)


def run():
    guard()
    base = stage.base(ORIGINAL)
    raw, hashes = stage.bundle()
    stage.require(stage.bundle() == (raw, hashes), "source drift")
    staged = []
    with tempfile.TemporaryDirectory(dir=DEST) as tmp:
        scratch = Path(tmp).resolve()
        for target in stage.TARGETS:
            guard()
            dest = scratch / target
            staged.append(stage.stage(raw, hashes, target, dest))
            stage.require(inspect(dest, hashes), "staged inventory")
        trial = scratch / "rehearsal"
        trial.mkdir()
        result = lifecycle(trial, raw, hashes)
    guard()
    stage.require(not scratch.exists(), "scratch retained")
    package = DEST / ("pantheon-source-" + stage.sha(raw) + ".tar")
    if not package.exists():
        with package.open("xb") as stream:
            stream.write(raw)
    stage.require(stage.read(package) == raw, "artifact collision")
    return dict(revision=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
                base_files=len(base), base=stage.PIN, staged=staged, rehearsal=result,
                sources=hashes, artifact=package.name, booted=False, installed_os=False)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
