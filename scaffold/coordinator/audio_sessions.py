"""Per-profile, STOP-fenced workspaces for the Coordinator's local audio endpoints."""
from __future__ import annotations

import asyncio
from contextlib import closing, contextmanager
import copy
import hashlib
import os
from pathlib import Path
import re
import stat
import threading

from fastapi import HTTPException
from fastapi.responses import JSONResponse, Response

from scaffold.capabilities.execution import MAX_BYTES
from scaffold.audio_pipeline import PlaybackQueue
from scaffold.coordinator.intent_jobs import _tx

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
_MIME = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".flac": "audio/flac", ".ogg": "audio/ogg"}


def _directory(parent, name):
    target = parent / name
    if target.resolve() != target or target.is_symlink():
        raise HTTPException(403, "Audio workspace is unavailable.")
    target.mkdir(mode=0o700, exist_ok=True)
    if (target.resolve(strict=True) != target or target.is_symlink() or not target.is_dir()
            or os.name == "posix" and (target.stat().st_uid != os.geteuid() or target.stat().st_mode & 0o022)):
        raise HTTPException(403, "Audio workspace is unavailable.")
    return target


class _ProfileSpace:
    def __init__(self):
        self.lock = threading.Lock()
        self.state = None


class AudioSessions:
    """One queue and edit history per local profile, never restored into a different profile."""

    def __init__(self, state_root):
        self.base = state_root
        self._lock = threading.Lock()
        self._spaces = {}

    def begin(self, gates, profile, stopped, hardware, tasks):
        ticket, owner = gates.action_snapshot(profile)
        if not owner or owner == "__guest__":
            raise HTTPException(403, "Choose a local profile before working with audio.")
        with self._lock:
            space = self._spaces.setdefault(owner, _ProfileSpace())
        return AudioRequest(self.base, space, ticket, owner, gates, stopped, hardware, tasks)


