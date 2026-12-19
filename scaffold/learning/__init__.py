"""Focus 5 learning lane: recursive correction-learning loop (Rank 6) and adaptive tutor (Ranks 17/18, H8 4A/4B).

Exports are loaded lazily (PEP 562) so submodules with zero numpy/optuna dependencies
(such as router_dataset and learned_router) import cleanly on offline Debian 13 Python 3.13.
"""
from __future__ import annotations

import importlib

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "Correction": (".recursive_loop", "Correction"),
    "Decision": (".recursive_loop", "Decision"),
    "Recipe": (".recursive_loop", "Recipe"),
    "RecursiveLearner": (".recursive_loop", "RecursiveLearner"),
    "SealedHoldout": (".recursive_loop", "SealedHoldout"),
    "Signer": (".recursive_loop", "Signer"),
    "optimize_recipe": (".recursive_loop", "optimize_recipe"),
    "split_corrections": (".recursive_loop", "split_corrections"),
    "AnkiConnectAdapter": (".tutor_engine", "AnkiConnectAdapter"),
    "ScaffoldLedger": (".tutor_engine", "ScaffoldLedger"),
    "TutorSession": (".tutor_engine", "TutorSession"),
    "verify_answer": (".tutor_engine", "verify_answer"),
}

__all__ = [
    "AnkiConnectAdapter", "Correction", "Decision", "Recipe", "RecursiveLearner", "ScaffoldLedger",
    "SealedHoldout", "Signer", "TutorSession", "optimize_recipe", "split_corrections", "verify_answer",
]


def __getattr__(name: str):
    if name in _LAZY_EXPORTS:
        submod, attr = _LAZY_EXPORTS[name]
        mod = importlib.import_module(submod, __name__)
        val = getattr(mod, attr)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
