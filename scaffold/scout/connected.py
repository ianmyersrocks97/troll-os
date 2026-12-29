"""Which abilities run on a model the Model Scout keeps. To connect another one, add its id here.

The ability brings the picture or text and checks the answer. Which model, whether it may be
used and the sealed offline run stay with the Scout, so there is one signed history to trust.
"""
from __future__ import annotations

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P1"
CONNECTED = frozenset(f"HIVE-{n}" for n in (*range(663, 671), *range(716, 721)))
_desk = None


def serve(desk):
    """The app hands over its Scout at start-up. Without one there is no kept model."""
    global _desk
    _desk = desk


def listed(need):
    """Metadata only. No hashing or loading weights during a technology inventory."""
    if need not in CONNECTED or _desk is None:
        return None
    return _desk.in_use(need) is not None


def missing(need):
    """Why a connected ability cannot run right now, or None. Looked up each time, never remembered."""
    if need not in CONNECTED:
        return None
    why = "The Model Scout is not running here." if _desk is None else _desk.unusable(need)
    return why and "This needs an AI model kept by the Model Scout. " + why


def ask(need, case, scratch, stop):
    """(what the kept model said about one case, the model's signed entry)."""
    from scaffold.capabilities.core import Blocked
    from scaffold.creative.design import ActionError

    if why := missing(need):
        raise Blocked(why)
    try:
        return _desk.answer(need, case, scratch, stop)
    except ActionError as exc:
        raise Blocked(str(exc)) from None
