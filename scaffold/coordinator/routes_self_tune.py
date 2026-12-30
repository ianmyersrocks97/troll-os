"""Self-tuning in the coordinator: the owner's controls, the learned router in watch-only mode and one quiet background beat."""
from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Request

from scaffold.learning.self_tune import SelfTuner, shadow_router
from scaffold.v4_governance.vram_broker import hear_fullscreen

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
HOURLY = 60   # beats; one beat is a minute


def attach_watcher(tuner: SelfTuner, router: Any, episodes: Any, keys: dict) -> None:
    """Give the live router a learned shadow. It is logged beside the real choice and never followed."""
    artifact, tuner.shadow_message = shadow_router(episodes, keys["episode_verifier"], keys["episode_signer"])
    if artifact is not None:
        router.set_shadow_artifact(artifact)


def saved_corrections(tasks: Any) -> list[tuple[str, str, str]]:
    """Text the owner really changed after a result existed. Newest last, so the last word on an input wins."""
    found = [(c["at"], str(c["field"]), c["from"], c["to"]) for t in tasks.list_tasks() for c in t.get("corrections", ())
             if isinstance(c["from"], str) and isinstance(c["to"], str) and c["from"].strip() and c["to"].strip()]
    return [c[1:] for c in sorted(found)]


class Background:
    """The one background thread. It starts with the coordinator and ends with it."""

    def __init__(self, tuner: SelfTuner, extra: Callable[[int], Any]):
        self.tuner, self.extra, self._stop, self._thread = tuner, extra, threading.Event(), None

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self.tuner.run, args=(self._stop, self.extra), daemon=True, name="self-tune")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.tuner.wake.set()
        if self._thread is not None:
            self._thread.join(20)
            if self._thread.is_alive():
                logging.getLogger(__name__).warning("self-tuning did not end in time")
                return
        self.tuner.close()


def build_router(tuner: SelfTuner, require_user: Callable[[Request, str], None],
                 read_json: Callable[..., Any],
                 bridge_runner: Callable[..., dict[str, Any]] | None = None,
                 bridge_ticket_fn: Callable[[], Any] | None = None) -> APIRouter:
    router = APIRouter(prefix="/api/self-tune")
    _fallback_bridge_lock = threading.Lock()

    async def act(request: Request, action: Callable[[], str]) -> dict[str, Any]:
        require_user(request, "M3: only the user can control self-tuning")
        message = action()   # memory only, so it holds from this moment
        return {"ok": True, "message": message, "saved": await asyncio.to_thread(tuner.settle)}

    @router.get("/status")
    async def status(request: Request):
        require_user(request, "M3: only the user can read self-tuning")
        return {"ok": True, **tuner.status()}

    @router.post("/undo")
    async def undo(request: Request):
        require_user(request, "M3: only the user can control self-tuning")
        entry = (await read_json(request, allow_empty=True)).get("entry")   # the change the page showed, if it names one
        if entry is not None and not isinstance(entry, str):
            raise HTTPException(400, "Name the change as it was shown.")
        try:
            return await act(request, lambda: tuner.roll_back(entry))
        except LookupError as exc:
            raise HTTPException(409, str(exc)) from None

    @router.post("/pause")
    async def pause(request: Request):
        return await act(request, tuner.pause)

    @router.post("/resume")
    async def resume(request: Request):
        return await act(request, tuner.resume)

    @router.post("/screen")
    async def screen(request: Request):
        """From the person's own desktop (the troll-home extension): is another app full screen. No names, nothing stored.

        This is advice, not proof: any program that runs as that person can say it too. It only decides whether tuning and local
        models leave the graphics card alone, so a wrong word can hold AI work up or let it run beside a game. STOP, passwords
        and permissions never depend on it."""
        require_user(request, "M3: only the person's own desktop can say this")
        body = await read_json(request)
        if set(body) != {"full", "at"} or not hear_fullscreen(body["full"], body["at"]):
            raise HTTPException(400, "Say only yes or no, and when.")
        return {"ok": True}

    @router.post("/verdict")
    async def verdict(request: Request):
        require_user(request, "M3: only the user can judge answers")
        body = await read_json(request)
        if type(body.get("right")) is not bool or not isinstance(body.get("action_id", ""), str):
            raise HTTPException(400, "Say whether the answer was right or wrong.")
        return await act(request, lambda: tuner.judge(body["right"], body.get("action_id") or None))

    @router.post("/try")
    async def try_next(request: Request):
        require_user(request, "M3: only the user can choose what is tested")
        body = await read_json(request)
        try:
            return {"ok": True, "message": tuner.try_next(body.get("setting"))}
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from None

    @router.post("/bridge")
    async def run_bridge(request: Request):
        """Run one bounded, propose-only cohesive self-learning cycle (Flight -> HIVE Sleep -> Review Leads -> Obsidian)."""
        require_user(request, "M3: only the user can trigger the self-learning bridge")
        ticket = bridge_ticket_fn() if bridge_ticket_fn is not None else None
        body = await read_json(request, allow_empty=True)
        if not isinstance(body, dict) or not set(body) <= {"probe_services"}:
            raise HTTPException(400, "Only optional boolean 'probe_services' is accepted.")
        probe = body.get("probe_services", True)
        if type(probe) is not bool:
            raise HTTPException(400, "'probe_services' must be true or false.")
        try:
            if bridge_runner is not None:
                if bridge_ticket_fn is not None:
                    return await asyncio.to_thread(bridge_runner, probe, ticket)
                return await asyncio.to_thread(bridge_runner, probe)
            if not _fallback_bridge_lock.acquire(blocking=False):
                raise HTTPException(409, "A self-learning bridge cycle is already running.")
            try:
                if tuner is not None and getattr(tuner, "paused", False):
                    raise HTTPException(409, "Self-tuning is paused; resume before running the bridge.")
                from scaffold.learning import improvement_bridge

                return await asyncio.to_thread(
                    improvement_bridge.run_cohesive_cycle,
                    probe_services=probe,
                    guard=(lambda: not getattr(tuner, "paused", False)) if tuner is not None else (lambda: True),
                )
            finally:
                _fallback_bridge_lock.release()
        except InterruptedError:
            raise HTTPException(409, "Self-learning bridge cycle yielded to STOP, pause, or profile change.") from None
        except TimeoutError:
            raise HTTPException(504, "Self-learning bridge cycle exceeded its wall-clock deadline.") from None

    return router


def hourly_work(tuner: SelfTuner, busy: Callable[[], str | None], watcher: Callable[[], None],
                maintenance: Callable[[], Any]) -> Callable[[int], None]:
    """Everything else that belongs on the quiet clock. It yields exactly like tuning does."""
    def work(beat: int) -> None:
        if beat % HOURLY in (1, 0) and busy() is None:
            (watcher if beat % HOURLY else maintenance)()
    return work
