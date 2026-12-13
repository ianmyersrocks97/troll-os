"""Fixture materialization is VERIFY-only and has already completed.

Author recipes are intentionally stored outside model-builder worktrees.
Use existing dev fixtures; independent VERIFY receives the external root.
Do not recreate or move an existing holdout.
"""

if __name__ == "__main__":
    raise SystemExit("VERIFY-only author recipe is external; use the sealed fixture manifest")
