"""Only the authorized completion arm of frozen g1_worker_completion._run.

Keep the exact token preparation, transfer type, inherited locked handle,
AppContainer launch, native code, reply parser and cleanup checks.
"""
from pathlib import Path
import os
import secrets
import select
import socket
import tempfile

from .identity import inventory, need

inventory()
from ops import g1_worker as box, g1_worker_completion as cpu


def complete(grant):
    """A driver-owned one-shot grant. Never constructed from a wire request."""
    from .driver import _Grant

    need(type(grant) is _Grant, "missing host grant")
    name, packet, expected_id, day = grant.request()
    manifest, admission = box.verify()
    prepared = cpu.prepare(name, packet, expected_id, day)
    record = admission["models"][name]
    grant.check(name, packet, expected_id, day, record["sha256"], prepared[3].hex())
    cpu.headroom(cpu.MEMORY[name])
    box.RUNTIME.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=box.RUNTIME, prefix="g1-worker-") as folder:
        work = Path(folder)
        box.guard(work)
        path, size, digest = Path(record["path"]), record["size_bytes"], record["sha256"]
        env = box.environment(work)
        outside = work / "outside"
        outside.write_bytes(secrets.token_bytes(32))
        before = box.box.digest(outside)
        staged = box.stage(work, manifest, env)
        with cpu.locked_file(path, size, digest) as handle, box.profile(work, env) as sid, \
             socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(2)
            listener.settimeout(2)
            box.box.positive(listener)
            transfer = cpu._Transfer(name, "complete", prepared[0], handle)
            box.verify_stage(work, staged)
            cpu.headroom(cpu.MEMORY[name])
            box.guard(work)
            proof = grant.consume(staged["worker.exe"])
            need(type(proof) is dict and proof.get("worker_sha256") == staged["worker.exe"],
                 "launch grant denied")
            # The observer may have waited on a Notes child. Recheck inside
            # the locked GGUF scope immediately before the original launcher.
            box.verify_stage(work, staged)
            cpu.headroom(cpu.MEMORY[name])
            box.guard(work)
            grant.release()
            details, reply = box.launch(work, sid, env, staged, "complete", listener.getsockname()[1],
                                        transfer=transfer)
            need(not select.select([listener], [], [], 0.1)[0], "worker reached loopback")
            box.box.positive(listener)
            result = cpu.parse_reply(name, "complete", reply, prepared)
            box.verify_stage(work, staged)
            need(before == box.box.digest(outside) and not os.path.lexists(work / "attempt"),
                 "outside modified")
    need(not os.path.lexists(work), "worker files remain")
    return dict(result, **details, **proof, artifact_sha256=digest, appcontainer=True, capabilities=0,
                process_limit=1, cpu_rate_percent=box.CPU//100, worker_connections=0,
                child_launch="denied", input_write="denied", outside_read="denied",
                outside_write="denied", cleanup=True)
