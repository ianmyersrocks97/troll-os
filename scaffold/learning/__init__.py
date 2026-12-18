"""Focus 5 learning lane: recursive correction-learning loop (Rank 6) and adaptive tutor (Ranks 17/18, H8 4A/4B)."""
from __future__ import annotations

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

from .recursive_loop import (  # noqa: E402
    Correction,
    Decision,
    Recipe,
    RecursiveLearner,
    SealedHoldout,
    Signer,
    optimize_recipe,
    split_corrections,
)
from .tutor_engine import AnkiConnectAdapter, ScaffoldLedger, TutorSession, verify_answer  # noqa: E402

__all__ = [
    "AnkiConnectAdapter", "Correction", "Decision", "Recipe", "RecursiveLearner", "ScaffoldLedger",
    "SealedHoldout", "Signer", "TutorSession", "optimize_recipe", "split_corrections", "verify_answer",
]
