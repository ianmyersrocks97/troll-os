"""Arcane Arena routes: a closed set of picture commands, a GPU memory reading and the spell chant.

Nothing here starts a job. `/command` only tells the open arena page what to draw, so the HIVE actor may send it.
`/chant` is user-only voice: audio and transcript stay in memory, only the words from the caller's list come back.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import errno
import hashlib
import io
import json
import os
import re
import stat
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from scaffold.voice import grammar as _grammar

# The 24 ids of interface/genesis/spatial/boards.mjs; test_arena_coordinator fails if they drift.
GODS = frozenset((
    "poseidon daedalus hermes athena hephaestus apollo hera loki genie zeus brigid ganesh thoth odin golem pele "
    "merlin iris sun_wukong anubis cerberus prometheus gaia atlas"
).split())
STATES = frozenset("live_sandbox freeze_frame_stills gearing_up transition victory_present".split())
ITEMS = frozenset("chair table lamp bench statue arch cottage tower well bridge hill pond meadow".split())
FORMS = frozenset("avatar bench anvil lens buckler fork wheel hammer orb".split())
_SPELL_RE = re.compile(r"[a-z_]+\.[a-z_]+")
_WORD_RE = re.compile(r"[a-z']{2,20}")
_MAX_CHANT_BYTES = 1024 * 1024
_GPU_EVERY_S = 1.0
_MAX_CHANT_S = 10


def _is_int(v: Any, lo: int, hi: int) -> bool:
    return type(v) is int and lo <= v <= hi


def _text(v: Any, cap: int) -> bool:
    return isinstance(v, str) and len(v) <= cap and v.isprintable()


def _one_of(allowed: frozenset):
    return lambda v: isinstance(v, str) and v in allowed


def _point(v: Any) -> bool:
    # abs() <= 200 is false for NaN and infinity too, and never overflows on a huge integer.
    return isinstance(v, list) and len(v) == 3 and all(type(n) in (int, float) and abs(n) <= 200 for n in v)


_GOD = _one_of(GODS)
# tool -> (required, optional); every value has its own check and any other key is refused.
TOOLS: dict[str, tuple[dict, dict]] = {
    "pantheon.set_scene_state": ({"state": _one_of(STATES)}, {"god": _GOD}),
    "pantheon.play_victory_present": ({"label": lambda v: _text(v, 80)}, {"god": _GOD}),
    "pantheon.queue_world_build": (
        {"item": _one_of(ITEMS)},
        {"count": lambda v: _is_int(v, 1, 5), "overnight": lambda v: type(v) is bool},
    ),
    "pantheon.genie_morph": ({"form": _one_of(FORMS)}, {}),
    "pantheon.cast_spell": (
        {"spell": lambda v: _text(v, 64) and bool(_SPELL_RE.fullmatch(v))},
        {"at": _point},
    ),
    "pantheon.reset_arena": ({}, {}),
}


def check_command(body: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    if set(body) != {"tool", "args"}:
        raise HTTPException(status_code=400, detail="body must be exactly {tool, args}")
    tool, args = body["tool"], body["args"]
    if not isinstance(tool, str) or tool not in TOOLS:
        raise HTTPException(status_code=400, detail="unknown arena tool")
    if not isinstance(args, dict):
        raise HTTPException(status_code=400, detail="args must be an object")
    required, optional = TOOLS[tool]
    checks = {**required, **optional}
    if set(args) - set(checks):
        raise HTTPException(status_code=400, detail=f"{tool} does not take those arguments")
    for name, ok in checks.items():
        if name not in args:
            if name in required:
                raise HTTPException(status_code=400, detail=f"{tool} needs '{name}'")
        elif not ok(args[name]):
            raise HTTPException(status_code=400, detail=f"{tool}: '{name}' is not an allowed value")
    return tool, args


def check_length(data: bytes, rate: int) -> None:
    """From the header alone, before anything is unpacked: a small file can claim to be hours long."""
    if data[:4] == b"RIFF":
        import soundfile as sf

        info = sf.info(io.BytesIO(data))
        rate, frames = info.samplerate, info.frames
        if not 8000 <= rate <= 48000 or info.channels > 2:
            raise ValueError("not a speech recording")
    else:
        frames = len(data) // 2
    if frames > _MAX_CHANT_S * rate:
        raise HTTPException(status_code=413, detail=f"audio is longer than {_MAX_CHANT_S} seconds")


def build_router(ctx: dict[str, Any]) -> APIRouter:
    router = APIRouter(prefix="/api/arena", tags=["arena"])
    read_json = ctx["read_json"]
    require_user_actor = ctx["require_user_actor"]
    is_guest = ctx["is_guest"]
    is_stopped = ctx["is_stopped"]
    publish = ctx["publish"]
    voice_ctrl = ctx["voice_ctrl"]
    voice_stop = ctx["voice_stop"]

    @router.post("/command")
    async def arena_command(request: Request):
        body = await read_json(request, max_bytes=4096)
        if is_stopped():
            raise HTTPException(status_code=423, detail="STOP is latched")
        if is_guest():
            raise HTTPException(status_code=403, detail="Guest session")
        tool, args = check_command(body)
        publish({"type": "arena", "tool": tool, "args": args})
        return {"ok": True, "tool": tool, "args": args}

    gpu_lock, gpu_last = threading.Lock(), {"at": float("-inf"), "answer": {
        "ok": False, "used_mib": None, "free_mib": None, "total_mib": None, "reason": "GPU memory is being read"}}
    chant_busy = asyncio.Semaphore(1)

    @router.get("/gpu")
    def arena_gpu():  # sync: nvidia-smi runs on the threadpool, not the event loop
        # One reading a second for all pages. While one hangs, the others get the last answer and no thread waits.
        if time.monotonic() - gpu_last["at"] >= _GPU_EVERY_S and gpu_lock.acquire(blocking=False):
            try:
                gpu_last.update(answer=read_gpu(), at=time.monotonic())
            finally:
                gpu_lock.release()
        return gpu_last["answer"]

    def read_gpu() -> dict[str, Any]:
        from scaffold.gateway.vram_swap import sample_vram_mib

        try:
            s = sample_vram_mib()
        except Exception as exc:  # noqa: BLE001 - no GPU tool is an answer, not an error
            return {"ok": False, "used_mib": None, "free_mib": None, "total_mib": None,
                    "reason": f"GPU memory is unknown: {type(exc).__name__}: {str(exc)[:160]}"}
        return {"ok": True, "used_mib": s["used_mib"], "free_mib": s["free_mib"], "total_mib": s["total_mib"],
                "reason": None}

    @router.post("/chant")
    async def arena_chant(request: Request):
        from scaffold.voice import local_speech

        require_user_actor(request, "M3: HIVE cannot submit voice audio")
        ticket = ctx["voice_ticket"](request)
        gates = ctx["gates"]
        session = voice_ctrl.generation
        generation = f"{ticket[0]}.{session}.{ticket[1]}"
        disconnected = threading.Event()

        def superseded():
            # The process lease polls this from a worker. Never perform a DB read there.
            return (disconnected.is_set() or ticket != (gates.profile_gen, gates.stop_gen)
                    or voice_ctrl.generation != session or voice_ctrl.state == "mic_off" or voice_ctrl.manual_locked
                    or ctx["hardware_stop"]())

        async def check_session():
            if await asyncio.to_thread(is_stopped):
                raise HTTPException(423, "STOP is latched")
            with gates.bound_action(*ticket):
                if is_guest():
                    raise HTTPException(403, "Guest session")
                if voice_ctrl.state == "mic_off" or voice_ctrl.manual_locked:
                    raise HTTPException(409, "Microphone is off")
                if voice_ctrl.generation != session or disconnected.is_set():
                    raise HTTPException(409, "The speech session changed.")

        await check_session()
        body = await read_json(request, max_bytes=1_500_000)
        if body.pop("generation", generation) != generation:
            raise HTTPException(409, "The speech session changed.")
        if set(body) != {"audio_b64", "sample_rate", "vocabulary"}:
            raise HTTPException(status_code=400, detail="body must be exactly {audio_b64, sample_rate, vocabulary}")
        vocab, rate, b64 = body["vocabulary"], body["sample_rate"], body["audio_b64"]
        if not (isinstance(vocab, list) and 1 <= len(vocab) <= 80
                and all(isinstance(w, str) and _WORD_RE.fullmatch(w) for w in vocab)):
            raise HTTPException(status_code=400, detail="vocabulary must be 1-80 words of 2-20 letters")
        if not _is_int(rate, 8000, 48000):
            raise HTTPException(status_code=400, detail="sample_rate must be 8000-48000")
        if not isinstance(b64, str) or not b64:
            raise HTTPException(status_code=400, detail="audio_b64 is required")
        try:
            audio_bytes = base64.b64decode(b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(status_code=400, detail="invalid base64 audio_b64") from exc
        if len(audio_bytes) > _MAX_CHANT_BYTES:
            raise HTTPException(status_code=413, detail="audio payload exceeds 1 MiB")
        t0 = time.perf_counter()

        def hear() -> str:
            import numpy as np

            status = local_speech.readiness(cancelled=superseded)
            # The private Debian exception is limited to editable dictation drafts.
            if status["ready"] is not True or status["engine"] != local_speech._WIN:
                raise HTTPException(503, "Chant recognition is unavailable. Type the word instead.")
            try:
                check_length(audio_bytes, rate)
                pcm = np.frombuffer(local_speech._pcm(audio_bytes, rate), dtype="<i2")
            except HTTPException:
                raise
            except Exception as exc:  # noqa: BLE001 - whatever the decoder raises, the audio was bad
                raise HTTPException(status_code=400, detail="audio could not be decoded") from exc
            if not voice_ctrl.vad.contains_speech(pcm):
                return ""
            try:
                return local_speech.transcribe_bytes(pcm.tobytes(), local_speech.RATE,
                                                     cancelled=superseded)["text"]
            except InterruptedError:
                raise
            except Exception as exc:  # noqa: BLE001 - no detail: it could quote the audio
                raise HTTPException(status_code=503,
                                    detail=f"local speech model unavailable ({type(exc).__name__})") from exc

        await check_session()
        if chant_busy.locked():  # one phrase at a time: the page sends no second one either
            raise HTTPException(status_code=429, detail="still listening to the last phrase")
        async with chant_busy:
            try:
                text = await ctx["recognize_connected"](request, hear, disconnected)
            except InterruptedError:
                await check_session()
                raise HTTPException(409, "The speech session changed.") from None
        await check_session()
        heard = re.findall(r"[a-z']+", text.lower())
        match = _grammar.match_closed_grammar(text) if heard else None
        stop = "stop" in heard or (match is not None and match.command == "stop")
        stop_res = voice_stop() if stop else None
        if not stop:
            request.state.audio_ticket = ticket
        # A guest, a latched STOP or a mic switched off meanwhile casts nothing; "stop" above still worked.
        silenced = stop or is_guest() or is_stopped() or voice_ctrl.state == "mic_off"
        allowed = set() if silenced else set(vocab)
        ms = round((time.perf_counter() - t0) * 1000.0, 1)
        if stop and isinstance(stop_res, dict) and (stop_res.get("incomplete") or stop_res.get("ok") is False):
            return JSONResponse(
                status_code=503,
                content={
                    "ok": False,
                    "stop": True,
                    "incomplete": True,
                    "error_code": "incomplete_stop",
                    "detail": "Arena STOP shutdown was incomplete",
                    "errors": list(stop_res.get("errors") or []),
                    "words": [],
                    "ms": ms,
                    "paused_tasks": [] if is_guest() else list(stop_res.get("paused_tasks") or []),
                    "sensors": stop_res.get("sensors"),
                    "phone_stop": stop_res.get("phone_stop"),
                },
                headers={"Cache-Control": "no-store"},
            )
        out = {"ok": True, "words": [w for w in heard if w in allowed], "ms": ms}
        if stop:
            out["stop"] = True
        return out

    _DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")

    @router.get("/assets/{digest}")
    async def arena_asset(request: Request, digest: str):
        check_origin = ctx.get("check_origin")
        check_token = ctx.get("check_token")
        if not callable(check_origin) or not callable(check_token):
            raise HTTPException(status_code=503, detail="arena asset auth guards not configured")
        check_origin(request)
        check_token(request)
        require_user_actor(request, "M3: HIVE cannot read Arena assets directly")
        if not _DIGEST_RE.fullmatch(digest):
            raise HTTPException(status_code=400, detail="asset digest must be 64 lowercase hex characters")
        assets_dir = ctx.get("arena_assets_dir")
        manifest_path = ctx.get("arena_assets_manifest")
        if not assets_dir or not manifest_path:
            raise HTTPException(status_code=404, detail="hashed arena assets not configured")
        def _has_link_or_reparse_in_ancestors(target: Path, *, stop_at: Path | None = None) -> bool:
            reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
            cur = Path(os.path.abspath(str(target)))
            stop = Path(os.path.abspath(str(stop_at))) if stop_at is not None else None
            while True:
                try:
                    st = os.lstat(cur)
                except FileNotFoundError:
                    pass
                else:
                    if stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & reparse):
                        return True
                if stop is not None and cur == stop:
                    return False
                if cur == cur.parent:
                    return False
                cur = cur.parent

        def _read_regular_no_link(target: Path, *, root_dir: Path | None = None) -> bytes:
            if _has_link_or_reparse_in_ancestors(target, stop_at=root_dir):
                raise PermissionError("symlink or reparse asset refused")
            resolved_target = target.resolve(strict=True)
            if root_dir is not None and not resolved_target.is_relative_to(root_dir):
                raise PermissionError("asset escapes configured directory")
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
            try:
                fd = os.open(str(resolved_target), flags)
            except OSError as exc:
                if exc.errno == getattr(errno, "ELOOP", None):
                    raise PermissionError("symlink asset refused") from None
                raise
            try:
                st_fd = os.fstat(fd)
                if not stat.S_ISREG(st_fd.st_mode):
                    raise PermissionError("asset is not a regular file")
                with os.fdopen(fd, "rb") as fh:
                    fd = -1
                    return fh.read()
            finally:
                if fd >= 0:
                    os.close(fd)

        raw_root = Path(assets_dir)
        raw_manifest = Path(manifest_path)
        if _has_link_or_reparse_in_ancestors(raw_root) or _has_link_or_reparse_in_ancestors(raw_manifest):
            raise HTTPException(status_code=403, detail="symlink or reparse arena asset path refused")
        root = raw_root.resolve()
        mpath = raw_manifest.resolve()
        if not mpath.is_file() or not root.is_dir():
            raise HTTPException(status_code=404, detail="arena assets manifest unavailable")
        try:
            manifest_bytes = await asyncio.to_thread(_read_regular_no_link, mpath)
            manifest = json.loads(manifest_bytes.decode("utf-8"))
        except PermissionError:
            raise HTTPException(status_code=403, detail="symlink or reparse arena manifest refused") from None
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="arena assets manifest unavailable") from None
        except (OSError, ValueError):
            raise HTTPException(status_code=500, detail="arena assets manifest unreadable") from None
        entry = (manifest.get("assets") or {}).get(digest)
        if not isinstance(entry, dict):
            raise HTTPException(status_code=404, detail="asset not in manifest")
        fname = str(entry.get("filename", ""))
        if not fname or "/" in fname or "\\" in fname or ".." in fname:
            raise HTTPException(status_code=500, detail="invalid manifest filename")
        fpath = root / fname
        try:
            data = await asyncio.to_thread(_read_regular_no_link, fpath, root_dir=root)
        except PermissionError:
            raise HTTPException(status_code=403, detail="symlink or reparse asset refused") from None
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="asset file missing") from None
        except OSError:
            raise HTTPException(status_code=404, detail="asset file missing") from None
        if hashlib.sha256(data).hexdigest() != digest:
            raise HTTPException(status_code=500, detail="asset integrity check failed")
        content_type = str(entry.get("content_type") or "application/octet-stream")
        return Response(
            content=data,
            media_type=content_type,
            headers={"Cache-Control": "private, max-age=31536000, immutable"},
        )

    return router
