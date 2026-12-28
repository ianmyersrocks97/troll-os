"""LM Studio team members that need the card to themselves (or sit beside the everyday model), for HIVE's GPU owner (hive.gpu_swap).

Same contract as scaffold.gateway.big_model: `start|stop|status <model id> <context>`, plus `drop <model id>` for a small model loaded beside.
`start` unloads the everyday model (refusing any other tenant, untouched), loads the member with one slot and requires one real reply; `stop`
unloads it and restores the everyday model. Only a model this helper loaded is ever unloaded by `stop`.

  python -m scaffold.gateway.lms_lane start|stop|status|drop [model] [context]   (use the pinned runtime python: psutil)
"""
import json
import os
import sys
from pathlib import Path

from scaffold.gateway import big_model, vram_swap

STATE_NAME = "hexgenie-lms-lane.json"
COMMIT_FLOOR = 5 * 2**30    # left over after the load; card memory counts as commit too, so the whole file size is the need


def _state_path():
    return Path(big_model.declaration()[0]["data_path"]) / STATE_NAME


def _loaded():
    """{identifier: row} of what LM Studio holds right now (read-only)."""
    return {r.get("identifier"): r for r in big_model.lms_loaded()}


class ModelMissing(big_model.Refused):
    """A valid inventory does not list the requested model."""


class LowCommit(big_model.Refused):
    """Windows cannot safely commit the weights plus working space."""


def _check_commit(model, comes_back=0):
    """Use the larger of the inventory and the model-specific floor, including the projector. comes_back: what unloading the everyday model is about to free."""
    from .creator import COMMIT_GIB
    inventory = json.loads(vram_swap._run_lms("ls", "--json"))
    if not isinstance(inventory, list) or any(not isinstance(r, dict) for r in inventory):
        raise RuntimeError("Invalid LM Studio inventory")
    matches = [r.get("sizeBytes") for r in inventory if r.get("modelKey") == model]
    if not matches:
        raise ModelMissing(f"LM Studio does not have {model}")
    if any(type(size) is not int or size <= 0 for size in matches):
        raise RuntimeError("No reliable size in the local model inventory")
    required = max(max(matches) + COMMIT_FLOOR, COMMIT_GIB.get(model, 0) << 30)
    free = big_model.available_commit() + comes_back
    if free < required:
        raise LowCommit(f"{free / 2**30:.1f} GiB commit free, {model} needs {required / 2**30:.1f} GiB")


def _answer(model):
    message = big_model._complete(big_model.EVERYDAY_URL, model, big_model.COMPLETION_TIMEOUT_S).get("message") or {}
    if not (message.get("content") or message.get("reasoning_content") or message.get("reasoning")):
        raise RuntimeError(f"{model} answered with an empty completion")


def _restore(model, path):
    """Unload our member and give the everyday model back; the state file stays until both are done."""
    if model in _loaded():
        vram_swap._run_lms("unload", model)
    big_model.restore_everyday()
    path.unlink(missing_ok=True)


def start(model, context):
    path = _state_path()
    with vram_swap.tenant_lock():
        if (path.exists() or big_model._state_path(big_model.declaration()[0]).exists()
                or path.with_name("hexgenie-media-lane.json").exists()):
            raise big_model.Refused("another member holds the card or was not cleanly stopped; run `stop` first")
        if model == vram_swap.INCIDENT_MODEL:
            raise big_model.Refused("that is the everyday model")
        vram_swap._check_priority()
        from .creator import CARD_MIB, OFFLOAD
        need = CARD_MIB.get(model, 0)
        if need:
            need += 2048
            # Only a first look, so that nothing is unloaded in vain; without the everyday model's own memory it refused on a quiet PC. The check after unloading decides.
            _check_commit(model, _loaded().get(vram_swap.INCIDENT_MODEL, {}).get("sizeBytes") or 0)
            sample = vram_swap.sample_vram_mib()
            if (not sample or sample.get("total_mib", 0) < need or
                    (sample.get("free_mib", 0) < need and not _loaded())):
                raise big_model.Refused("Not enough GPU headroom for this model.")
        state = {"model": model, "owner": os.environ.get("HIVE_SWAP_OWNER")}   # None = by hand
        big_model._save(path, state)   # from here on `stop` can restore, even if this process dies
        try:
            vram_swap.unload_lmstudio()
        except BaseException:
            path.unlink()   # someone else's tenant: nothing was unloaded
            raise
        try:
            _check_commit(model)
            if need and vram_swap._wait_for_free(need)["free_mib"] < need:
                raise big_model.Refused("The GPU reserve is in use.")
            split = ("--gpu", OFFLOAD[model]) if model in OFFLOAD else ()
            vram_swap._run_lms("load", model, "-c", str(int(context)), "--parallel", "1", "-y", *split)
            if need and vram_swap.sample_vram_mib()["free_mib"] < 2048:
                raise big_model.Refused("Loading this model consumed the GPU reserve.")
            _answer(model)
        except BaseException:
            _restore(model, path)   # raises, and keeps the state file, when the everyday model cannot be restored
            raise


def _stop_locked(expected=None):
    """Caller holds the common tenant lock from lane selection through recovery."""
    path = _state_path()
    if not path.exists():
        big_model.say("nothing was loaded by this helper; nothing to stop")
        return
    model = json.loads(path.read_text(encoding="utf-8"))["model"]
    if expected is not None and expected != model:
        raise big_model.Refused("The active model changed. Check the current status before stopping it.")
    _restore(model, path)


def stop():
    with vram_swap.tenant_lock():
        _stop_locked()


def drop(model):
    """Unload a member that was loaded beside the everyday model."""
    with vram_swap.tenant_lock():
        if model == vram_swap.INCIDENT_MODEL:
            raise big_model.Refused("the everyday model is not dropped")
        if model in _loaded():
            vram_swap._run_lms("unload", model)


def status(model=None):
    """Read-only. `port_open` = a member is up although this helper has no record of starting it (someone loaded it by hand)."""
    path = _state_path()
    saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    problems, rows = [], {}
    try:
        rows = _loaded()
    except (OSError, ValueError, RuntimeError) as exc:
        problems.append(f"LM Studio inventory unavailable: {exc}")
    if model:
        by_hand = not saved and model in rows
    else:
        by_hand = not saved and any(i != vram_swap.INCIDENT_MODEL and r.get("type") != "embedding" for i, r in rows.items())
    name = saved.get("model") or model
    if saved and name not in rows:
        problems.append(f"{name} is not loaded")
    if saved and model and name != model:
        problems.append(f"this helper holds {name}, not {model}")
    return {"lane": "lms", "started": bool(saved), "pids": [], "owner": saved.get("owner"), "port_open": by_hand,
            "loaded": model in rows, "lm_studio": list(rows), "healthy": (not problems) if saved or by_hand else None, "problems": problems}


def main(argv=None):
    command, *rest = (argv if argv is not None else sys.argv[1:]) or ["status"]
    try:
        if command == "status":
            report = status(*rest[:1])
            print(json.dumps(report, indent=2))
            return 1 if report["healthy"] is False else 0
        if command == "start":
            start(rest[0], rest[1])
        elif command == "stop":
            stop()
        elif command == "drop":
            drop(rest[0])
        else:
            print("usage: python -m scaffold.gateway.lms_lane start|stop|status|drop [model] [context]", file=sys.stderr)
            return 2
    except (RuntimeError, OSError, IndexError) as exc:      # Refused and GpuBusy are RuntimeErrors
        big_model.say(f"failed: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
