"""Charter Step H7: voice-driven approvals by risk tier, read-only window focus reader, HIVE task hand-off.

Charter enforcement (§12 annotations):
- §3.4 / M1 (Risk tiers): T0 acts, T1 previews then needs a confirm, T2 needs a spoken READ-BACK that matches
  the exact action text (a bare "yes" is never enough), T3 is strictly blocked and can never be approved here.
  Declared tiers can only be raised by the effect kind, never lowered (an "irreversible" T0 is a T2).
- M4 (Stop): "stop" cancels every pending approval and latches Stop through the Membrane, zero model calls.
- §3.4 echo rule: an injected `echo_guard` lets the voice layer drop the system's own speech before it can approve.
- 3A (On-device): window focus is read with user32 metadata only (GetForegroundWindow / GetWindowTextW /
  GetWindowThreadProcessId): no screen capture, no input injection, no clicks. Titles are P0 and never logged.
- 5A (Inspectable): every approve / deny / block / expiry writes a plain-language provenance row.
- 3.5 (Speech budget): every spoken string is at most two sentences.
- M7: no countdown or loss framing; an unanswered approval just lapses and does nothing.
- Dictation and window control run against injectable actuators. The real OS actuator is BLOCKED: needs grant
  (OS input injection); nothing here clicks, types or switches windows on the host.
- §12: HANDSFREE_LEVEL and DATA_CLASS_MAX below; smoke tests in test_harmonia_channels.py.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import re
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol, Sequence

from scaffold.voice.grammar import match_closed_grammar

from . import firewall_gate, log_provenance, spoken

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "harmonia_channels.approvals_and_uia",
    "charter_subsections": ["3A", "5A", "M1", "M4", "M7"],
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "timely",
    "risk_tier": 2,
}

ALLOWED_WIN32_CALLS = frozenset({"GetForegroundWindow", "GetWindowTextLengthW", "GetWindowTextW", "GetWindowThreadProcessId"})
_TIER_FOR_EFFECT = {"read": 0, "local_write": 1, "outbound": 2, "irreversible": 2, "money": 3}
_EFFECT_FOR_TIER = {0: "read", 1: "local_write", 2: "irreversible", 3: "money"}
_LEAD_ASSENT = re.compile(r"^(?:(?:yes|yeah|yep|confirm|confirmed|ok|okay|do it|go ahead|please)\b[\s,]*)+")
MAX_READBACK_WORDS = 14


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", (text or "").lower().replace("'", "")).split())


def _first_sentence(text: str) -> str:
    return re.split(r"(?<=[.!?])\s", " ".join(text.split()), maxsplit=1)[0].rstrip(".!? ")


# --------------------------------------------------------------------------- approvals
@dataclass
class _Pending:
    action_id: str
    tier: int
    summary: str
    readback: str | None
    executor: Callable[[], Any] | None
    tool_id: str
    created: float
    attempts: int = 0


class ApprovalManager:
    """One pending approval at a time; the tier decides how it can be answered."""

    def __init__(self, membrane: Any, *, clock: Callable[[], float] = time.monotonic, ttl_s: float = 300.0,
                 max_attempts: int = 2, echo_guard: Callable[[str], bool] | None = None):
        self.membrane, self.clock, self.ttl_s = membrane, clock, ttl_s
        self.max_attempts, self.echo_guard = max_attempts, echo_guard
        self.pending: _Pending | None = None
        self._last_undo: tuple[str, Callable[[], Any]] | None = None

    # ---- helpers
    def _log(self, action: str, tier: int, why: str, action_id: str, **sig: Any) -> int:
        return log_provenance(self.membrane, f"approval:{action}", why, f"approvals.t{tier}", [{"action_id": action_id, **sig}])

    def _result(self, status: str, text: str, **extra: Any) -> dict[str, Any]:
        return {"status": status, "spoken": spoken(text), "model_calls": 0, **extra}

    # ---- propose
    def propose(self, action_id: str, *, summary: str, tier: int | None = None, tool_id: str = "hive",
                effect_kind: str | None = None, targets: Sequence[str] = (), executor: Callable[[], Any] | None = None) -> dict[str, Any]:
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,64}", action_id):
            raise ValueError("action_id must be 1-64 safe characters")
        if effect_kind is not None and effect_kind not in _TIER_FOR_EFFECT:
            raise ValueError(f"unknown effect_kind {effect_kind!r}")
        if tier is not None and tier not in (0, 1, 2, 3):
            raise ValueError("tier must be 0..3")
        summary = _first_sentence(summary)
        if not summary:
            raise ValueError("an action needs a one-sentence summary")
        eff = effect_kind or _EFFECT_FOR_TIER[tier if tier is not None else 1]
        eff_tier = max(tier if tier is not None else 0, _TIER_FOR_EFFECT[eff])  # declared tier can only go up
        self._expire()
        if self.pending is not None:
            return self._result("busy", "I am still waiting on your answer to the last request.", action_id=action_id, tier=eff_tier)
        if eff_tier == 3:  # T3 is never voice-only; no firewall escalation, no executor, no approval path
            self._log("blocked", 3, "That action moves money or secrets, so voice alone can never approve it.", action_id)
            return self._result("blocked", "I can't do that by voice. It needs your second factor, and that is not set up.",
                                action_id=action_id, tier=3)
        decision = firewall_gate(self.membrane, action_id=action_id, tool_id=tool_id, effect_kind=eff, targets=list(targets) or [f"{tool_id}/{action_id}"],
                                 risk_tier=eff_tier, preview=summary, reversible=eff in ("read", "local_write"))
        if decision.verdict == "BLOCK":
            self._log("blocked", eff_tier, "The safety firewall blocked this action before it could run.", action_id, rule=decision.rule_id)
            return self._result("blocked", f"I won't do that. {decision.why_plain}", action_id=action_id, tier=eff_tier, rule=decision.rule_id)
        if decision.verdict == "ESCALATE" and eff_tier < 2:
            eff_tier = 2  # suspicious or uncovered action text: demand a read-back
        pend = _Pending(action_id, eff_tier, summary, None, executor, tool_id, self.clock())
        if eff_tier == 0:
            return self._execute(pend)
        if eff_tier == 1:
            self.pending = pend
            return self._result("awaiting_confirm", f"{summary}. Say yes to go ahead, or no to cancel.", action_id=action_id, tier=1, preview=summary)
        if len(summary.split()) > MAX_READBACK_WORDS:
            if (tier or 0) >= 2 or _TIER_FOR_EFFECT[eff] >= 2:
                raise ValueError(f"a T2 summary must be {MAX_READBACK_WORDS} words or fewer so it can be read back")
            summary = " ".join(summary.split()[:MAX_READBACK_WORDS])  # escalated by the firewall: read back the opening words
        pend.readback = _norm(summary)
        self.pending = pend
        return self._result("awaiting_readback", f"Read back to confirm: {summary}. Or say no to cancel.", action_id=action_id, tier=2,
                            readback=pend.readback)

    # ---- respond
    def _expire(self) -> None:
        p = self.pending
        if p is not None and self.clock() - p.created > self.ttl_s:
            self.pending = None
            self._log("expired", p.tier, "No answer came, so the request lapsed and nothing ran.", p.action_id)

    def _cancel(self, status: str, why: str, text: str) -> dict[str, Any]:
        p, self.pending = self.pending, None
        assert p is not None
        self._log(status, p.tier, why, p.action_id)
        return self._result(status, text, action_id=p.action_id, tier=p.tier)

    def respond(self, utterance: str, *, source: str = "voice") -> dict[str, Any]:
        if source not in ("voice", "text", "gesture"):
            raise ValueError("source must be voice, text or gesture")
        self._expire()
        match = match_closed_grammar(utterance)
        if match is not None and match.command == "stop":  # M4: always works, zero model in the path
            had = self.pending
            if had is not None:
                self.pending = None
                self._log("denied", had.tier, "You said stop, so the request was cancelled.", had.action_id)
            self.membrane.override("stop", actor="user")
            return self._result("stopped", "Stopped.", action_id=had.action_id if had else None)
        p = self.pending
        if p is None:
            return self._result("idle", "There is nothing waiting for your approval.")
        if self.echo_guard is not None and source == "voice" and self.echo_guard(utterance):
            return self._result("ignored", "I ignored my own voice.", reason="self_echo", action_id=p.action_id)
        cmd = match.command if match else None
        if cmd == "confirm_no":
            return self._cancel("denied", "You said no, so nothing ran.", "Okay, cancelled.")
        if cmd == "read_back":
            return self._result("awaiting_readback" if p.tier == 2 else "awaiting_confirm", f"{p.summary}.", action_id=p.action_id,
                                tier=p.tier, readback=p.readback)
        if p.tier == 1:
            if cmd == "confirm_yes":
                return self._execute(p)
            return self._result("awaiting_confirm", "Say yes to go ahead, or no to cancel.", action_id=p.action_id, tier=1)
        # T2: only the exact spoken/typed read-back approves; gestures and a bare yes cannot.
        if source == "gesture":
            return self._result("awaiting_readback", "I need you to say it back out loud.", action_id=p.action_id, tier=2, readback=p.readback)
        said = _LEAD_ASSENT.sub("", _norm(utterance)).strip()
        if said and said == p.readback:
            return self._execute(p)
        p.attempts += 1
        if p.attempts >= self.max_attempts:
            return self._cancel("denied", "The read-back did not match twice, so I cancelled it.", "That did not match, so I cancelled it.")
        return self._result("awaiting_readback", f"That did not match. Say it back exactly: {p.summary}.", action_id=p.action_id, tier=2,
                            readback=p.readback, attempts=p.attempts)

    # ---- execute / undo
    def _execute(self, p: _Pending) -> dict[str, Any]:
        self.pending = None
        try:
            out = p.executor() if p.executor else None
        except Exception as exc:  # noqa: BLE001 - an executor failure is reported, never swallowed silently
            self._log("failed", p.tier, "The approved action failed, so nothing was changed by me.", p.action_id, error=type(exc).__name__)
            return self._result("failed", "That did not work, and I changed nothing else.", action_id=p.action_id, tier=p.tier,
                                error=type(exc).__name__)
        undo = out.pop("undo", None) if isinstance(out, dict) else None
        if callable(undo):
            self._last_undo = (p.action_id, undo)
        self._log("executed", p.tier, f"You approved a tier {p.tier} action and it ran.", p.action_id, undoable=callable(undo))
        return self._result("executed", f"Done: {p.summary}.", action_id=p.action_id, tier=p.tier, result=out)

    def undo_last(self) -> dict[str, Any]:
        if self._last_undo is None:
            return self._result("idle", "There is nothing to undo.")
        action_id, fn = self._last_undo
        self._last_undo = None
        fn()
        self._log("undone", 1, "You asked to undo the last action and it was reversed.", action_id)
        return self._result("undone", "Undone.", action_id=action_id)


# --------------------------------------------------------------------------- window focus reader
class WindowFocusReader:
    """Read-only foreground-window metadata via user32. No capture, no input, no clicks, no SendMessage."""

    def __init__(self, user32: Any = None, *, max_title: int = 120):
        if user32 is None and sys.platform == "win32":
            user32 = ctypes.windll.user32
            user32.GetForegroundWindow.restype = ctypes.c_void_p
            user32.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
            user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
            user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
        self._u = user32
        self.max_title = max_title

    @staticmethod
    def _clean(title: str, limit: int) -> tuple[str, bool]:
        title = re.sub(r"[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]", " ", title)
        title = " ".join(title.split())
        return title[:limit], len(title) > limit

    def read(self) -> dict[str, Any]:
        base = {"data_class": DATA_CLASS_MAX, "source": "user32.GetForegroundWindow", "available": False,
                "hwnd": None, "pid": None, "title": None, "title_truncated": False}
        if self._u is None:
            return base
        hwnd = self._u.GetForegroundWindow()
        if not hwnd:
            return {**base, "available": True}
        n = min(int(self._u.GetWindowTextLengthW(hwnd)), 1024)
        title, cut = "", False
        if n > 0:
            buf = ctypes.create_unicode_buffer(n + 1)
            self._u.GetWindowTextW(hwnd, buf, n + 1)
            title, cut = self._clean(buf.value, self.max_title)
        pid = ctypes.c_ulong(0)
        self._u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return {**base, "available": True, "hwnd": int(hwnd), "pid": int(pid.value) or None, "title": title or None,
                "title_truncated": cut}


# --------------------------------------------------------------------------- window commands + dictation
class WindowActuator(Protocol):
    def perform(self, verb: str, app: str) -> dict[str, Any]: ...


class RecordingActuator:
    """Default actuator: records the request and touches nothing. The real OS actuator is BLOCKED: needs grant."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def perform(self, verb: str, app: str) -> dict[str, Any]:
        self.calls.append((verb, app))
        return {"verb": verb, "app": app, "undo": (lambda: self.calls.append(("undo_" + verb, app)))}


