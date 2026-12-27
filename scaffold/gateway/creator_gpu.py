"""Recoverable parent-owned GPU time for an approved, one-shot creator job.

The Coordinator holds the existing tenant lock and supervises the worker's job
object. The worker checks model admission and input first. Only then may it ask
for the card. A killed worker therefore cannot skip restoration of the desktop
model. Recovery never targets a PID, model or alias provided in a user prompt.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
import re
import uuid

from scaffold.capabilities.core import Blocked, RecoveryRequired
from . import big_model, creator, lms_lane, media_lane, vram_swap as vram

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


def _identity(engine, key, restore):
    return {"model": engine, "owner": "creator-" + key, "creator_lease": 1,
            "alias": ("hive-job-" + key if creator.ENGINES[engine][0] == "vision" else None),
            "restore": restore, "procs": []}


def _write(path, state):
    # The state is shared with existing HIVE swap tools. Never replace an
    # existing claim, even if it appeared after _check_lanes().
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name("." + state["owner"] + ".new")
    with staged.open("x", encoding="utf-8") as stream:
        try:
            json.dump(state, stream)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            staged.unlink(missing_ok=True)
            raise
    try:
        os.link(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def _ours(path, state):
    if path.is_symlink() or media_lane._read(path) != state:
        raise Blocked(creator.ERRORS["cleanup"])


def _retire(path, state):
    _ours(path, state)
    path.unlink()


def _validated(state):
    engine, owner, restore = (state.get(k) for k in ("model", "owner", "restore"))
    if (not isinstance(owner, str) or not re.fullmatch("creator-[0-9a-f]{32}", owner)
            or not isinstance(engine, str) or engine not in creator.CARD_MIB
            or type(restore) is not bool or type(state.get("creator_lease")) is not int
            or state != _identity(engine, owner[8:], restore)):
        raise Blocked(creator.ERRORS["cleanup"])
    return engine, state["alias"], restore


def status(state):
    """A reservation alone cannot prove a model is loaded or working."""
    report = {"lane": "creator", "started": True, "owner": None, "port_open": False,
              "loaded": False, "pids": [], "healthy": False, "problems": []}
    try:
        engine, alias, restore = _validated(state)
    except Blocked:
        report["problems"].append("Invalid creator reservation. Recovery is blocked.")
        return report
    report.update(model=engine, alias=alias, restore=restore, owner=state["owner"])
    report["problems"].append("Creator reservation in use or awaiting recovery. After the job ends, "
                              "run media_lane stop " + engine + " if this reservation remains.")
    if alias:
        try:
            current = lms_lane._loaded().get(alias)
            report["loaded"] = current is not None and current.get("modelKey") == engine
            if current is not None and not report["loaded"]:
                report["problems"].append("The reserved alias belongs to another model.")
        except (ValueError, OSError, RuntimeError, AttributeError, TypeError):
            report["problems"].append("LM Studio inventory unavailable.")
    return report


def _restore(path, state):
    """Under tenant_lock, after child teardown. Keep the record on uncertainty."""
    _ours(path, state)
    engine, alias, restore = _validated(state)
    if alias:
        live = lms_lane._loaded()
        item = live.get(alias)
        if item is not None:
            if item.get("modelKey") != engine:
                raise Blocked(creator.ERRORS["cleanup"])
            _ours(path, state)
            vram._run_lms("unload", alias)
            if alias in lms_lane._loaded():
                raise Blocked(creator.ERRORS["cleanup"])
    if restore:
        live = big_model.lms_loaded()
        if live == []:
            minimum = media_lane.RESTORE_FREE_MIB
            if vram._wait_for_free(minimum)["free_mib"] < minimum:
                raise Blocked(creator.ERRORS["cleanup"])
            _ours(path, state)
            if big_model.lms_loaded() != []:
                raise Blocked(creator.ERRORS["cleanup"])
            vram.restore_lmstudio()
            live = big_model.lms_loaded()
        if not vram.restorable(live):
            raise Blocked(creator.ERRORS["cleanup"])
        # A runtime listing alone does not prove that the original model can answer.
        lms_lane._answer(vram.INCIDENT_MODEL)
    _retire(path, state)


def recover(path, state):
    try:
        _restore(path, state)
    except Exception:
        raise RecoveryRequired(creator.ERRORS["cleanup"]) from None


@contextmanager
def lease(engine, stop):
    """Allow only a free card or the admitted, idle, exactly restorable model."""
    if engine not in creator.CARD_MIB or not media_lane._engine(engine)[1]:
        raise Blocked(creator.ERRORS["approval"])
    try:
        with vram.tenant_lock():
            vram._check_lanes()
            vram._check_priority()
            if stop():
                raise InterruptedError
            need = creator.CARD_MIB[engine] + 2048
            sample = vram.sample_vram_mib()
            if (sample["total_mib"] < need or
                    big_model.available_commit() < creator.COMMIT_GIB[engine] << 30):
                raise Blocked(creator.ERRORS["memory"])
            rows = big_model.lms_loaded()
            if rows == [] and sample["free_mib"] < need:
                raise Blocked(creator.ERRORS["busy"])
            if rows != [] and not vram.restorable(rows):
                raise Blocked(creator.ERRORS["busy"])
            path = media_lane._data_dir() / media_lane.GPU_STATE
            state = _identity(engine, uuid.uuid4().hex, bool(rows))
            if stop():
                raise InterruptedError
            _write(path, state)
            retired = False
            try:
                if rows:
                    try:
                        if stop():
                            raise InterruptedError
                        # This helper repeats the inventory and priority check
                        # immediately before unloading only the exact incumbent.
                        if vram.unload_lmstudio() is False:
                            raise vram.GpuBusy("Desktop inventory changed")
                    except (vram.GpuBusy, InterruptedError):
                        _retire(path, state)
                        retired = True
                        raise
                if stop():
                    raise InterruptedError
                if vram._wait_for_free(need)["free_mib"] < need or big_model.lms_loaded() != []:
                    raise Blocked(creator.ERRORS["busy"])
                vram._check_priority()
                _ours(path, state)
                if stop():
                    raise InterruptedError
                yield state["owner"]
            finally:
                if not retired:
                    recover(path, state)
    except (Blocked, InterruptedError):
        raise
    except vram.GpuBusy:
        raise Blocked(creator.ERRORS["busy"]) from None
    except (OSError, KeyError, ValueError, RuntimeError):
        raise Blocked(creator.ERRORS["service"]) from None
