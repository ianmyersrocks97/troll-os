"""Local workstation model calls in a temporary workspace under a process lease."""
from __future__ import annotations

import json
import subprocess
import tempfile
import time
from pathlib import Path

from scaffold.capabilities.core import Blocked, confined
from scaffold.capabilities.execution import cancelled, stopped
from . import creator

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
EMBEDDER = "text-embedding-nomic-embed-text-v1.5"
BIG = "qwen4-35b-a3b-nvfp4"


def _run(engine, data, folder):
    stopped(cancelled)
    with tempfile.TemporaryDirectory(prefix="infer-",dir=folder) as work:
        root = Path(work).resolve()
        file = root / "request.json"
        file.write_text(json.dumps({"engine":engine,"input":data},allow_nan=False),encoding="utf-8")
        until = time.monotonic()+600
        with creator.worker(root,creator.private_env(root),"inference_worker") as child:
            while child.poll() is None:
                if cancelled() or time.monotonic() > until:
                    (root/"cancel").touch()
                    try:
                        child.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        pass
                    stopped(cancelled)
                    raise Blocked(creator.ERRORS["timeout"])
                try:
                    child.wait(timeout=.15)
                except subprocess.TimeoutExpired:
                    pass
        if child.returncode:
            failure = root/"failure"
            code = failure.read_text("ascii") if failure.is_file() else "unavailable"
            if code=="large":
                raise Blocked("This probe needs a healthy, dedicated local Qwen4 Basalt session. No existing model was unloaded.")
            raise Blocked(creator.ERRORS.get(code,creator.ERRORS["run"]))
        stopped(cancelled)
        return json.loads(confined(root,"result.json").read_bytes())


def embeddings(query, documents, folder):
    return _run(EMBEDDER,{"query":query,"documents":documents},folder)


def large_trial(prompt,folder):
    return _run(BIG,{"prompt":prompt},folder)