_WINDOW_RE = re.compile(r"^(?:please\s+)?(open|launch|start|switch to|go to|close|quit|exit)\s+(?:the\s+)?([a-z0-9][a-z0-9 ._-]{0,39})$")
_VERB = {"open": "open", "launch": "open", "start": "open", "switch to": "switch", "go to": "switch",
         "close": "close", "quit": "close", "exit": "close"}


def parse_window_command(text: str) -> tuple[str, str] | None:
    m = _WINDOW_RE.match(_norm(text))
    return (_VERB[m.group(1)], m.group(2).strip()) if m else None


def window_command(approvals: ApprovalManager, actuator: WindowActuator, text: str) -> dict[str, Any]:
    """Core loop 5: open/switch are T1 (preview + confirm); close can lose work, so it is a T2 read-back."""
    parsed = parse_window_command(text)
    if parsed is None:
        return {"status": "unrecognised", "spoken": "I did not catch which app you meant.", "model_calls": 0}
    verb, app = parsed
    kind = "irreversible" if verb == "close" else "local_write"
    return approvals.propose(f"win-{verb}-{hashlib.sha256(app.encode()).hexdigest()[:8]}", summary=f"{verb} {app}", effect_kind=kind,
                             tool_id="window_control", targets=[f"window/{app}"], executor=lambda: actuator.perform(verb, app))


