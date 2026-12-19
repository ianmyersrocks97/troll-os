"""Focus 16 — Deterministic Seeded Automated Playtest Harness (HIVE-398).

Validates a game project via ``validate_game_project`` and runs deterministic,
seeded grid-based playtest simulations with BFS reachability analysis, softlock
detection, collision-invariant checks, balance metrics, and bounded JSON replay
transcripts (with SHA-256 digests for determinism verification).
"""
from __future__ import annotations

import collections
import hashlib
import json
import math
import random
from typing import Any

from scaffold.game_forge.project_schema import validate_game_project

MAX_TICKS_CAP = 10000
DEFAULT_MAX_TICKS = 600
MAX_SEEDS = 32
MAX_REPLAY_STEPS = 200
MAX_GRID_DIM = 512
MAX_SEED_VALUE = 0x7FFFFFFF

_MOVES: tuple[tuple[str, int, int], ...] = (
    ("right", 1, 0),
    ("left", -1, 0),
    ("up", 0, -1),
    ("down", 0, 1),
)

_REACHABLE_EPSILON = 0.2
_UNREACHABLE_EPSILON = 0.8


def _require_int(
    value: Any,
    name: str,
    *,
    min_value: int | None = None,
    max_value: int | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer (bool not allowed)")
    if min_value is not None and value < min_value:
        raise ValueError(f"{name} must be >= {min_value}, got {value}")
    if max_value is not None and value > max_value:
        raise ValueError(f"{name} must be <= {max_value}, got {value}")
    return value


def _normalize_seeds(seed: int, seeds: list[int] | None) -> list[int]:
    if seeds is None:
        return [_require_int(seed, "seed", min_value=0, max_value=MAX_SEED_VALUE)]
    if not isinstance(seeds, list):
        raise ValueError("seeds must be a list of integers")
    if len(seeds) == 0:
        raise ValueError("seeds must not be empty")
    if len(seeds) > MAX_SEEDS:
        raise ValueError(f"seeds length {len(seeds)} exceeds MAX_SEEDS={MAX_SEEDS}")
    return [
        _require_int(item, f"seeds[{idx}]", min_value=0, max_value=MAX_SEED_VALUE)
        for idx, item in enumerate(seeds)
    ]


def _to_point(raw: Any, name: str, grid_w: int, grid_h: int) -> tuple[int, int]:
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        x = _require_int(raw[0], f"{name}[0]", min_value=0, max_value=grid_w - 1)
        y = _require_int(raw[1], f"{name}[1]", min_value=0, max_value=grid_h - 1)
        return (x, y)
    if isinstance(raw, dict) and "x" in raw and "y" in raw:
        x = _require_int(raw["x"], f"{name}.x", min_value=0, max_value=grid_w - 1)
        y = _require_int(raw["y"], f"{name}.y", min_value=0, max_value=grid_h - 1)
        return (x, y)
    raise ValueError(f"{name} must be a 2-element coordinate [x, y]")


def _to_point_list(raw: Any, name: str, grid_w: int, grid_h: int) -> list[tuple[int, int]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError(f"{name} must be a list of coordinates")
    return [
        _to_point(item, f"{name}[{idx}]", grid_w, grid_h)
        for idx, item in enumerate(raw)
    ]


def _bfs_distances(
    start: tuple[int, int],
    grid_w: int,
    grid_h: int,
    blocked: frozenset[tuple[int, int]],
) -> dict[tuple[int, int], int]:
    if not (0 <= start[0] < grid_w and 0 <= start[1] < grid_h) or start in blocked:
        return {}
    distances: dict[tuple[int, int], int] = {start: 0}
    queue: collections.deque[tuple[int, int]] = collections.deque([start])
    while queue:
        cx, cy = queue.popleft()
        next_dist = distances[(cx, cy)] + 1
        for _, dx, dy in _MOVES:
            nx, ny = cx + dx, cy + dy
            if not (0 <= nx < grid_w and 0 <= ny < grid_h):
                continue
            nxt = (nx, ny)
            if nxt in blocked or nxt in distances:
                continue
            distances[nxt] = next_dist
            queue.append(nxt)
    return distances


def _classify_difficulty(
    *,
    reachable: bool,
    completion_rate: float,
    par_ratio: float | None,
) -> str:
    if not reachable or completion_rate == 0.0:
        return "unwinnable"
    if par_ratio is not None:
        if par_ratio <= 0.6 and completion_rate == 1.0:
            return "trivial"
        if par_ratio <= 1.0 and completion_rate >= 0.9:
            return "easy"
        if par_ratio <= 1.6 and completion_rate >= 0.7:
            return "balanced"
        return "challenging"
    if completion_rate >= 0.9:
        return "easy"
    if completion_rate >= 0.7:
        return "balanced"
    return "challenging"


def _simulate_seed(
    *,
    seed: int,
    grid_w: int,
    grid_h: int,
    spawn: tuple[int, int],
    goal: tuple[int, int],
    walls: frozenset[tuple[int, int]],
    hazards: frozenset[tuple[int, int]],
    collectibles: frozenset[tuple[int, int]],
    dist_to_goal: dict[tuple[int, int], int],
    reachable: bool,
    max_ticks: int,
) -> dict[str, Any]:
    rng = random.Random(seed)
    pos = spawn
    collected: set[tuple[int, int]] = set()
    visited: set[tuple[int, int]] = {pos}
    wall_violations = 0
    bounds_violations = 0
    hazard_hits = 0

    if not (0 <= pos[0] < grid_w and 0 <= pos[1] < grid_h):
        bounds_violations += 1
    elif pos in walls:
        wall_violations += 1
    elif pos in hazards:
        hazard_hits += 1

    if pos in collectibles and wall_violations == 0 and bounds_violations == 0 and hazard_hits == 0:
        collected.add(pos)

    blocked_start = (wall_violations + bounds_violations + hazard_hits) > 0
    completed = (not blocked_start) and (pos == goal)
    ticks = 0
    replay: list[dict[str, Any]] = []
    replay_truncated = False
    epsilon = _REACHABLE_EPSILON if reachable else _UNREACHABLE_EPSILON

    while ticks < max_ticks and not completed:
        valid_moves: list[tuple[str, tuple[int, int]]] = []
        if not blocked_start:
            for action, dx, dy in _MOVES:
                nx, ny = pos[0] + dx, pos[1] + dy
                if not (0 <= nx < grid_w and 0 <= ny < grid_h):
                    continue
                nxt = (nx, ny)
                if nxt in walls or nxt in hazards:
                    continue
                valid_moves.append((action, nxt))

        if not valid_moves:
            chosen_action = "wait"
            next_pos = pos
        elif rng.random() < epsilon:
            chosen_action, next_pos = rng.choice(valid_moves)
        elif reachable:
            best_dist = min(dist_to_goal.get(nxt, math.inf) for _, nxt in valid_moves)
            if math.isfinite(best_dist):
                best_moves = [
                    move for move in valid_moves if dist_to_goal.get(move[1], math.inf) == best_dist
                ]
                chosen_action, next_pos = rng.choice(best_moves)
            else:
                chosen_action, next_pos = rng.choice(valid_moves)
        else:
            unvisited = [move for move in valid_moves if move[1] not in visited]
            pool = unvisited if unvisited else valid_moves
            chosen_action, next_pos = rng.choice(pool)

        # Explicitly enforce collision & bounds invariants on every step.
        if not (0 <= next_pos[0] < grid_w and 0 <= next_pos[1] < grid_h):
            bounds_violations += 1
            next_pos = pos
            chosen_action = "wait"
        elif next_pos in walls:
            wall_violations += 1
            next_pos = pos
            chosen_action = "wait"
        elif next_pos in hazards:
            hazard_hits += 1
            next_pos = pos
            chosen_action = "wait"

        pos = next_pos
        visited.add(pos)
        ticks += 1

        if pos in collectibles and not blocked_start:
            collected.add(pos)

        if len(replay) < MAX_REPLAY_STEPS:
            replay.append(
                {
                    "tick": ticks,
                    "pos": [pos[0], pos[1]],
                    "action": chosen_action,
                    "collected": len(collected),
                }
            )
        else:
            replay_truncated = True

        if not blocked_start and pos == goal:
            completed = True

    return {
        "seed": seed,
        "completed": completed,
        "ticks": ticks,
        "final_pos": [pos[0], pos[1]],
        "collected": len(collected),
        "wall_violations": wall_violations,
        "bounds_violations": bounds_violations,
        "hazard_hits": hazard_hits,
        "replay_truncated": replay_truncated,
        "replay_steps": len(replay),
        "replay": replay,
    }


def _digest_runs(
    *,
    genre: str,
    level_id: str,
    runs: list[dict[str, Any]],
) -> str:
    payload = {
        "genre": genre,
        "level_id": level_id,
        "runs": [
            {
                "seed": run["seed"],
                "completed": run["completed"],
                "ticks": run["ticks"],
                "final_pos": run["final_pos"],
                "collected": run["collected"],
                "wall_violations": run["wall_violations"],
                "bounds_violations": run["bounds_violations"],
                "hazard_hits": run["hazard_hits"],
                "replay_truncated": run["replay_truncated"],
                "replay": run["replay"],
            }
            for run in runs
        ],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def run_playtest(
    project: dict[str, Any],
    *,
    seed: int = 42,
    seeds: list[int] | None = None,
    max_ticks: int = DEFAULT_MAX_TICKS,
    level_index: int = 0,
) -> dict[str, Any]:
    """Run deterministic seeded automated playtests for a validated game project."""
    validated = validate_game_project(project)
    max_ticks_val = _require_int(max_ticks, "max_ticks", min_value=1, max_value=MAX_TICKS_CAP)
    seed_list = _normalize_seeds(seed, seeds)

    levels = validated.get("levels")
    if not isinstance(levels, list) or len(levels) == 0:
        raise ValueError("project must contain at least one level")
    idx = _require_int(level_index, "level_index", min_value=0, max_value=len(levels) - 1)
    level = levels[idx]
    if not isinstance(level, dict):
        raise ValueError(f"levels[{idx}] must be an object")

    grid_w = _require_int(validated.get("grid_w"), "project.grid_w", min_value=1, max_value=MAX_GRID_DIM)
    grid_h = _require_int(validated.get("grid_h"), "project.grid_h", min_value=1, max_value=MAX_GRID_DIM)
    spawn = _to_point(level.get("spawn"), "level.spawn", grid_w, grid_h)
    goal = _to_point(level.get("goal"), "level.goal", grid_w, grid_h)
    walls = frozenset(_to_point_list(level.get("walls"), "level.walls", grid_w, grid_h))
    hazards = frozenset(_to_point_list(level.get("hazards"), "level.hazards", grid_w, grid_h))
    collectible_set = frozenset(
        _to_point_list(level.get("collectibles"), "level.collectibles", grid_w, grid_h)
    )
    blocked = walls | hazards

    dist_from_spawn = _bfs_distances(spawn, grid_w, grid_h, blocked)
    shortest_path_len = dist_from_spawn.get(goal)
    reachable = shortest_path_len is not None
    softlock_detected = not reachable

    dist_to_goal = _bfs_distances(goal, grid_w, grid_h, blocked) if reachable else {}

    unreachable_collectibles = [
        [cx, cy]
        for (cx, cy) in sorted(collectible_set)
        if (cx, cy) not in dist_from_spawn
    ]
    collectibles_total = len(collectible_set)
    collectibles_reachable = collectibles_total - len(unreachable_collectibles)

    raw_par = level.get("par_ticks")
    if raw_par is not None:
        par_ticks: int | None = _require_int(raw_par, "level.par_ticks", min_value=1, max_value=MAX_TICKS_CAP)
    elif shortest_path_len is not None:
        par_ticks = max(shortest_path_len, 1)
    else:
        par_ticks = None

    runs = [
        _simulate_seed(
            seed=s,
            grid_w=grid_w,
            grid_h=grid_h,
            spawn=spawn,
            goal=goal,
            walls=walls,
            hazards=hazards,
            collectibles=collectible_set,
            dist_to_goal=dist_to_goal,
            reachable=reachable,
            max_ticks=max_ticks_val,
        )
        for s in seed_list
    ]

    completed_ticks = [run["ticks"] for run in runs if run["completed"]]
    completion_rate = round(len(completed_ticks) / len(runs), 4)
    avg_ticks = (
        round(sum(completed_ticks) / len(completed_ticks), 2)
        if completed_ticks
        else None
    )
    par_ratio = (
        round(avg_ticks / par_ticks, 3)
        if avg_ticks is not None and par_ticks is not None and par_ticks > 0
        else None
    )
    difficulty_band = _classify_difficulty(
        reachable=reachable,
        completion_rate=completion_rate,
        par_ratio=par_ratio,
    )

    total_wall_violations = sum(run["wall_violations"] for run in runs)
    total_bounds_violations = sum(run["bounds_violations"] for run in runs)
    total_hazard_hits = sum(run["hazard_hits"] for run in runs)
    collision_invariants_ok = (
        total_wall_violations == 0
        and total_bounds_violations == 0
        and total_hazard_hits == 0
    )

    genre = str(validated.get("genre", "unknown"))
    level_id = str(level.get("id") or level.get("level_id") or f"level-{idx}")
    replay_sha256 = _digest_runs(genre=genre, level_id=level_id, runs=runs)

    return {
        "ok": True,
        "capability": "HIVE-398",
        "genre": genre,
        "level_id": level_id,
        "seeds_run": seed_list,
        "reachable": reachable,
        "softlock_detected": softlock_detected,
        "shortest_path_len": shortest_path_len,
        "collision_invariants_ok": collision_invariants_ok,
        "wall_violations": total_wall_violations,
        "bounds_violations": total_bounds_violations,
        "hazard_hits": total_hazard_hits,
        "completion_rate": completion_rate,
        "avg_ticks": avg_ticks,
        "min_moves_to_goal": shortest_path_len,
        "par_ticks": par_ticks,
        "par_ratio": par_ratio,
        "difficulty_band": difficulty_band,
        "collectibles_total": collectibles_total,
        "collectibles_reachable": collectibles_reachable,
        "unreachable_collectibles": unreachable_collectibles,
        "replay": runs[0]["replay"],
        "runs": runs,
        "replay_sha256": replay_sha256,
    }


__all__ = [
    "DEFAULT_MAX_TICKS",
    "MAX_REPLAY_STEPS",
    "MAX_SEEDS",
    "MAX_TICKS_CAP",
    "run_playtest",
]
