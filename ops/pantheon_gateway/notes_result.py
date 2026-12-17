"""Reconcile an offline, measured date extraction with each closed W28 report."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from notes_policy import approved, ROOT, RECIPES, notes
from review_job import MEDIA, MODEL, collect, require, validate
from scaffold.runner.genie_documents import read, encode, sha
from scaffold.durable import receipt_effect

REVISION = "f281e87cd2ef87a13b15f85f826ced80909fd160"
DIGEST = "3b6eb2e3d570259f430b710fa96dd4adff2701cd0c519e554f5202c073f1662f"
STORE = ROOT / "runtime/notes-cpu"
TAG = "gw9"


def guard():
    require(Path.cwd() == ROOT and STORE.resolve() == STORE)
    for base in (ROOT, STORE, MEDIA / "14", MEDIA / "integration"):
        require(not any(os.path.lexists(base / n) for n in ("STOP", "ledger/overseer/STOP", "guests/STOP")))


def verify_guest():
    guard()
    payload = MEDIA / "integration/artifacts/pantheon-gateway/gw9.tar"
    require(payload.resolve() == payload and payload.stat().st_nlink == 1)
    with payload.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == DIGEST)
    rows = approved()
    with tarfile.open(payload, "r:") as archive:
        require(json.load(archive.extractfile("notes.json")) == rows)
    path = MEDIA / f"14/guests/{TAG}/host-observed.json"
    obs = collect(path, REVISION)
    raw = path.read_bytes()
    require(sha(raw) == obs["observation_sha256"])
    host = json.loads(raw)
    require(host["model"] == MODEL and obs["payload_sha256"] == DIGEST)
    require(obs["mode"] == "nanbeige" and obs["payload_exit"] == 0)
    checks = host["guest"]["payload"]["checks"]
    validate(checks)
    require(type(checks.get("stop_exit")) is int and checks["stop_exit"] == 0)
    require(host["serial_valid"] in (2, 3))
    require(host["pause_status"] == {"paused":"paused", "continued":"running"})
    require(host["pause_end"] - host["pause_start"] >= 2 and
            [e for e in host["qmp_events"] if e in ("STOP","RESUME")] == ["STOP","RESUME"])
    return rows, dict(observation=obs, serial_valid=host["serial_valid"], pause=host["pause_status"], checks=checks)


def render(row, proof):
    name, job = row["recipe"], row["work_id"]
    prefix = "note%d_" % RECIPES.index(name)
    checks = proof["checks"]
    data = {k: checks[prefix + k] for k in ("date", "ms", "inputs", "outputs")}
    require(all(type(v) is int and v > 0 for v in data.values()))
    require(data["inputs"] <= 192 and data["outputs"] <= 16)
    answer = str(data["date"])
    date = answer[:4] + "-" + answer[4:6] + "-" + answer[6:]
    require(row["sources"][1]["text"] == "Booking deadline is " + date + ".")
    cites = notes.evidence(name, job)["citations"]
    require(cites[:2] == row["sources"])
    files = notes.render(name, job, cites)
    require(notes.verify(name, job, files) == cites)
    # Preserve the exact deterministic W28 documents. Keep model provenance separate.
    receipt = dict(work_id=job, status="PASS", input_digest=sha(encode(row)),
                   routes_used=[dict(kind="gateway", model="local-second", backend="a2-nanbeige")],
                   usage=dict(input_tokens=data["inputs"], output_tokens=data["outputs"], latency_ms=data["ms"]),
                   verdict=dict(recipe=name, verified_booking_date=date, synthetic=True, admission=False,
                                policy=row["decision"]["inputs_sha256"], observation=proof["observation"]["observation_sha256"],
                                members={k:sha(v) for k,v in files.items()}))
    return receipt, files


def reconcile(row, proof, *, save=False):
    guard()
    receipt, files = render(row, proof)
    folder = STORE / row["work_id"]
    require(folder.parent == STORE and folder.resolve() == folder)
    created = False
    if save and not os.path.lexists(folder):
        STORE.mkdir(exist_ok=True)
        stage = Path(tempfile.mkdtemp(dir=STORE))
        try:
            for name, raw in files.items():
                with (stage / name).open("xb") as stream:
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
            require(receipt_effect.write_once(stage / "receipt.json", receipt) == "created")
            guard()
            # Windows rename refuses an existing destination.
            require(os.name == "nt")
            stage.rename(folder)
            created = True
        finally:
            if not created:
                shutil.rmtree(stage)
    guard()
    require({p.name for p in folder.iterdir()} == set(files) | {"receipt.json"})
    require(read(folder / "receipt.json").replace(b"\r\n", b"\n") == receipt_effect.canonical(receipt).encode())
    saved = {name:read(folder / name) for name in files}
    require(saved == files)
    notes.verify(row["recipe"], row["work_id"], saved)
    return dict(receipt=receipt, created=created)


def main():
    rows, proof = verify_guest()
    if sys.argv[1:2] == ["open"] and len(sys.argv) == 3:
        row, = [r for r in rows if r["work_id"] == sys.argv[2]]
        print(json.dumps(reconcile(row, proof)))
        return
    require(sys.argv[1:] == ["save"])
    results = []
    for row in rows:
        result = reconcile(row, proof, save=True)
        replay = reconcile(row, proof, save=True)
        require(not replay["created"] and replay["receipt"] == result["receipt"])
        child = subprocess.check_output([sys.executable, "-IB", __file__, "open", row["work_id"]], timeout=60)
        require(json.loads(child) == replay)
        results.append(dict(**result, duplicate_suppressed=True, reopened=True))
    print(json.dumps(dict(**proof, jobs=results, production=False, host_sleep=False), indent=2))


if __name__ == "__main__":
    main()