class DictationSink(Protocol):
    def write(self, text: str) -> None: ...
    def delete_last(self) -> None: ...


class MemoryDictationSink:
    def __init__(self) -> None:
        self.chunks: list[str] = []

    def write(self, text: str) -> None:
        self.chunks.append(text)

    def delete_last(self) -> None:
        if self.chunks:
            self.chunks.pop()

    @property
    def text(self) -> str:
        return " ".join(self.chunks)


class Dictation:
    """Core loop 4: one T1 confirm names the focused window; dictated lines then land in the sink and can be undone."""

    def __init__(self, approvals: ApprovalManager, sink: DictationSink, reader: WindowFocusReader | None = None):
        self.approvals, self.sink, self.reader = approvals, sink, reader
        self.active = False

    def begin(self) -> dict[str, Any]:
        win = self.reader.read() if self.reader else {"title": None}
        target = win["title"] or "the focused app"
        return self.approvals.propose("dictation-begin", summary=f"dictate into {target}", effect_kind="local_write",
                                      tool_id="dictation", targets=["focused_window"], executor=self._enable)

    def _enable(self) -> dict[str, Any]:
        self.active = True
        return {"dictation": "on", "undo": self._disable}

    def _disable(self) -> None:
        self.active = False

    def dictate(self, transcript: str) -> dict[str, Any]:
        if not self.active:
            return {"status": "inactive", "spoken": "Dictation is not on yet.", "model_calls": 0}
        text = " ".join(transcript.split())
        if not text or len(text) > 2000:
            raise ValueError("dictation line must be 1-2000 characters")
        self.sink.write(text)
        return {"status": "written", "spoken": "Written.", "chars": len(text), "model_calls": 0}

    def undo_line(self) -> dict[str, Any]:
        self.sink.delete_last()
        return {"status": "undone", "spoken": "Removed the last line.", "model_calls": 0}


