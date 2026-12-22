"""Kiosk document lifecycle: the one place that decides when a capability exists. No gi / WebKit imports.

The adapter user script is registered once, before the first load, and starts inert. This class mints a
capability only when the exact pinned URI has COMMITTED, hands it to the already-present adapter through
`ops.deliver`, and revokes it at every STARTED, failed load, web-process end and recovery. Every host message
is gated on the committed/live state, the exact URI and the capability; replies are re-checked against the
generation they were received under, so a late reply from before a reload or a recovery never completes.

`ops` (duck-typed) supplies: deliver(cap, generation, done) -> None, terminate() -> None, load() -> None,
write_state(dict) -> None, log(str) -> None, pin(uri) -> None (only with a fallback_uri: re-register the adapter
for that one exact URI). Recovery never touches the STOP latch or any job.

The screen is never left blank: an unexpected web-process end reloads the pinned page; if the primary page fails to
load, or its process ends CRASH_LIMIT times within CRASH_WINDOW_S, the pinned URI becomes `fallback_uri`. Super+Z on
the fallback page tries the primary page again.
"""
from __future__ import annotations

import time
from typing import Any, Callable

from kiosk_protocol import (
    DocumentSession,
    ProtocolError,
    exact_committed_uri,
    make_reply,
    peek_request_identity,
)

RECOVERY_TIMEOUT_S = 20.0
LIVE_PHASES = ("delivering", "live")
CRASH_LIMIT = 3
CRASH_WINDOW_S = 600.0


