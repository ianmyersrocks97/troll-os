"""Focus 5 learning lane: recursive correction-learning loop (Rank 6) and adaptive tutor (Ranks 17/18, H8 4A/4B).

Exports are loaded lazily (PEP 562) so submodules with zero numpy/optuna dependencies
(such as router_dataset and learned_router) import cleanly on offline Debian 13 Python 3.13.
"""
from __future__ import annotations

import importlib

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

# Shared by lesson validation and the solver. Reading the menu requires no SymPy.
TUTOR_KINDS = ("linear", "quadratic", "derivative", "integral", "expand")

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
    "VALID_ACTIVITIES": (".trial_comparator", "VALID_ACTIVITIES"),
    "compare_against_null_arm": (".trial_comparator", "compare_against_null_arm"),
    "compare_topologies": (".trial_comparator", "compare_topologies"),
    "enforce_mode_activity": (".trial_comparator", "enforce_mode_activity"),
    "ComponentNode": (".recipe_graph", "ComponentNode"),
    "CyclicGraphError": (".recipe_graph", "CyclicGraphError"),
    "LockedPositionViolation": (".recipe_graph", "LockedPositionViolation"),
    "RecipeGraph": (".recipe_graph", "RecipeGraph"),
    "RecipeGraphRegistry": (".recipe_graph", "RecipeGraphRegistry"),
    "RecipeNotFoundError": (".recipe_graph", "RecipeNotFoundError"),
    "StaleRecipeError": (".recipe_graph", "StaleRecipeError"),
    "diff_recipes": (".recipe_graph", "diff_recipes"),
    "CompoundingCase": (".compounding_harness", "CompoundingCase"),
    "CompoundingGrantError": (".compounding_harness", "CompoundingGrantError"),
    "CompoundingHarnessStore": (".compounding_harness", "CompoundingHarnessStore"),
    "CompoundingRefused": (".compounding_harness", "CompoundingRefused"),
    "DOMAIN_COMPOUNDING_PROMOTE": (".compounding_harness", "DOMAIN_COMPOUNDING_PROMOTE"),
    "TransformRecipe": (".compounding_harness", "TransformRecipe"),
    "builtin_unseen_date_normalization_cases": (".compounding_harness", "builtin_unseen_date_normalization_cases"),
    "sign_compounding_grant": (".compounding_harness", "sign_compounding_grant"),
}

__all__ = [
    "AnkiConnectAdapter", "ComponentNode", "CompoundingCase", "CompoundingGrantError",
    "CompoundingHarnessStore", "CompoundingRefused", "Correction", "CyclicGraphError",
    "DOMAIN_COMPOUNDING_PROMOTE", "Decision", "LockedPositionViolation", "Recipe",
    "RecipeGraph", "RecipeGraphRegistry", "RecipeNotFoundError", "RecursiveLearner",
    "ScaffoldLedger", "SealedHoldout", "Signer", "StaleRecipeError", "TransformRecipe",
    "TutorSession", "VALID_ACTIVITIES", "builtin_unseen_date_normalization_cases",
    "compare_against_null_arm", "compare_topologies", "diff_recipes", "enforce_mode_activity",
    "optimize_recipe", "sign_compounding_grant", "split_corrections", "verify_answer",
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
