"""HIVE policy binding for the single public W14 CPU probe. No general model seat."""
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scaffold.runner.stage_receipt import _gateway_module

JOB = "HX-G1-CPU"
ALIAS = "local-second"


def authorize(note_ids=(), *, combined=False):
    module = _gateway_module()
    scratch = ROOT / "artifacts"
    scratch.mkdir(exist_ok=True)
    if scratch.resolve() != scratch:
        raise PermissionError("indirect policy scratch")
    with tempfile.TemporaryDirectory(dir=scratch) as tmp:
        folder = Path(tmp)
        config = folder / "policy.yaml"
        config.write_text(json.dumps(dict(policy_version=1, mode="enforce", models={
            ALIAS: dict(provider="litellm", endpoint="http://127.0.0.1:4000/v1",
                        default_available=True, verified=False,
                        context_window_tokens=4096, output_reserve_tokens=16)})))
        policy = module.ContextPolicy(config, folder)
        gateway = module.DecisionGateway(policy)
        request = dict(kind="MODEL_ROUTE", task_id=JOB, candidates=[ALIAS], requested_tokens=36)
        def deny(**changes):
            if gateway.decide(request | changes).outcome != "BLOCKED":
                raise PermissionError("negative control failed")
        deny(candidates=["unallocated"])
        deny(requested_tokens=4096)
        stop = folder / "STOP"
        stop.touch()
        deny()
        stop.unlink()
        decision = gateway.decide(request).enforce()
        if policy.dry_run or decision.outcome != ALIAS or (ROOT / "STOP").exists():
            raise PermissionError("route held")
        if note_ids:
            from notes_policy import requests
            if note_ids != tuple(row["work_id"] for row in requests()):
                raise PermissionError("outside frozen notes")
            approved = [gateway.decide(request | dict(task_id=job, requested_tokens=192)).enforce().as_dict()
                    for job in note_ids]
            return (decision.as_dict(), approved) if combined else approved
        return decision.as_dict()


if __name__ == "__main__":
    print(json.dumps(authorize()))