class KioskLifecycle:
    def __init__(self, session: DocumentSession, uri: str, ops: Any, *, bridge_on: bool = True,
                 clock: Callable[[], float] = time.monotonic, timeout: float = RECOVERY_TIMEOUT_S,
                 fallback_uri: str | None = None):
        self.session = session
        self.uri = uri  # the one pinned URI: the primary page, or fallback_uri after fall_back()
        self.primary_uri = uri
        self.fallback_uri = fallback_uri
        self.fallback_reason: str | None = None
        self.crashes: list[float] = []
        self.ops = ops
        self.bridge_on = bridge_on
        self.clock = clock
        self.timeout = timeout
        self.phase = "idle"  # idle | started | delivering | live | recovering | failed
        self.loaded = False
        self.failure: str | None = None
        self.recovering = False
        self.deadline: float | None = None
        self.overlaps_refused = 0
        self.terminate_error: str | None = None
        self.termination_reason: str | None = None
        self.expect_termination = False  # set by recover() once terminate() returned; consumed by the retired process's signal

    # ---- state ------------------------------------------------------------------------------------------
    def snapshot(self, current_uri: str = "") -> dict[str, Any]:
        return {
            "generation": self.session.generation,
            "uri": current_uri or "",
            "live": self.phase == "live" and bool(self.session.capability),
            "loaded": bool(self.loaded),
            "phase": self.phase,
            "recovering": self.recovering,
            "failure": self.failure,
            "terminate_error": self.terminate_error,
            "termination_reason": self.termination_reason,
            "overlaps_refused": self.overlaps_refused,
            "fallback_reason": self.fallback_reason,
            "crashes": len(self.crashes),
        }

    def _write(self, current_uri: str = "") -> None:
        self.ops.write_state(self.snapshot(current_uri))

    def _fail(self, why: str, current_uri: str = "") -> None:
        self.session.revoke()
        self.phase = "failed"
        self.failure = why
        self.recovering = False
        self.deadline = None
        self.ops.log("kiosk lifecycle failed: " + why)
        self._write(current_uri)

    # ---- WebKit load events -----------------------------------------------------------------------------
    def on_started(self, current_uri: str = "") -> None:
        """Every STARTED: revoke. Nothing is minted or delivered here (the load is only provisional)."""
        self.session.revoke()
        self.loaded = False
        self.phase = "started"  # a standing failure stays visible until a document goes live
        self._write(current_uri)

    def on_redirected(self, current_uri: str = "") -> None:
        self.session.revoke()
        self.phase = "started"
        self._write(current_uri)

    def on_committed(self, uri: str) -> None:
        """The only place a capability is minted: exact pinned URI, top frame, bridge available."""
        if not self.bridge_on:
            return self._fail("bridge_unavailable", uri)
        if not exact_committed_uri(uri, self.uri):
            return self._fail("wrong_document", uri)
        try:
            cap = self.session.mint(uri, top_frame=True)
        except ProtocolError as exc:
            return self._fail(exc.code, uri)
        self.phase = "delivering"
        generation = self.session.generation
        self._write(uri)

        def done(ok: bool, error: str = "") -> None:
            self.on_delivered(generation, ok, error)

        try:
            self.ops.deliver(cap, generation, done)
        except Exception as exc:  # the capability was never handed over: do not leave it live
            self._fail("deliver_error:" + type(exc).__name__, uri)

    def on_delivered(self, generation: int, ok: bool, error: str = "", current_uri: str = "") -> None:
        if generation != self.session.generation or self.phase != "delivering":
            return  # a late acknowledgement for a document that is already gone
        if not ok:
            return self._fail("deliver_failed:" + (error or "adapter_missing"), current_uri or self.uri)
        self.phase = "live"
        self.failure = None
        self.recovering = False
        self.deadline = None
        self._write(current_uri or self.uri)

    def on_finished(self, current_uri: str = "") -> None:
        self.loaded = True
        self._write(current_uri)

    def on_load_failed(self, failing_uri: str = "", error: str = "", cancelled: bool = False) -> None:
        self._fail("load_failed:" + (error or "unknown")[:80], failing_uri)
        if not cancelled and failing_uri == self.primary_uri and self.uri == self.primary_uri:
            self.fall_back("load_failed")

    def on_process_terminated(self, reason: str) -> None:
        self.termination_reason = reason
        if self.expect_termination and reason == "terminated-by-api":
            # The retired process's signal, arriving once. If a replacement already committed, it is not ours to revoke.
            self.expect_termination = False
            if self.phase in LIVE_PHASES:
                self._write()
                return
            self.session.revoke()
            if self.recovering:
                self.phase = "recovering"
            self._write()
            return
        self.session.revoke()
        if self.recovering and reason == "terminated-by-api":
            self.phase = "recovering"  # expected: recover() asked for it and is about to reload
            self._write()
            return
        self._fail("web_process_" + reason)
        now = self.clock()
        self.crashes = [t for t in self.crashes if now - t < CRASH_WINDOW_S] + [now]
        if len(self.crashes) < CRASH_LIMIT:
            self.ops.load()  # a dead web view is a blank screen: reload the pinned page
        else:
            self.fall_back("crash_loop")  # already on the fallback: stop reloading, the host notice stays up

    # ---- fallback ----------------------------------------------------------------------------------------
    def _pin(self, uri: str) -> None:
        self.session.revoke()
        self.uri = self.session.committed_uri = uri
        self.ops.pin(uri)

    def fall_back(self, why: str) -> bool:
        """Re-pin to the fallback page and load it. False if there is none, or the kiosk is already on it."""
        if not self.fallback_uri or self.uri == self.fallback_uri:
            return False
        self.fallback_reason = why
        self.crashes = []
        self.phase = "idle"
        self.ops.log("kiosk: the Home Room failed (%s): loading the flat desk page" % why)
        self._pin(self.fallback_uri)
        self._write()
        self.ops.load()
        return True

    # ---- gates ------------------------------------------------------------------------------------------
    def gate(self, uri: str | None, top_frame: bool = True) -> str | None:
        """Refusal code for a host message, or None. Order: committed state, exact URI, top frame."""
        if self.phase not in LIVE_PHASES or not self.session.capability or not self.session.document_uri:
            return "not_committed"
        if not exact_committed_uri(uri, self.uri):
            return "wrong_document"
        if not top_frame:
            return "subframe"
        return None

    def ticket(self) -> tuple[int, str | None]:
        return (self.session.generation, self.session.capability)

    def ticket_current(self, ticket: tuple[int, str | None]) -> bool:
        return ticket == self.ticket()

    def refuse(self, raw: Any, code: str) -> dict[str, Any]:
        req_id, cap = peek_request_identity(raw)
        return make_reply(req_id, cap, ok=False, error=code)

    # ---- recovery (Super+Z) -----------------------------------------------------------------------------
    def tick(self) -> None:
        if self.recovering and self.deadline is not None and self.clock() > self.deadline:
            self._fail("recovery_timeout")

    def recover(self) -> str:
        """Revoke first, terminate the web process, reload. One recovery at a time, bounded by a timeout."""
        self.tick()
        if self.recovering:
            self.overlaps_refused += 1
            self.ops.log("kiosk recovery already in flight: second request refused")
            self._write()
            return "overlap_refused"
        self.crashes = []
        if self.uri != self.primary_uri:  # Super+Z on the flat desk: try the Home Room again
            self.fallback_reason = None
            self._pin(self.primary_uri)
        self.session.recover()  # revoke first; the Stop latch and jobs live elsewhere and are not touched
        self.recovering = True
        self.deadline = self.clock() + self.timeout
        self.phase = "recovering"
        self.loaded = False
        self.failure = None
        self.terminate_error = None
        self.termination_reason = None
        self.expect_termination = True  # set first: WebKit may emit the signal inside terminate()
        try:
            self.ops.terminate()
        except Exception as exc:
            self.expect_termination = False
            self.terminate_error = type(exc).__name__ + ": " + str(exc)[:120]
            self.ops.log("kiosk recovery: terminate failed: " + self.terminate_error)
        try:
            self.ops.load()
        except Exception as exc:
            self._fail("reload_error:" + type(exc).__name__)
            return "failed"
        self._write()
        return "started"
