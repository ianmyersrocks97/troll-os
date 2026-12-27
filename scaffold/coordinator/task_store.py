"""Canonical HIVE Store TaskRecord, Forge Tile, and Poseidon snapshot projection.

Enforces Charter M1 (proposals through membrane), M3 (HIVE cannot alter membrane),
M4 (stop/revoke safety), 1A (finite work), 3A (local SQLite Store), and 4B (teach/reuse).
Reads HIVE `Store` strictly from canonical `D:/Repos/hive-ai` via `scaffold.hive_root`.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
_SCAFFOLD = _HERE.parent
_REPO_ROOT = _SCAFFOLD.parent
for _p in (str(_REPO_ROOT), str(_SCAFFOLD)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from scaffold import hive_root  # noqa: E402

if str(hive_root.HIVE_SRC) not in sys.path:
    sys.path.insert(0, str(hive_root.HIVE_SRC))

from hive.storage import Fenced, Store  # noqa: E402
from scaffold.coordinator.pillow_worker import MAX_INPUT_BYTES, sha256_hex, validate_params  # noqa: E402
from scaffold.coordinator.role_registry import RoleRegistry  # noqa: E402

HANDSFREE_LEVEL = "H0"  # Store layer; voice commands arrive in Focus 4

MODES: tuple[str, ...] = ("do", "show", "teach", "reuse")
OPERATION_KINDS: tuple[str, ...] = ("stage6", "v4_route", "learning", "retention", "audio")
DEFAULT_PARAMS: dict[str, Any] = {
    "fit": "long",
    "size": 1600,
    "format": "jpeg",
    "quality": 0.86,
    "enlarge": False,
    "crop": None,
}
_VALID_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _now_ms() -> int:
    return int(time.time() * 1000)


def _clean_name(text: str | None, max_len: int = 80) -> str:
    raw = str(text or "")
    cleaned = re.sub(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", " ", raw)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_len]


def _safe_filename(name: str | None) -> str:
    base = _clean_name(name, 200) or "photo.png"
    base = re.sub(r'[<>:"/\\|?*]', "_", base)
    return base[:160] or "photo.png"


def _out_filename(orig_name: str, w: int, h: int, fmt: str) -> str:
    stem = re.sub(r"\.[^.]{0,8}$", "", _safe_filename(orig_name)).strip(". ") or "photo"
    ext = {"jpeg": "jpg", "png": "png", "webp": "webp"}[fmt]
    return f"{stem}-{w}x{h}.{ext}"


def _digest(obj: Any) -> str:
    data = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def _explain_steps(params: dict[str, Any]) -> list[str]:
    """Generate human-repeatable steps for Charter §4B 'Teach me' / 'Show me how'."""
    fit_desc = (
        f"{params['size']}% of current size"
        if params["fit"] == "percent"
        else f"{params['fit']} edge <= {params['size']} px"
    )
    steps = [
        "1. Decode each user-selected PNG, JPEG, or WebP still without altering the original file.",
        "2. Apply EXIF orientation so sideways camera photos stand upright.",
    ]
    if params.get("crop"):
        c = params["crop"]
        steps.append(
            f"3. Crop to left {round(c['left']*100)}%, top {round(c['top']*100)}%, "
            f"{round(c['width']*100)}% x {round(c['height']*100)}%."
        )
    else:
        steps.append("3. Keep the full frame (no crop).")
    steps.append(
        f"4. Fit proportionally ({fit_desc}; "
        + ("may enlarge)." if params["enlarge"] else "never enlarge smaller originals).")
    )
    steps.append(
        f"5. Encode as {params['format'].upper()} with all EXIF/GPS metadata stripped to a new working file."
    )
    return steps


class TaskStore:
    """Single canonical TaskRecord, Artifact, Forge Tile, and grid05a snapshot store over HIVE Store."""

    def __init__(
        self,
        state_dir: str | Path,
        *,
        passphrase: str | None = None,
        recovery_code: str | None = None,
    ):
        self.state_dir = Path(state_dir)
        self.store = Store(self.state_dir, passphrase=passphrase, recovery_code=recovery_code)
        self.roles = RoleRegistry(self.store)
        # Private creator jobs are opt-in. A worker, a guest and the generic
        # photo mutation endpoints never get an intent scope.
        self.intent_profile: str | None = None

    def for_intents(self, profile: str) -> "TaskStore":
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", profile) or profile == "__guest__":
            raise ValueError("An active owner profile is required")
        self.intent_profile = profile
        return self

    def close(self) -> None:
        self.store.close()

    def _task_ids(self) -> list[str]:
        return list(self.store.get("task/index") or [])

    def _add_task_id(self, task_id: str) -> None:
        idx = self._task_ids()
        if task_id not in idx:
            idx.append(task_id)
            self.store.set("task/index", idx)

    def _append_event(self, rec: dict[str, Any], kind: str, data: dict[str, Any], at: int | None = None) -> None:
        ts = at if at is not None else _now_ms()
        events = rec.setdefault("events", [])
        seq = (events[-1]["seq"] if events else rec.get("trimmed", 0)) + 1
        events.append({"seq": seq, "at": ts, "kind": kind, "data": data})
        if len(events) > 1000:
            drop = len(events) - 1000
            rec["trimmed"] = rec.get("trimmed", 0) + drop
            del events[:drop]
        rec["updated"] = ts

    def create_task(
        self,
        *,
        goal: str = "Resize photos",
        mode: str = "show",
        role_id: str = "image",
        params: dict[str, Any] | None = None,
        kind: str = "photo",
        tile_id: str | None = None,
    ) -> dict[str, Any]:
        if mode not in MODES:
            raise ValueError(f"invalid task mode {mode!r}")
        if kind not in ("photo", "batch"):
            raise ValueError(f"invalid task kind {kind!r}")
        self.roles.get_role(role_id)  # validates role exists in extensible RoleRegistry
        clean_params = validate_params(params or DEFAULT_PARAMS)
        now = _now_ms()
        tid = f"t-{now:x}-{uuid.uuid4().hex[:6]}"
        rec: dict[str, Any] = {
            "v": 1,
            "id": tid,
            "rev": 1,
            "kind": kind,
            "goal": _clean_name(goal) or "Resize photos",
            "mode": mode,
            "role_id": role_id,
            "presenter": self.roles.get_presenter(),
            "tile_id": tile_id,
            "created": now,
            "updated": now,
            "preferences": {"reading": "standard", "metadata": "strip-all"},
            "inputs": {"files": [], "params": clean_params},
            "authorized": [
                {"action": "read-file", "detail": "user-selected", "granted": now, "revoked": None},
                {"action": "store-copy", "detail": "working-copy", "granted": now, "revoked": None},
            ],
            "events": [],
            "trimmed": 0,
            "outputs": [],
            "corrections": [],
            "versions": [{"n": 1, "at": now, "why": "initial", "params": clean_params}],
            "recovery": {"mode": mode, "step": "choose", "version": 1},
            "teach_steps": _explain_steps(clean_params),
            "run": None,
        }
        self._append_event(rec, "created", {"kind": kind, "mode": mode, "role_id": role_id}, now)
        self.store.set(f"task/{tid}", rec)
        self._add_task_id(tid)
        return rec

    def record_operation_task(
        self,
        *,
        kind: str,
        goal: str,
        role_id: str = "plan",
        summary: dict[str, Any] | None = None,
        mode: str = "do",
    ) -> dict[str, Any]:
        """Record a finished non-photo operation as a canonical TaskRecord (no files, no run)."""
        if kind not in OPERATION_KINDS:
            raise ValueError(f"invalid operation kind {kind!r}")
        if kind == "audio" and not self.intent_profile:
            raise ValueError("Audio receipts require an active owner profile")
        if mode not in MODES:
            raise ValueError(f"invalid task mode {mode!r}")
        self.roles.get_role(role_id)
        clean_goal = _clean_name(goal)
        if not clean_goal:
            raise ValueError("operation task needs a non-empty goal")
        clean_summary = json.loads(json.dumps(summary or {}))  # must be plain JSON
        now = _now_ms()
        tid = f"t-{now:x}-{uuid.uuid4().hex[:6]}"
        rec: dict[str, Any] = {
            "v": 1,
            "state": "done",
            "id": tid,
            "rev": 1,
            "kind": kind,
            "goal": clean_goal,
            "mode": mode,
            "role_id": role_id,
            "presenter": self.roles.get_presenter(),
            "tile_id": None,
            "created": now,
            "updated": now,
            "summary": clean_summary,
            "outputs": [],
            "inputs": {"files": [], "params": {}},
            "authorized": [],
            "events": [
                {"seq": 1, "at": now, "kind": "recorded", "data": {"kind": kind, "mode": mode, "role_id": role_id}}
            ],
            "trimmed": 0,
            "corrections": [],
            "versions": [],
            "recovery": {"mode": mode, "step": "recorded", "version": 1},
            "teach_steps": [],
            "run": None,
        }
        if kind == "audio":
            rec["profile_id"] = self.intent_profile
        self.store.set(f"task/{tid}", rec)
        if kind == "audio":
            key = f"audio/index/{self.intent_profile}"
            self.store.set(key, [*(self.store.get(key) or []), tid])
        else:
            self._add_task_id(tid)
        return rec

    def _read_task(self, task_id: str) -> dict[str, Any] | None:
        rec = self.store.get(f"task/{task_id}")
        if rec and rec.get("kind") in ("intent", "audio"):
            if not self.intent_profile or rec.get("profile_id") != self.intent_profile:
                return None
            return rec
        # An older batch receipt contains a recording name but has no owner
        # binding. Preserve it on disk without assigning it to the next user.
        if (rec and rec.get("kind") == "batch" and rec.get("role_id") == "sound"
                and any(self.store.get(f"audio/{kind}/{task_id}") is not None for kind in ("edl", "narration"))):
            return None
        # Older receipts did not have a run or a state. A new photo draft has
        # neither too, so only upgrade the finished operation shape on read.
        if (rec and rec.get("kind") in OPERATION_KINDS and rec.get("run") is None
                and (rec.get("recovery") or {}).get("step") == "recorded"):
            rec.setdefault("state", "done")
        return rec

    def get_task(self, task_id: str) -> dict[str, Any]:
        if not _VALID_ID_RE.fullmatch(task_id):
            raise ValueError("invalid task_id")
        rec = self._read_task(task_id)
        if not rec:
            raise KeyError(f"unknown task {task_id!r}")
        return rec

    def list_tasks(self) -> list[dict[str, Any]]:
        out = []
        ids = self._task_ids()
        if self.intent_profile:
            ids.extend(self.store.get(f"intent/index/{self.intent_profile}") or [])
            ids.extend(self.store.get(f"audio/index/{self.intent_profile}") or [])
        for tid in ids:
            rec = self._read_task(tid)
            if rec:
                out.append(rec)
        out.sort(key=lambda r: r.get("updated", 0), reverse=True)
        return out

    def _save_task(self, rec: dict[str, Any], expected_rev: int | None = None) -> dict[str, Any]:
        tid = rec["id"]
        cur = self.get_task(tid)
        if cur.get("kind") in ("intent", "audio"):
            raise ValueError("creator jobs cannot be edited as photo tasks")
        if expected_rev is not None and cur["rev"] != expected_rev:
            raise Fenced(f"stale task revision {expected_rev} != {cur['rev']}")
        rec["rev"] = int(cur["rev"]) + 1
        rec["updated"] = _now_ms()
        if rec.get("kind") in ("photo", "batch") and (rec.get("inputs") or {}).get("params"):
            rec["teach_steps"] = _explain_steps(rec["inputs"]["params"])
        self.store.set(f"task/{tid}", rec)
        return rec

    def is_revoked(self, rec: dict[str, Any]) -> bool:
        auth = rec.get("authorized") or []
        return any(a.get("revoked") is not None for a in auth)

    def add_input_bytes(self, task_id: str, filename: str, raw_bytes: bytes) -> dict[str, Any]:
        rec = self.get_task(task_id)
        if rec.get("kind") in OPERATION_KINDS:
            raise ValueError("operation tasks do not support photo batch operations")
        if self.is_revoked(rec):
            raise PermissionError("Task authorization has been revoked")
        self._attach_photo(rec, self._photo_input(self.store, filename, raw_bytes))
        return self._save_task(rec)

    @staticmethod
    def _photo_input(store, filename: str, raw_bytes: bytes, *, staging_id=None) -> dict:
        if len(raw_bytes) == 0 or len(raw_bytes) > MAX_INPUT_BYTES:
            raise ValueError("Input file empty or exceeds 16 MiB limit")
        safe_name = _safe_filename(filename)
        digest = sha256_hex(raw_bytes)
        blob = {"schema": "hg/blob-v1", "name": safe_name, "sha256": digest, "b64": base64.b64encode(raw_bytes).decode("ascii")}
        if staging_id is not None:
            # A rollback must never remove another job's identical source.
            blob["staging_id"] = staging_id
        art_ref = store.put_artifact(blob)
        fid = f"f-{uuid.uuid4().hex[:8]}"
        return {
            "id": fid,
            "name": safe_name,
            "bytes": len(raw_bytes),
            "sha256": digest,
            "artifact_ref": art_ref,
            "stored": True,
        }
    def _attach_photo(self, rec, entry):
        rec["inputs"]["files"].append(entry)
        rec["recovery"]["step"] = "edit"
        self._append_event(rec, "photo", {"file_id": entry["id"], "name": entry["name"],
                                          "bytes": entry["bytes"], "sha256": entry["sha256"]})

    def read_blob_bytes(self, artifact_ref: str) -> bytes:
        obj = self.store.read_artifact(artifact_ref)
        return base64.b64decode(obj["b64"], validate=True)

    def update_task(
        self,
        task_id: str,
        *,
        mode: str | None = None,
        params: dict[str, Any] | None = None,
        role_id: str | None = None,
        goal: str | None = None,
        expected_rev: int | None = None,
    ) -> dict[str, Any]:
        rec = self.get_task(task_id)
        if mode is not None:
            if mode not in MODES:
                raise ValueError(f"invalid mode {mode!r}")
            if rec["mode"] != mode:
                self._append_event(rec, "mode", {"from": rec["mode"], "to": mode})
                rec["mode"] = mode
                rec["recovery"]["mode"] = mode
        if role_id is not None:
            self.roles.get_role(role_id)
            rec["role_id"] = role_id
        if goal is not None:
            clean_goal = _clean_name(goal)
            if clean_goal and clean_goal != rec["goal"]:
                rec["goal"] = clean_goal
                self._append_event(rec, "renamed", {"goal": clean_goal})
        if params is not None:
            before = rec["inputs"]["params"]
            after = validate_params(params)
            changed = [k for k in after if after[k] != before.get(k)]
            if changed:
                rec["inputs"]["params"] = after
                self._append_event(rec, "params", {"changed": changed})
                if rec["outputs"]:
                    for k in changed:
                        rec["corrections"].append({"at": _now_ms(), "field": k, "from": before.get(k), "to": after[k]})
                n = (rec["versions"][-1]["n"] if rec["versions"] else 0) + 1
                rec["versions"].append({"n": n, "at": _now_ms(), "why": "edit", "params": after})
                rec["recovery"]["version"] = n
        return self._save_task(rec, expected_rev=expected_rev)

    def revoke_task(self, task_id: str) -> dict[str, Any]:
        """Revoke active task authorization and purge working-copy output refs (originals untouched)."""
        rec = self.get_task(task_id)
        now = _now_ms()
        count = 0
        for a in rec.get("authorized", []):
            if a.get("revoked") is None:
                a["revoked"] = now
                count += 1
        if rec.get("run") and rec["run"].get("state") in ("queued", "running", "paused"):
            rec["run"]["state"] = "revoked"
        rec["outputs"] = []
        if count:
            self._append_event(rec, "revoked", {"actions": count}, now)
        saved = self._save_task(rec)
        if rec.get("run") and rec["run"].get("forge_job"):
            self._sync_forge_record(saved, forge_state="WITHDRAWN")
        return saved

    def prepare_batch_run(self, task_id: str) -> dict[str, Any]:
        """Initialize or prepare a durable batch run inside TaskRecord + forge/<job> chain."""
        rec = self.get_task(task_id)
        if rec.get("kind") in OPERATION_KINDS:
            raise ValueError("operation tasks do not support photo batch operations")
        if self.is_revoked(rec):
            raise PermissionError("Task authorization has been revoked")
        files = rec["inputs"]["files"]
        if not files:
            raise ValueError("Add at least one photo before starting a batch")
        params = validate_params(rec["inputs"]["params"])
        run = rec.get("run")
        if run is None or run.get("state") == "revoked":
            forge_job = uuid.uuid4().hex
            run = {
                "state": "running",
                "params": params,
                "forge_job": forge_job,
                "workflow_id": f"photo-{task_id}-{uuid.uuid4().hex[:8]}",
                "items": [
                    {"id": f["id"], "name": f["name"], "sha256": f["sha256"], "status": "pending", "out": None}
                    for f in files
                ],
            }
            rec["run"] = run
            self._append_event(rec, "batch-start", {"total": len(files), "forge_job": forge_job})
        else:
            if run["state"] == "done":
                return rec
            run["state"] = "running"
            run["workflow_id"] = f"photo-{task_id}-{uuid.uuid4().hex[:8]}"
            self._append_event(rec, "batch-resume", {"done": sum(1 for i in run["items"] if i["status"] == "done"), "of": len(run["items"])})
        saved = self._save_task(rec)
        self._sync_forge_record(saved, forge_state="RUNNING")
        return saved

    def pause_batch(self, task_id: str) -> dict[str, Any]:
        rec = self.get_task(task_id)
        if rec.get("run") and rec["run"].get("state") in ("running", "queued"):
            rec["run"]["state"] = "paused"
            done = sum(1 for i in rec["run"]["items"] if i["status"] == "done")
            self._append_event(rec, "batch-pause", {"done": done})
            saved = self._save_task(rec)
            self._sync_forge_record(saved, forge_state="HELD")
            return saved
        return rec

    def record_item_result(self, task_id: str, item_id: str, rendered: dict[str, Any]) -> dict[str, Any]:
        """Atomically record one completed batch item with strict idempotency (zero duplicates)."""
        rec = self.get_task(task_id)
        run = rec.get("run")
        if not run:
            raise ValueError("Task has no active batch run")
        item = next((it for it in run["items"] if it["id"] == item_id), None)
        if item is None:
            raise KeyError(f"unknown batch item {item_id!r}")
        if item["status"] == "done":
            # Idempotent replay guard: never append a duplicate output!
            return rec
        if self.is_revoked(rec):
            raise PermissionError("Task authorization revoked before committing item")

        out_name = _out_filename(item["name"], rendered["width"], rendered["height"], rendered["format"])
        out_ref = self.store.put_artifact(
            {
                "schema": "hg/blob-v1",
                "name": out_name,
                "sha256": rendered["sha256"],
                "mime": rendered["mime"],
                "b64": rendered["output_b64"],
            }
        )
        out_entry = {
            "id": item_id,
            "inputId": item_id,
            "name": out_name,
            "type": rendered["mime"],
            "bytes": rendered["bytes"],
            "width": rendered["width"],
            "height": rendered["height"],
            "sha256": rendered["sha256"],
            "pixels_sha256": rendered["pixels_sha256"],
            "artifact_ref": out_ref,
            "at": _now_ms(),
        }
        item["status"] = "done"
        item["out"] = out_entry
        if not any(o["inputId"] == item_id for o in rec["outputs"]):
            rec["outputs"].append(out_entry)
        self._append_event(
            rec,
            "exported",
            {"item": item_id, "name": out_name, "width": rendered["width"], "height": rendered["height"], "sha256": rendered["sha256"]},
        )
        saved = self._save_task(rec)
        self._sync_forge_record(saved, forge_state="RUNNING")
        return saved

    def finalize_batch_if_complete(self, task_id: str) -> dict[str, Any]:
        rec = self.get_task(task_id)
        run = rec.get("run")
        if not run:
            return rec
        items = run["items"]
        if any(it["status"] == "pending" for it in items):
            return rec
        if run["state"] != "done":
            run["state"] = "done"
            self._append_event(rec, "batch-done", {"done": len(items), "of": len(items)})
            rec = self._save_task(rec)
        all_ok = all(it["status"] == "done" for it in items)
        self._sync_forge_record(rec, forge_state="ACCEPTED" if all_ok else "FAILED")
        return rec

    def _sync_forge_record(self, rec: dict[str, Any], *, forge_state: str) -> None:
        """Keep `poseidon/latest` + `forge/<job>` + `hive-event-v1` valid for grid05a/forge.mjs."""
        run = rec.get("run")
        if not run or not run.get("forge_job"):
            return
        job = run["forge_job"]
        key = f"forge/{job}"
        existing = self.store.get(key)
        inputs = [{"id": it["id"], "name": it["name"], "sha256": it["sha256"]} for it in run["items"][:128]]
        results = []
        for it in run["items"][:128]:
            if it["status"] == "done":
                results.append({"id": it["id"], "ok": True, "sha256": it["out"]["sha256"]})
            elif it["status"] == "failed":
                results.append({"id": it["id"], "ok": False, "error": it.get("reason", "failed")})
            else:
                break
        if len(results) > len(inputs):
            results = results[: len(inputs)]
        spec = rec["inputs"]["params"]
        req_rev = _digest(spec)
        if existing is None:
            row = {
                "job": job,
                "seat": "Poseidon",
                "model": None,
                "state": forge_state,
                "generation": 1,
                "owner": "coordinator",
                "requirement_revision": req_rev,
                "inputs": inputs,
                "results": results,
                "cursor": len(results),
            }
            own_transaction = not self.store.db.in_transaction
            if own_transaction:
                self.store.db.execute("BEGIN IMMEDIATE")
            try:
                self.store.commit_in_txn(
                    key,
                    create=True,
                    fence=None,
                    job_id=job,
                    event_id=f"{job}.start.{uuid.uuid4().hex[:8]}",
                    event_type="forge.queued",
                    mutate=lambda r: r.update(row),
                )
                self.store.set("poseidon/latest", job)
                if own_transaction:
                    self.store.db.execute("COMMIT")
            except BaseException:
                if own_transaction:
                    self.store.db.execute("ROLLBACK")
                raise
        else:
            fence = {
                "owner": existing.get("owner"),
                "generation": existing.get("generation"),
                "requirement_revision": existing.get("requirement_revision"),
                "event_cursor": existing.get("event_cursor"),
            }
            next_gen = int(existing.get("generation", 0)) + 1
            self.store.commit_record(
                key,
                job_id=job,
                fence=fence,
                fence_of=lambda r: r,
                event_id=f"{job}.{forge_state.lower()}.{uuid.uuid4().hex[:8]}",
                event_type=f"forge.{forge_state.lower()}",
                mutate=lambda r: r.update(
                    state=forge_state,
                    generation=next_gen,
                    requirement_revision=req_rev,
                    results=results,
                    cursor=len(results),
                ),
            )
            self.store.set("poseidon/latest", job)

    def create_tile_from_task(
        self, task_id: str, name: str, editable: list[str] | None = None, *,
        expected_params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Save the current settings, refusing a stale preview before writing a tile."""
        rec = self.get_task(task_id)
        if rec.get("kind") in OPERATION_KINDS:
            raise ValueError("operation tasks do not support photo batch operations")
        clean_name = _clean_name(name, 60)
        if not clean_name:
            raise ValueError("Forge tile needs a non-empty name")
        if editable is None:
            editable = ["size", "format", "quality"]
        if not isinstance(editable, list) or any(k not in ("size", "format", "quality", "crop") for k in editable):
            raise ValueError("Unknown editable photo input")
        now = _now_ms()
        tile_id = f"tile-{now:x}-{uuid.uuid4().hex[:6]}"
        params = validate_params(rec["inputs"]["params"])
        if expected_params is not None and validate_params(expected_params) != params:
            raise Fenced("Photo settings changed before saving. Check the preview and try again.")
        tile = {
            "v": 1,
            "id": tile_id,
            "name": clean_name,
            "role_id": rec.get("role_id", "craft"),
            "source_task_id": task_id,
            "params": params,
            "editable": list(dict.fromkeys(editable)),
            "created": now,
            "sha256": _digest({"name": clean_name, "params": params, "source_task_id": task_id}),
        }
        self.store.set(f"forge/tile/{tile_id}", tile)
        idx = list(self.store.get("forge/tile/index") or [])
        idx.append(tile_id)
        self.store.set("forge/tile/index", idx)
        self._append_event(rec, "tool-saved", {"tile_id": tile_id, "name": clean_name}, now)
        self._save_task(rec)
        return tile

    def list_tiles(self) -> list[dict[str, Any]]:
        out = []
        for tid in list(self.store.get("forge/tile/index") or []):
            t = self.store.get(f"forge/tile/{tid}")
            if t:
                out.append(t)
        out.sort(key=lambda t: t.get("created", 0), reverse=True)
        return out

    def get_tile(self, tile_id: str) -> dict[str, Any]:
        t = self.store.get(f"forge/tile/{tile_id}")
        if not isinstance(t, dict) or t.get("id") != tile_id:
            raise KeyError(f"unknown tile {tile_id!r}")
        return t

    @staticmethod
    def tile_run_params(tile: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
        """Resolve one run without changing the saved defaults. Size includes fit and enlargement."""
        if not isinstance(overrides, dict):
            raise ValueError("Tile params must be an object")
        saved = validate_params(tile["params"])
        params = validate_params({**saved, **overrides})
        editable = set(tile["editable"])
        if "size" in editable:
            editable.update(("fit", "enlarge"))
        locked = [k for k in params if k not in editable and params[k] != saved[k]]
        if locked:
            raise ValueError(f"Locked tile input(s): {', '.join(locked)}")
        return params

    def prepare_tile_batch(self, tile: dict, params: dict, files: list[tuple[str, bytes]], goal: str, *, commit_guard) -> dict:
        """Stage through the same vault codec. Only the final renames and metadata commit hold the gate."""
        from copy import copy
        from tempfile import TemporaryDirectory

        with TemporaryDirectory(prefix=".tile-", dir=self.state_dir) as work:
            staging = copy(self.store)
            staging.artifacts = Path(work)
            staging_id = uuid.uuid4().hex
            entries = [self._photo_input(staging, name, raw, staging_id=staging_id) for name, raw in files]
            # The Forge event snapshot is a blob too. Stage it alongside the inputs
            # on a shallow copy that shares this request's database transaction.
            batch = copy(self)
            batch.store = staging
            with commit_guard():
                return batch._commit_tile_batch(tile, params, entries, goal, self.store)

    def _commit_tile_batch(self, tile, params, entries, goal, final_store):
        moved = set()
        self.store.db.execute("BEGIN IMMEDIATE")
        try:
            if self.get_tile(tile["id"]) != tile:
                raise Fenced("The saved tile changed during preflight.")
            rec = self.create_task(
                goal=goal, mode="reuse", role_id=tile.get("role_id", "craft"), params=params,
                kind="batch", tile_id=tile["id"],
            )
            for entry in entries:
                self._attach_photo(rec, entry)
            self._save_task(rec)
            prepared = self.prepare_batch_run(rec["id"])
            for blob in self.store.artifacts.iterdir():
                destination = final_store.artifacts / blob.name
                if destination.exists():
                    raise Fenced("An artifact destination is already occupied.")
                blob.replace(destination)
                moved.add("artifacts/" + blob.name)
            self.store.db.execute("COMMIT")
            return prepared
        except BaseException:
            self.store.db.execute("ROLLBACK")
            for ref in moved:
                final_store.unlink_artifact(ref)
            raise
