"""Hardened X51 / B21 static policy test (W4-5).

Verifies that the forbidden-word check catches the Master Engine Plan §3 patience
multiplier / credit / kiln-timer / coin / interruption-penalty / currency-token
phrases while allowing legitimate auth and model token strings.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

FORBIDDEN_X51_B21_RE = re.compile(
    r"\bstreaks?\b|streakCount|\bcountdowns?\b|\bbadges?\b|\bfomo\b|\bleaderboards?\b|\btroph(?:y|ies)\b|\bachievements?\b"
    r"|daily bonus|limited time|act now|don't miss|last chance|hurry"
    r"|\bmultipliers?\b|patience[_ ]?multiplier|patienceMultiplier"
    r"|\b(?:patience\s+)?credits?\b|patienceCredits|\bcoins?\b|\bkiln[_ -]?timers?\b|kilnTimer"
    r"|\blost[_ ]?bonus\b|lostBonus|\bbonus[_ ]?lost\b|\bforfeit(?:ed)?\s+(?:bonus|reward|progress)\b"
    r"|\binterruption[_ ]?penalt(?:y|ies)\b|interruptionPenalty"
    r"|(?:reward|bonus|earn(?:ed)?|spend|spent|balance|collect(?:ed)?|award(?:ed)?"
    r"|patience|game|play|virtual)(?:\s+[\d,]+)?\s+tokens?\b"
    r"|\btokens?\s+(?:earned|spent|balance|reward|shop|store|wallet|price|cost)\b",
    re.IGNORECASE,
)

# UI panels additionally ban "xp" (personal XP is only permitted inside /api/play).
FORBIDDEN_UI_EXTRA_RE = re.compile(r"\bxp\b", re.IGNORECASE)

_PLAN_S3_BAD = (
    "Patience multiplier 2.5x",
    "multipliers",
    "patience_multiplier",
    "patienceMultiplier",
    "Patience credits",
    "patienceCredits",
    "Kiln Timer",
    "kilnTimer",
    "kiln-timer",
    "earn tokens",
    "earned 5 tokens",
    "earn 1,000 tokens",
    "100 coins",
    "lost bonus",
    "lostBonus",
    "bonus lost",
    "bonus_lost",
    "interruption penalty",
    "interruptionPenalty",
    "forfeited bonus",
    "3-day streak",
    "streaks",
    "streakCount",
    "badges",
    "limited time offer",
    "daily bonus",
)

_ALLOWED_TECH_TOKENS = (
    "X-HG-Token",
    "session token",
    "lease_token",
    "model token budget",
    "prompt tokens",
    "max_tokens",
    "bearer token",
    "csrf token",
)


@pytest.mark.parametrize("phrase", _PLAN_S3_BAD)
def test_x51_regex_catches_forbidden_phrases(phrase: str) -> None:
    assert FORBIDDEN_X51_B21_RE.search(phrase), f"should reject: {phrase!r}"


@pytest.mark.parametrize("phrase", _ALLOWED_TECH_TOKENS)
def test_x51_regex_allows_legitimate_auth_and_model_tokens(phrase: str) -> None:
    assert not FORBIDDEN_X51_B21_RE.search(phrase), f"should allow: {phrase!r}"


def _strip_python_doc_comments_for_play_check(text: str) -> str:
    # Check active user-facing code/strings while skipping explanatory policy words in docstrings
    # that describe what is forbidden (e.g. "There are no tokens").
    lines = []
    for line in text.splitlines():
        low = line.strip().lower()
        if low.startswith("#"):
            continue
        lines.append(line)
    return "\n".join(lines)


def test_ui_panels_and_games_catalog_pass_x51_policy() -> None:
    ui_targets = (
        REPO_ROOT / "scaffold/interface/genesis/focus11-panels.mjs",
        REPO_ROOT / "scaffold/interface/genesis/ops-panels.mjs",
    )
    for path in ui_targets:
        text = path.read_text(encoding="utf-8")
        hit = FORBIDDEN_X51_B21_RE.search(text)
        assert hit is None, f"{path}: forbidden X51/B21 term {hit.group(0)!r}"
        xp_hit = FORBIDDEN_UI_EXTRA_RE.search(text)
        assert xp_hit is None, f"{path}: forbidden UI term {xp_hit.group(0)!r}"

    games_text = (REPO_ROOT / "scaffold/play/games.json").read_text(encoding="utf-8")
    ghit = FORBIDDEN_X51_B21_RE.search(games_text)
    assert ghit is None, f"games.json: forbidden term {ghit.group(0)!r}"

    # Scan play engine & routes_ops string literals / runtime code (excluding "no tokens"/"no multiplier" prose in module docstrings).
    play_src = _strip_python_doc_comments_for_play_check(
        (REPO_ROOT / "scaffold/play/engine.py").read_text(encoding="utf-8")
    )
    # Strip leading module docstring only.
    if play_src.startswith('"""'):
        end = play_src.find('"""', 3)
        if end != -1:
            play_src = play_src[end + 3 :]
    play_body = re.sub(r'"""[\s\S]*?"""', "", play_src)
    phit = FORBIDDEN_X51_B21_RE.search(play_body)
    assert phit is None, f"play/engine.py: forbidden term {phit.group(0)!r}"

    ops_router = REPO_ROOT / "scaffold/coordinator/routes_ops.py"
    if ops_router.exists():
        ops_src = _strip_python_doc_comments_for_play_check(ops_router.read_text(encoding="utf-8"))
        ohit = FORBIDDEN_X51_B21_RE.search(ops_src)
        assert ohit is None, f"routes_ops.py: forbidden term {ohit.group(0)!r}"

    play_router = REPO_ROOT / "scaffold/coordinator/routes_play.py"
    rp_src = _strip_python_doc_comments_for_play_check(play_router.read_text(encoding="utf-8"))
    if rp_src.startswith('"""'):
        end = rp_src.find('"""', 3)
        if end != -1:
            rp_src = rp_src[end + 3 :]
    rp_body = re.sub(r'"""[\s\S]*?"""', "", rp_src)
    rphit = FORBIDDEN_X51_B21_RE.search(rp_body)
    assert rphit is None, f"routes_play.py: forbidden term {rphit.group(0)!r}"