# --------------------------------------------------------------------------- HIVE hand-off
def summarize_spoken(text: Any, max_sentences: int = 2, max_words: int = 40) -> str:
    if not isinstance(text, str):
        text = json.dumps(text, default=str, sort_keys=True)
    return spoken(re.sub(r"\s+", " ", text), max_sentences, max_words)


class HiveHandoff:
    """Core loop 6: give HIVE a task (T1 preview + confirm), then hear a concise result."""

    def __init__(self, membrane: Any, store: Any, approvals: ApprovalManager):
        self.membrane, self.store, self.approvals = membrane, store, approvals
        self.jobs: dict[str, str] = {}

    def request(self, task_text: str) -> dict[str, Any]:
        task = " ".join(task_text.split())
        if not task or len(task) > 500:
            raise ValueError("a HIVE task must be 1-500 characters")
        key = "harmonia-handoff:" + hashlib.sha256(task.encode()).hexdigest()[:16]

        def enqueue() -> dict[str, Any]:
            # A typed spec.kind job is never claimed by the shared worker loop; it waits for an explicit claim.
            job = self.store.enqueue_once(key, {"kind": "harmonia.handoff", "text": task, "data_class": DATA_CLASS_MAX,
                                                "source": "harmonia.voice"})
            self.jobs[key] = job
            return {"job_id": job}

        out = self.approvals.propose(key.split(":")[1], summary=f"hand this to HIVE: {task[:80]}", effect_kind="local_write",
                                     tool_id="hive.handoff", targets=["hive/store"], executor=enqueue)
        out["handoff_key"] = key
        return out

    def spoken_result(self, job_id: str) -> str:
        job = self.store.get_job(job_id)
        state, result = job["state"], job.get("result")
        if result is None:
            return spoken({"QUEUED": "HIVE has your task queued.", "RUNNING": "HIVE is working on it.", "VERIFYING": "HIVE is checking its work.", "REVIEWING": "HIVE is checking its work."}.get(state, f"HIVE reports {state.lower()}."))
        body = result.get("summary") or result.get("text") or result.get("message") if isinstance(result, Mapping) else result
        verb = {"PROMOTED": "finished", "REJECTED": "could not finish that", "BLOCKED": "is blocked on that", "RETRY_READY": "will retry that"}
        return summarize_spoken(f"HIVE {verb.get(state, 'reports ' + state.lower())}. {summarize_spoken(body if body else result, 1, 25)}")
