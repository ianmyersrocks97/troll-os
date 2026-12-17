"""Build a bounded tar from the pinned guest diagnostic, local caches and offline OCI layout."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import sys
import tarfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import stage

CACHE = {
    "9b5ad71b2ce5302211f9c61530b329a4922fc6a4": "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7",
    "fb374d419588a4632f3f557e76b4b70aebbca790": "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d",
}
CPU = "046b334bd55bf04587c38542217cbf8fb73932f23ce10335a7057e1fc266c2ef"


def build(tag, *, job=False):
    if job:
        from g1_policy import authorize
        import json
        if tag in ("gw7", "gw9"):
            from notes_policy import requests
            rows = requests()
            decision, grants = authorize(tuple(r["work_id"] for r in rows), combined=True)
            batch = [dict(**r, decision=d) for r,d in zip(rows, grants, strict=True)]
        else:
            decision = authorize()
        stage.ROOT = Path("D:/hive-work/hexgenie-tasks/a2/integration")
        stage.OUT = stage.ROOT / "artifacts/pantheon-gateway"
        stage.LAYOUT = stage.OUT / "oci"
        stage.BLOBS = stage.LAYOUT / "blobs/sha256"
    stage.require(re.fullmatch("gw[0-9]{1,2}", tag), "bad tag")
    stage.verify()
    dst = stage.OUT / (tag+".tar")
    source = stage.ROOT.parent / "05/artifacts/cpu-trials.tar"
    stage.regular(source, 46868480, CPU)
    deadline = time.monotonic()+80
    total = 0
    with tarfile.open(dst, "x:") as tar:
        def add(name, body):
            nonlocal total
            stage.guard(deadline)
            entry = tarfile.TarInfo(name)
            entry.mode = 0o755 if name in {"run.sh","llama-server"} else 0o644
            if isinstance(body, bytes):
                entry.size = len(body)
                tar.addfile(entry, BytesIO(body))
            else:
                entry.size = body.stat().st_size
                with body.open("rb") as f:
                    tar.addfile(entry, f)
            total += (entry.size + 4095) // 4096 * 4096
        add("run.sh", b"exec /usr/bin/python3 -IB /opt/hx/guest_route.py\n")
        route = (HERE / ("guest_job_route.py" if job else "guest_route.py")).read_bytes().replace(b"\r\n", b"\n")
        compile(route, "guest_route.py", "exec")
        add("guest_route.py", route)
        if job:
            if tag in ("gw7", "gw9"):
                add("notes.json", json.dumps(batch, sort_keys=True).encode())
                add("guest_notes.py", (HERE / "guest_notes.py").read_text().encode())
            add("decision.json", json.dumps(decision, sort_keys=True).encode())
            add("g1_job.py", (HERE / "g1_job.py").read_text().encode())
        with tarfile.open(source) as cpu:
            for member in cpu:
                if member.name in ("run.sh", "trials.py"):
                    continue
                if member.name.startswith("libggml-cpu-") and member.name not in ("libggml-cpu-haswell.so", "libggml-cpu-x64.so"):
                    continue
                add(member.name, cpu.extractfile(member).read())
        for name, digest in CACHE.items():
            b = (Path("D:/Plans/hexGenieOS/runtime/tiktoken-cache") / name).read_bytes()
            stage.require(sha256(b).hexdigest()==digest, "cache drift")
            add("tiktoken/"+name,b)
        for blob in sorted(stage.LAYOUT.rglob("*")):
            if blob.is_file():
                add(blob.relative_to(stage.OUT).as_posix(), blob)
    free = 3500 * 1024**2 - total - 2793675776
    stage.require(free > 1024**2 and dst.stat().st_size < 1024**3, "payload exceeds guest RAM")
    import hashlib
    with dst.open("rb") as stream:
        print(hashlib.file_digest(stream,"sha256").hexdigest(), dst.stat().st_size, free)


if __name__ == "__main__":
    build(sys.argv[1], job="--job" in sys.argv)
