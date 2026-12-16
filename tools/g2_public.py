"""Public-only Pantheon evaluation. No private corpus or inference access."""
from hashlib import sha256
from importlib import metadata
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PACKET = Path("ledger/overseer/packets/HX-MASTER/a1")
KIT = "cbd5e67a7b354c2d5bdc89915f0c8f787e08545a3cf264e0d0b3df579865a75d"
DATASET = "d67dcc9d8f95a9e22453016f28fb99fba8cf17b1d32f6f4dee739c5b6e7fd61c"
PINS = {
    "policy": "c105c7f47a8ffc8002e009be3ac72753290008eadcfee1b68b86eb99ef87ce6a",
    "implementation": "2c4fc9ddf5aa52eee8ea50c48259aba7866ddeac123b7740223a804d9305d94f",
    "runner": "6eb2da30861d2776cdecbff1d2c11e739834e2ca66153dcbefb1e41e32348474",
    "rule": sha256(b"correction").hexdigest(),
}


def require(ok):
    if not ok:
        raise ValueError("evaluation evidence refused")


def check_stop():
    require(not any(os.path.lexists(ROOT / d / "STOP")
                    for d in (".", "ledger/overseer", PACKET)))


def public_baseline():
    """Freeze all 100 public examples in source order. No training or tuning."""
    dist = metadata.distribution("inspect-ai")
    require(dist.version == "0.3.297")
    path = dist.locate_file("inspect_ai/dataset/_examples/theory_of_mind.jsonl")
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == DATASET)
    from inspect_ai import Task, eval
    from inspect_ai.dataset import MemoryDataset, Sample
    from inspect_ai.scorer import match
    from inspect_ai.solver import solver

    @solver
    def first_location():
        async def solve(state, generate):
            check_stop()
            location = re.search(r"\bis in the (\w+)\.", state.input_text)
            state.output.completion = location.group(1) if location else "UNKNOWN"
            return state
        return solve

    rows = [json.loads(line) for line in raw.splitlines()]
    samples = [Sample(id=i, input=r["input"][0]["content"], target=r["target"])
               for i, r in enumerate(rows, 1)]
    require(len(samples) == 100)
    task = Task(dataset=MemoryDataset(samples), solver=first_location(),
                scorer=match(location="exact", ignore_case=False))
    with tempfile.TemporaryDirectory() as logs:
        log, = eval(task, display="none", log_dir=logs, model="mockllm/model")
        require(log.status == "success" and len(log.samples) == len(samples))
        require(all(not s.error and len(s.scores) == 1 for s in log.samples))
        values = [next(iter(s.scores.values())).value for s in log.samples]
        require(set(values) <= {"C", "I"})
        return dict(dataset="inspect_ai/theory_of_mind", version=dist.version,
                    source_sha256=DATASET, count=len(samples), exact=values.count("C"),
                    distinct_inputs=len({s.input for s in samples}),
                    baseline="first explicit object location", model_calls=0)


def rehearsal():
    """Use archived bytes. The current tree can have different line endings."""
    kit = ROOT / "receipts/W25-custodian-s14.zip"
    require(sha256(kit.read_bytes()).hexdigest() == KIT)
    with tempfile.TemporaryDirectory(dir=ROOT / "runtime", prefix="g2-public-") as tmp:
        with ZipFile(kit) as archive:
            hashes = archive.read("SHA256SUMS").decode().splitlines()
            require(len(hashes) == 23)
            for line in hashes:
                digest, name = line.split("  ", 1)
                require(sha256(archive.read(name)).hexdigest() == digest)
                archive.extract(name, tmp)
        check_stop()
        require(Path(tmp).drive.lower() == "d:")
        cmd = ["wsl.exe", "-d", "hexgenie", "-u", "hexgenie", "--cd",
               "/mnt/d/" + Path(tmp).as_posix()[3:], "--exec", "/usr/bin/python3",
               "-IB", (PACKET / "custodian.py").as_posix(), "--rehearse"]
        proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=90)
        require(proc.returncode == 0)
        result = json.loads(proc.stdout)
        require(result == json.loads((ROOT / PACKET / "custodian-test.json").read_bytes())[0]["out"])
        return dict(kit_sha256=KIT, files=len(hashes), result=result)


if __name__ == "__main__":
    check_stop()
    require(sys.flags.isolated and sys.dont_write_bytecode)
    require(sys.argv[1:] in (["public"], ["rehearse"]))
    result = rehearsal() if sys.argv[1] == "rehearse" else public_baseline()
    check_stop()
    print(json.dumps(result, indent=2))
