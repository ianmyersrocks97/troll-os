"""Harmonia graceful exit pipeline (Charter Step H5, requirement 1B).

Enforces Charter 1B (snapshot and off-ramp, never forced; "Wind down" on demand, "Not now" defers one
cycle), 1A (the snapshot closes the session container and lists a bounded digest), 3A (state stays in
local Markdown, AES-GCM `.md.enc` when the vault is encrypted, HV4-01), 5A (one provenance row per wind
down), M3 (HIVE actors refused) and HV4-05 (wind_down mode -> CONSOLIDATING rotation).

Pure deterministic Python: no model imports, no network, no cloud SDKs, no telemetry.
"""
from __future__ import annotations

import json
import secrets
from datetime import datetime
from pathlib import Path
from typing import Any

from .membrane import VALID_OUTCOMES
from .schema import local_now_iso
from .state_engine import FATIGUE_RULE, StateEngineConfig, _clear_membrane_deferral, snooze_fatigue_offer

HANDSFREE_LEVEL = "H3"  # "Wind down" / "Not now" are closed-grammar commands; no device contact needed

WIND_DOWN_RULE = "harmonia.wind_down"
_DIGEST_PREVIEW_MAX = 10  # 1A: the snapshot lists a bounded digest, never an endless one


def _bullets(items: list[str], empty: str) -> str:
    clean = [" ".join(str(i).split()) for i in items if str(i).strip()]
    return "\n".join(f"- {i}" for i in clean) if clean else f"- {empty}"


def run_wind_down(
    membrane: Any,
    *,
    active_tasks: list[str] | None = None,
    modified_files: list[str] | None = None,
    next_step: str = "",
    outcome: str = "paused",
    actor: str = "user",
) -> dict[str, Any]:
    """Snapshot -> close session -> wind_down mode. The snapshot alone is enough to resume tomorrow."""
    membrane._require_non_hive_actor(actor)  # M3
    if outcome not in VALID_OUTCOMES:
        raise ValueError(f"1A: invalid outcome {outcome!r}")
    now = local_now_iso()
    anchor = membrane.active_intent()
    tasks, files = list(active_tasks or []), list(modified_files or [])
    pending = membrane.list_proposals_bounded("batched", limit=_DIGEST_PREVIEW_MAX)
    digest_lines = [str(p["payload"].get("say") or p["kind"]) for p in pending["items"]]
    if pending["total"] > pending["count"]:
        digest_lines.append(f"and {pending['total'] - pending['count']} more")
    clean_next = " ".join(next_step.split()) or (anchor["intent"] if anchor else "Decide what to start with.")

    intent_block = (
        f"- Intent: {anchor['intent']}\n- Done when: {anchor.get('done_when') or 'User marks complete'}\n"
        f"- Started: {anchor['started_ts']}\n- Outcome now: {outcome}"
        if anchor else "- No session intent was set."
    )
    text = (
        "# Wind-down snapshot\n\n"
        f"- Taken: {now}\n\n"
        f"## Intent anchor\n{intent_block}\n\n"
        f"## Open tasks\n{_bullets(tasks, 'None recorded')}\n\n"
        f"## Modified files\n{_bullets(files, 'None recorded')}\n\n"
        f"## Waiting in the digest ({pending['total']})\n{_bullets(digest_lines, 'Nothing waiting')}\n\n"
        f"## Next step\n{clean_next}\n\n"
        "## Resume\nRead this note, then start a new session with the next step as the intent.\n"
    )
    stamp = now.replace(":", "").replace("+", "_")
    suffix = ".md.enc" if membrane.encrypted else ".md"
    path = Path(membrane.notes_dir) / f"winddown-{stamp}-{secrets.token_hex(4)}{suffix}"
    if membrane._intent_scope is not None:
        path = Path(membrane.notes_dir) / f"winddown-{secrets.token_hex(12)}{suffix}"
    membrane._check_intent()
    membrane._write_note(path, text)

    if anchor:
        membrane.close_intent(anchor["id"], outcome, actor=actor)
    membrane._check_intent()
    membrane.set_biological_state(mode="wind_down", actor=actor)  # HV4-05: rotation -> CONSOLIDATING
    prov_id = membrane._log_action(
        "wind_down:snapshot",
        "Saved a resumable snapshot and closed the session because wind down was requested.",
        WIND_DOWN_RULE,
        [{"name": "snapshot_path", "value": str(path)}, {"name": "actor", "value": actor},
         {"name": "open_tasks", "value": len(tasks)}, {"name": "digest_pending", "value": pending["total"]}],
    )
    return {
        "ok": True,
        "snapshot_path": str(path),
        "encrypted": bool(membrane.encrypted),
        "intent_closed": anchor["id"] if anchor else None,
        "mode": "wind_down",
        "rotation": membrane.control_state()["rotation"],
        "provenance_id": prov_id,
        "digest_pending": pending["total"],
        "spoken_summary": "Snapshot saved. Winding down.",
    }


def defer_wind_down(membrane: Any, *, actor: str = "user", now: datetime | None = None,
                    config: StateEngineConfig | None = None) -> dict[str, Any]:
    """1B "Not now": defer the fatigue offer for one full focus cycle from `now`."""
    membrane._require_non_hive_actor(actor)  # M3
    row = membrane.conn.execute(
        "SELECT id FROM provenance_log WHERE rule_id = ? ORDER BY id DESC LIMIT 1", (FATIGUE_RULE,)
    ).fetchone()
    if row is not None:
        res = membrane.override("not_now", provenance_id=int(row["id"]), rule_id=FATIGUE_RULE, actor=actor)
    else:  # no offer on record: never let override() fall back to marking an unrelated latest row
        res = {"ok": True, "override": "not_now", "provenance_id": None, "rule_id": FATIGUE_RULE, "ts": local_now_iso()}
    res["deferred_until_epoch"] = snooze_fatigue_offer(membrane, now, config, actor=actor)
    _clear_membrane_deferral(membrane)  # the one-cycle snooze above is the single source of truth
    return res


def read_latest_snapshot(membrane: Any) -> dict[str, Any] | None:
    """Read (and decrypt) the newest wind-down snapshot; the resume path needs nothing else."""
    rows = membrane.conn.execute(
        "SELECT id, ts, signals_json FROM provenance_log WHERE rule_id = ? ORDER BY id DESC", (WIND_DOWN_RULE,)
    )
    for row in rows:
        signals = {s.get("name"): s.get("value") for s in json.loads(row["signals_json"]) if isinstance(s, dict)}
        path = Path(str(signals.get("snapshot_path", "")))
        if path.parent != membrane.notes_dir or not path.name.startswith("winddown-"):
            continue
        if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
            return None
        return {"path": str(path), "ts": row["ts"], "provenance_id": int(row["id"]), "text": membrane.read_note(path)}
    return None
