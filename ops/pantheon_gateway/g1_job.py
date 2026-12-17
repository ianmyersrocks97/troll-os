"""One public, exact-answer CPU job inside the disposable W14 guest."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

JOB = "HX-G1-CPU"
QUESTION = "What is 2 + 2? Reply with only the digit."
BACKENDS = ("a2-nanbeige", "openai/a2-nanbeige")
ALIASES = BACKENDS + ("local-second", "hive-default")
DECISION = "3dd0d07358fe34f1474da429aeb5f5e146eabbe434754e2daaa29afa9d46e534"


def wait_for_backend(backend, query, token, window):
    """Retry only transient failures of the read-only health probe during cold start."""
    deadline = time.monotonic() + window
    while backend.poll() is None:
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("CPU readiness window exhausted")
        try:
            result = query("/health", key=token, timeout=min(5, left))
        except (ConnectionRefusedError, ConnectionResetError, TimeoutError):
            result = {}
        if result.get("status") == "ok" and time.monotonic() < deadline:
            return
        time.sleep(min(.1, max(0, deadline - time.monotonic())))
    raise RuntimeError("CPU backend exited during startup")


def validate(data, alias, *, measured=None):
    name = data.get("model")
    header = data.get("_served_by")
    witnessed = type(measured) is int and 0 < measured <= 16
    if name not in (*BACKENDS, alias) or (name == alias and header not in BACKENDS and not witnessed):
        raise ValueError("unconfirmed backend")
    if header and header not in BACKENDS and not (witnessed and header == alias):
        raise ValueError("backend conflict")
    choices = data["choices"]
    if len(choices) != 1 or choices[0]["message"]["content"].strip() != "4":
        raise ValueError("wrong answer")
    usage = data["usage"]
    count = usage["completion_tokens"]
    if usage["prompt_tokens"] != 36 or type(count) is not int or not 1 <= count <= 16:
        raise ValueError("token budget")
    return dict(work_id=JOB, decision=DECISION, question=QUESTION, answer="4",
                route=alias, model=name, served_by=header, usage=usage)


def save(folder, record):
    path = folder / (JOB + ".json")
    raw = json.dumps(record, sort_keys=True).encode()
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    subprocess.run([sys.executable, "-IB", __file__, str(path), hashlib.sha256(raw).hexdigest()],
                   timeout=5, check=True, env={"LANG":"C.UTF-8"})
    try:
        path.open("xb").close()
    except FileExistsError:
        return
    raise RuntimeError("duplicate accepted")


if __name__ == "__main__":
    raw = Path(sys.argv[1]).read_bytes()
    data = json.loads(raw)
    if (hashlib.sha256(raw).hexdigest() != sys.argv[2] or data["work_id"] != JOB
            or data["decision"] != DECISION or data["question"] != QUESTION or data["answer"] != "4"):
        raise SystemExit(2)