class AudioRequest:
    def __init__(self, base, space, ticket, owner, gates, stopped, hardware, tasks):
        self._space = space
        self._base = base
        self._ticket = ticket
        self._owner = owner
        self._gates = gates
        self._stopped = stopped
        self._hardware = hardware
        self._tasks = tasks
        self._abort = threading.Event()
        self._committed = False
        self._created = []
        self._receipt = None
        # Leave room for Windows decoders that cannot open paths over 259
        # characters. A 128-bit directory key also stays case insensitive.
        self._workspace = hashlib.sha256(owner.encode()).hexdigest()[:32]

    @property
    def ticket(self):
        return self._ticket

    def read_result(self, task_id):
        """Read a single digest-bound output. No file names come from a download request."""
        self._check()
        if not re.fullmatch(r"t-[0-9a-f]{1,16}-[0-9a-f]{6}", task_id):
            raise HTTPException(404, "Audio result not found.")
        try:
            with closing(self._tasks()) as ts:
                row = ts.for_intents(self._owner).get_task(task_id)
                operation = (row.get("summary") or {}).get("operation")
                if row.get("kind") != "audio" or row.get("state") != "done" or operation not in ("edl", "narration"):
                    raise KeyError
                info = ts.store.get(f"audio/{operation}/{self._owner}/{task_id}")
            if not isinstance(info, dict) or info.get("task_id") != task_id:
                raise KeyError
            if operation == "edl":
                relative, path, expected = "renders", Path(info["output_path"]), info["sha256"]
            else:
                relative, path, expected = "narration", Path(info["output_audio_path"]), info["output_sha256"]
            approved = self._base / "audio_workspace" / "profiles" / self._workspace / relative
            mime = _MIME[path.suffix.lower()]
            if (not path.is_relative_to(approved) or path.resolve(strict=True) != path
                    or not stat.S_ISREG(path.lstat().st_mode)):
                raise KeyError
            with path.open("rb") as source:
                if os.fstat(source.fileno()).st_size > MAX_BYTES:
                    raise HTTPException(413, "The audio result exceeds the 32 MiB preview limit.")
                raw = source.read(MAX_BYTES + 1)
            if not raw or len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != expected:
                raise KeyError
        except (KeyError, OSError, TypeError, ValueError):
            raise HTTPException(404, "Audio result not found.") from None
        self._check()
        return Response(raw, media_type=mime, headers={
            "Cache-Control": "no-store, private", "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'attachment; filename="audio-result{path.suffix.lower()}"',
            "X-Content-SHA256": expected})

    def cancelled(self):
        return (self._abort.is_set() or self._ticket != (self._gates.profile_gen, self._gates.stop_gen)
                or self._hardware())

    def _check(self):
        if self._stopped():
            raise HTTPException(423, "STOP is latched.")
        with self._gates.bound_action(*self._ticket):
            if self._abort.is_set():
                raise HTTPException(409, "The audio request was cancelled.")

    @contextmanager
    def _commit(self):
        # File/decoder work, Membrane checks and opening any SQLite write
        # transaction happen outside F17. Hold its lock only for the final commit.
        self._check()
        with self._gates.bound_action(*self._ticket):
            yield
            self._space.state = self.state
            self._committed = True

    def directory(self, name):
        return _directory(self.root, name)

    def output(self, target, *, directory=False):
        if target.resolve() != target or not target.is_relative_to(self.root):
            raise HTTPException(403, "Unsafe audio output path.")
        if os.path.lexists(target):
            raise HTTPException(409, "Refusing to overwrite an existing audio file.")
        if directory:
            target.mkdir(mode=0o700)
        self._created.append((target, directory))
        return target

    def receipt(self, operation, goal, details):
        self._receipt = (operation, goal, details)

    def _rollback(self):
        # Only outputs that were absent before this request can be retired.
        # A narration directory contains flat audio and caption files only.
        for path, directory in reversed(self._created):
            if not path.is_relative_to(self.root) or path.resolve() != path or path.is_symlink():
                continue
            if directory:
                for entry in path.iterdir():
                    if not entry.is_symlink() and entry.is_file() and entry.resolve().parent == path:
                        entry.unlink(missing_ok=True)
                path.rmdir()
            else:
                path.unlink(missing_ok=True)

    def _work(self, handle, body):
        self._check()
        # UI preconditions cover file selection and encoding before the POST.
        # The server-side ticket remains mandatory even for older clients.
        for field, epoch in zip(("profile_generation", "stop_generation"), self._ticket):
            if field in body:
                expected = body[field]
                if type(expected) is not int or expected < 0:
                    raise HTTPException(400, "Invalid audio session generation.")
                if expected != epoch:
                    raise HTTPException(409, "The audio session changed. Select your recording again.")
        with self._space.lock:
            self._check()
            folder = _directory(_directory(self._base, "audio_workspace"), "profiles")
            self.root = _directory(folder, self._workspace)
            self.state = (copy.deepcopy(self._space.state) if self._space.state is not None
                          else {"latest_track": None, "edls": {}, "queue": PlaybackQueue(workspace_root=self.root)})
            if "track_id" in body:
                if not isinstance(body["track_id"], str) or not re.fullmatch("[0-9a-f]{32}", body["track_id"]):
                    raise HTTPException(400, "Invalid audio selection.")
                if (body["track_id"] != self.state.get("track_id")
                        or any(k in body and body[k] != self.state["latest_track"] for k in ("path", "source_path"))):
                    raise HTTPException(409, "The recording changed. Select your recording again.")
            try:
                result = handle(self, body)
                self._check()
                if isinstance(result, JSONResponse):
                    result.headers["Cache-Control"] = "no-store, private"
                    return result
                headers = {"Cache-Control": "no-store, private"}
                if self._receipt:
                    operation, title, details = self._receipt
                    with closing(self._tasks()) as ts, _tx(ts, self._commit):
                        record = ts.for_intents(self._owner).record_operation_task(
                            kind="audio", goal=title, role_id="sound", summary={"operation": operation})
                        tid = result["task_id"] = record["id"]
                        result["output_url"] = f"/api/audio/results/{tid}"
                        ts.store.set(f"audio/{operation}/{self._owner}/{tid}", {"task_id": tid, **details})
                        response = JSONResponse(result, headers=headers)
                else:
                    response = JSONResponse(result, headers=headers)
                    with self._commit():
                        pass
                return response
            except InterruptedError:
                self._check()
                raise HTTPException(409, "The audio request was cancelled.") from None
            finally:
                if not self._committed:
                    self._rollback()

    async def run(self, handle, body, hub):
        try:
            response = await asyncio.to_thread(self._work, handle, body)
        except asyncio.CancelledError:
            self._abort.set()
            raise
        with self._gates.bound_action(*self._ticket):
            if self._receipt:
                # SSE broadcasts to all profiles. The client must refetch its
                # authorized task list to learn even a title or identifier.
                hub.publish({"type": "intent_tasks_changed"})
            return response
