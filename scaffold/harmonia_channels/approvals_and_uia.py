"""Charter Step H7: voice-driven approvals by risk tier, read-only window focus reader, HIVE task hand-off.

Charter enforcement (§12 annotations):
- §3.4 / M1 (Risk tiers): T0 acts, T1 previews then needs a confirm, T2 needs spoken "yes <OS name>" (e.g.
  "yes HexGenieOS", "yes HIVE") or a spoken/typed READ-BACK matching the exact action text (a bare "yes" or
  gesture is never enough), T3 is strictly blocked and can never be approved here.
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

from contextlib import ExitStack, nullcontext
import ctypes
import hashlib
import inspect
import json
import math
import queue
import re
import sqlite3
import sys
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol, Sequence

from scaffold.harmonia.egress import check_egress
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
_OS_CONFIRM_PHRASES = frozenset({
    "yes hexgenieos",
    "yes hexgenie os",
    "yes hexgenie",
    "yes genieos",
    "yes genie os",
    "yes hive",
    "yes hiveos",
    "yes hive os",
})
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
    epoch: int
    generation: int
    attempts: int = 0


class ApprovalManager:
    """One pending approval at a time; the tier decides how it can be answered."""

    def __init__(self, membrane: Any, *, clock: Callable[[], float] = time.monotonic, ttl_s: float = 300.0,
                 max_attempts: int = 2, echo_guard: Callable[[str], bool] | None = None):
        self.membrane, self.clock, self.ttl_s = membrane, clock, ttl_s
        self.max_attempts, self.echo_guard = max_attempts, echo_guard
        # Only protect in-memory admission. No callbacks, executor or storage under this lock.
        self._approval_lock = threading.Lock()
        self._epoch = 0
        self._saving_stop = False
        self.pending: _Pending | None = None
        self._last_undo: tuple[str, Callable[[], Any]] | None = None

    # ---- helpers
    def _log(self, action: str, tier: int, why: str, action_id: str, **sig: Any) -> int:
        return log_provenance(self.membrane, f"approval:{action}", why, f"approvals.t{tier}", [{"action_id": action_id, **sig}])

    def _result(self, status: str, text: str, **extra: Any) -> dict[str, Any]:
        return {"status": status, "spoken": spoken(text), "model_calls": 0, **extra}

    def _request_stop(self) -> tuple[int, _Pending | None]:
        """Immediately invalidate pending and in-flight work, even if the drive stalls."""
        with self._approval_lock:
            self._epoch += 1
            self._saving_stop = True
            old, self.pending = self.pending, None
            return self._epoch, old

    def _saved_stop(self, epoch: int) -> None:
        with self._approval_lock:
            if self._epoch == epoch:
                # The durable firewall now owns Stop. A failed save stays locally blocked.
                self._saving_stop = False

    def _admit(self, p: _Pending, *, publish: bool = False) -> bool:
        """One handoff for a preview, immediate read or confirmed execution."""
        state = self.membrane.control_state()
        with self._approval_lock:
            if (self._saving_stop or p.epoch != self._epoch or state["stop_latched"]
                    or state["generation"] != p.generation):
                if self.pending is p:
                    self.pending = None
                return False
            if self.pending is not (None if publish or p.tier == 0 else p):
                return False
            self.pending = p if publish else None
            return True

    def _blocked(self, action_id: str, tier: int) -> dict[str, Any]:
        return self._result("blocked", "The request is no longer active.", action_id=action_id, tier=tier)

    # ---- propose
    def propose(self, action_id: str, *, summary: str, tier: int | None = None, tool_id: str = "hive",
                effect_kind: str | None = None, targets: Sequence[str] = (), executor: Callable[[], Any] | None = None,
                data_class: str = "P0", profile_boundaries: dict[str, Any] | None = None) -> dict[str, Any]:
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
        with self._approval_lock:
            epoch, stopping = self._epoch, self._saving_stop
        if stopping:
            return self._blocked(action_id, eff_tier)
        self._expire()
        if self.pending is not None:
            return self._result("busy", "I am still waiting on your answer to the last request.", action_id=action_id, tier=eff_tier)
        if eff_tier == 3:  # T3 is never voice-only; no firewall escalation, no executor, no approval path
            self._log("blocked", 3, "That action moves money or secrets, so voice alone can never approve it.", action_id)
            return self._result("blocked", "I can't do that by voice. It needs your second factor, and that is not set up.",
                                action_id=action_id, tier=3)
        if eff == "outbound":
            try:
                check_egress(
                    tool_id,
                    data_class,
                    is_local=False,
                    route_max_class="P2",
                    opted_in_p1=False,
                    membrane=self.membrane,
                    profile_boundaries=profile_boundaries,
                )
            except PermissionError as exc:
                self._log("blocked", eff_tier, "The egress gate blocked this outbound action before approval.", action_id, rule="egress.outbound_blocked")
                return self._result("blocked", f"I won't send that out. {exc}", action_id=action_id, tier=eff_tier, rule="egress.outbound_blocked")
        generation = self.membrane.control_state()["generation"]
        decision = firewall_gate(self.membrane, action_id=action_id, tool_id=tool_id, effect_kind=eff, targets=list(targets) or [f"{tool_id}/{action_id}"],
                                 risk_tier=eff_tier, preview=summary, reversible=eff in ("read", "local_write"),
                                 data_class=data_class)
        if decision.verdict == "BLOCK":
            self._log("blocked", eff_tier, "The safety firewall blocked this action before it could run.", action_id, rule=decision.rule_id)
            return self._result("blocked", f"I won't do that. {decision.why_plain}", action_id=action_id, tier=eff_tier, rule=decision.rule_id)
        if decision.verdict == "ESCALATE" and eff_tier < 2:
            eff_tier = 2  # suspicious or uncovered action text: demand a read-back
        pend = _Pending(action_id, eff_tier, summary, None, executor, tool_id, self.clock(), epoch, generation)
        if eff_tier == 0:
            return self._execute(pend)
        if eff_tier == 1:
            if not self._admit(pend, publish=True):
                return self._blocked(action_id, eff_tier)
            return self._result("awaiting_confirm", f"{summary}. Say yes to go ahead, or no to cancel.", action_id=action_id, tier=1, preview=summary)
        if len(summary.split()) > MAX_READBACK_WORDS:
            if (tier or 0) >= 2 or _TIER_FOR_EFFECT[eff] >= 2:
                raise ValueError(f"a T2 summary must be {MAX_READBACK_WORDS} words or fewer so it can be read back")
            summary = " ".join(summary.split()[:MAX_READBACK_WORDS])  # escalated by the firewall: read back the opening words
        pend.readback = _norm(summary)
        if not self._admit(pend, publish=True):
            return self._blocked(action_id, eff_tier)
        return self._result("awaiting_readback", f"Say your OS confirm phrase or read back to confirm: {summary}. Or say no to cancel.", action_id=action_id, tier=2,
                            readback=pend.readback)

    # ---- respond
    def _expire(self) -> None:
        p = self.pending
        if p is not None and self.clock() - p.created > self.ttl_s:
            with self._approval_lock:
                if self.pending is not p:
                    return
                self.pending = None
            self._log("expired", p.tier, "No answer came, so the request lapsed and nothing ran.", p.action_id)

    def _cancel(self, p: _Pending, status: str, why: str, text: str) -> dict[str, Any]:
        with self._approval_lock:
            if self.pending is not p:
                return self._result("idle", "There is nothing waiting for your approval.")
            self.pending = None
        self._log(status, p.tier, why, p.action_id)
        return self._result(status, text, action_id=p.action_id, tier=p.tier)

    def respond(self, utterance: str, *, source: str = "voice") -> dict[str, Any]:
        if source not in ("voice", "text", "gesture"):
            raise ValueError("source must be voice, text or gesture")
        match = match_closed_grammar(utterance)
        if match is not None and match.command == "stop":  # M4: always works, zero model in the path
            epoch, had = self._request_stop()
            self.membrane.override("stop", actor="user")
            self._saved_stop(epoch)
            if had is not None:
                self._log("denied", had.tier, "You said stop, so the request was cancelled.", had.action_id)
            return self._result("stopped", "Stopped.", action_id=had.action_id if had else None)
        self._expire()
        p = self.pending
        if p is None:
            return self._result("idle", "There is nothing waiting for your approval.")
        echo = self.echo_guard is not None and source == "voice" and self.echo_guard(utterance)
        if self.pending is not p:
            return self._result("idle", "There is nothing waiting for your approval.")
        if echo:
            return self._result("ignored", "I ignored my own voice.", reason="self_echo", action_id=p.action_id)
        cmd = match.command if match else None
        if cmd == "confirm_no":
            return self._cancel(p, "denied", "You said no, so nothing ran.", "Okay, cancelled.")
        if cmd == "read_back":
            return self._result("awaiting_readback" if p.tier == 2 else "awaiting_confirm", f"{p.summary}.", action_id=p.action_id,
                                tier=p.tier, readback=p.readback)
        if p.tier == 1:
            if cmd == "confirm_yes":
                return self._execute(p)
            return self._result("awaiting_confirm", "Say yes to go ahead, or no to cancel.", action_id=p.action_id, tier=1)
        # T2: only "yes <OS name>" (with echo_guard when spoken) or the exact spoken/typed read-back approves; gestures and a bare yes cannot.
        if source == "gesture":
            return self._result("awaiting_readback", "I need your spoken OS confirm phrase or an exact read back.", action_id=p.action_id, tier=2, readback=p.readback)
        normed = _norm(utterance)
        said = _LEAD_ASSENT.sub("", normed).strip()
        if normed in _OS_CONFIRM_PHRASES:
            if source == "voice" and self.echo_guard is None:
                return self._result(
                    "awaiting_readback",
                    f"Voice OS confirmation needs active echo protection. Say it back exactly: {p.summary}.",
                    action_id=p.action_id,
                    tier=2,
                    readback=p.readback,
                    reason="echo_guard_required",
                )
            return self._execute(p)
        if said and said == p.readback:
            return self._execute(p)
        p.attempts += 1
        if p.attempts >= self.max_attempts:
            return self._cancel(p, "denied", "The read-back did not match twice, so I cancelled it.", "That did not match, so I cancelled it.")
        return self._result("awaiting_readback", f"That did not match. Say it back exactly: {p.summary}.", action_id=p.action_id, tier=2,
                            readback=p.readback, attempts=p.attempts)

    # ---- execute / undo
    def _execute(self, p: _Pending) -> dict[str, Any]:
        if not self._admit(p):
            return self._blocked(p.action_id, p.tier)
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


# --------------------------------------------------------------------------- Pilot safety gates & kill switch (Focus 14 / S3, BR2-1/2, IR2-1)
_INTEGRITY_RANK: dict[str, int] = {
    "untrusted": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "system": 4,
}
_PASSWORD_CONTROL_TYPES: frozenset[str] = frozenset({"password", "passwordbox", "secret", "pin"})
_CONFUSABLES_TABLE = str.maketrans(
    {
        # Cyrillic homoglyphs
        "\u0430": "a", "\u0410": "A",
        "\u0432": "b", "\u0412": "B",
        "\u0441": "c", "\u0421": "C",
        "\u0435": "e", "\u0415": "E",
        "\u043d": "h", "\u041d": "H",
        "\u0456": "i", "\u0406": "I",
        "\u0458": "j", "\u0408": "J",
        "\u043a": "k", "\u041a": "K",
        "\u043c": "m", "\u041c": "M",
        "\u043e": "o", "\u041e": "O",
        "\u0440": "p", "\u0420": "P",
        "\u0455": "s", "\u0405": "S",
        "\u0442": "t", "\u0422": "T",
        "\u0445": "x", "\u0425": "X",
        "\u0443": "y", "\u0423": "Y",
        # Greek homoglyphs
        "\u03b1": "a", "\u0391": "A",
        "\u03b5": "e", "\u0395": "E",
        "\u03bf": "o", "\u039f": "O",
        "\u03c1": "p", "\u03a1": "P",
        "\u03c4": "t", "\u03a4": "T",
        "\u03c7": "x", "\u03a7": "X",
        "\u03ba": "k", "\u039a": "K",
        "\u03b9": "i", "\u0399": "I",
        "\u03bd": "v",
        # Lisu homoglyphs (BR2-2)
        "\ua4d0": "B", "\ua4d1": "P", "\ua4d2": "D", "\ua4d3": "T",
        "\ua4d6": "G", "\ua4d7": "K", "\ua4dc": "J", "\ua4dd": "C",
        "\ua4de": "Z", "\ua4df": "F", "\ua4e0": "M", "\ua4e1": "N",
        "\ua4e2": "L", "\ua4e3": "S", "\ua4e6": "V", "\ua4e7": "H",
        "\ua4ea": "W", "\ua4eb": "X", "\ua4ec": "Y", "\ua4ee": "A",
        "\ua4f0": "E", "\ua4f2": "I", "\ua4f3": "O", "\ua4f4": "U",
    }
)
# Substring stems matched anywhere in the text (no word boundaries) so camelCase/joined UIA names
# like PasswordManager, SignInPage, LoginWindow, mypassword, and non-English equivalents hit T3 (BR2-2).
_SENSITIVE_SUBSTRING_RE = re.compile(
    r"(?:"
    r"password|passwort|kennwort|passphrase|matkhau|パスワード|пароль|密码|motdepasse|contrasena|"
    r"senha|wachtwoord|losenord|sifre|haslo|katasandi|salasana|"
    r"signin|signon|login|logon|credential|keychain|bitwarden|1password|keepass|"
    r"authenticator|totp|2fa|sshkey|apikey|privatekey|"
    r"seedphrase|metamask|ledgerlive|exodus|paypal|stripe|venmo|coinbase|zelle|cashapp|"
    r"applepay|googlepay|amazonpay|creditcard|debitcard|"
    r"cardnumber|checkout|billing|buynow|placeorder|paynow|"
    r"sendmoney|transferfunds|wiretransfer|"
    r"verificationcode|onetimecode|recoverycode|"
    r"regedit|diskpart|diskmanagement|devicemanager|taskmanager|"
    r"controlpanel|bitlocker|bcdedit|powershelladmin|"
    r"uninstall|factoryreset|resetthispc|deleteaccount|"
    r"deleteall|removeall|removeitem|cleardisk|shutdown|reboot"
    r")",
    re.IGNORECASE,
)
_LEET_TABLE = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})
# Short / ambiguous tokens matched with word or CLI-flag boundaries.
_SENSITIVE_WORD_RE = re.compile(
    r"(?:"
    r"\b("
    r"pwd|cvv|otps?|pin\s*codes?|vaults?|secrets?|payments?|purchases?|wallets?|banks?|banking|crypto|"
    r"uac|admins?|administrators?|elevated|sudo|runas|registr(?:y|ies)|format(?:ting)?|wipe|wiping|erase|erasing"
    r")\b"
    r"|\brm\s+-[a-z]*[rf]"
    r"|\bdel\s+/[sqf]"
    r"|\brd\s+/s"
    r")",
    re.IGNORECASE,
)


def _strip_format_chars(text: str) -> str:
    """Apply NFKD and strip ALL Unicode format ('Cf'), combining ('Mn','Me'), CGJ (U+034F), and Braille blank (U+2800)."""
    nfkd = unicodedata.normalize("NFKD", text or "")
    return "".join(
        ch
        for ch in nfkd
        if ch not in ("\u034f", "\u2800") and unicodedata.category(ch) not in ("Cf", "Mn", "Me")
    )


def _script_bucket(ch: str) -> str | None:
    if not ch.isalpha():
        return None
    name = unicodedata.name(ch, "")
    if "LATIN" in name:
        return "LATIN"
    if "CYRILLIC" in name:
        return "CYRILLIC"
    if "GREEK" in name:
        return "GREEK"
    if "LISU" in name:
        return "LISU"
    if "HIRAGANA" in name or "KATAKANA" in name or "CJK" in name:
        return "CJK"
    if "ARABIC" in name:
        return "ARABIC"
    if "HEBREW" in name:
        return "HEBREW"
    return "OTHER"


def _has_mixed_scripts(text: str) -> bool:
    """Detect mixed-script spoofing (e.g. Latin + Cyrillic/Lisu/Greek homoglyphs in one string)."""
    scripts: set[str] = set()
    for ch in _strip_format_chars(text):
        b = _script_bucket(ch)
        if b is not None:
            scripts.add(b)
            if len(scripts) > 1:
                return True
    return False


def _fold_sensitive_text(text: str) -> str:
    return _strip_format_chars(text).translate(_CONFUSABLES_TABLE)


@dataclass(frozen=True)
class PilotTargetDescriptor:
    """Metadata describing a UI Automation target before Pilot actuation (read-only; P0 titles never logged).

    Integrity levels default to ``""`` (unknown) so an unread integrity level always fails closed (B4).
    """

    app_name: str
    window_title: str = ""
    control_type: str = ""
    is_password: bool = False
    integrity_level: str = ""
    process_integrity_level: str = ""


def classify_pilot_target(
    target: PilotTargetDescriptor,
    *,
    summary: str = "",
) -> tuple[int, str | None]:
    """Classify a Pilot UIA target. Elevated/unknown, mixed-script, password, payment, credential, and destructive targets map to T3."""
    target_rank = _INTEGRITY_RANK.get((target.integrity_level or "").strip().lower())
    proc_rank = _INTEGRITY_RANK.get((target.process_integrity_level or "").strip().lower())
    # B4: Refuse unknown/unread integrity, ANY high/system target regardless of process level, or target > process.
    if (
        target_rank is None
        or proc_rank is None
        or target_rank >= _INTEGRITY_RANK["high"]
        or target_rank > proc_rank
    ):
        return 3, "elevated_integrity_refused"
    raw_combined = " ".join(
        part for part in (target.app_name, target.window_title, target.control_type, summary) if part
    )
    folded_ctrl = _fold_sensitive_text(target.control_type).strip().lower()
    if target.is_password or folded_ctrl in _PASSWORD_CONTROL_TYPES:
        return 3, "password_field_t3"
    if _has_mixed_scripts(raw_combined):
        return 3, "mixed_script_t3"
    stripped = _strip_format_chars(raw_combined)
    combined = stripped.translate(_CONFUSABLES_TABLE)
    # I4-1: Strip ALL non-alphanumeric separators (bullets, en-dash, U+2011, quotes, parens, etc.)
    # Note: compacting fails closed (T3) on rare cross-word joins like "Blog Index" -> "blogindex".
    compact_raw = "".join(ch for ch in stripped if ch.isalnum())
    compact = "".join(ch for ch in combined if ch.isalnum())
    leet_compact = compact.translate(_LEET_TABLE)
    if (
        _SENSITIVE_SUBSTRING_RE.search(stripped)
        or _SENSITIVE_SUBSTRING_RE.search(compact_raw)
        or _SENSITIVE_SUBSTRING_RE.search(combined)
        or _SENSITIVE_SUBSTRING_RE.search(compact)
        or _SENSITIVE_SUBSTRING_RE.search(leet_compact)
        or _SENSITIVE_WORD_RE.search(combined)
    ):
        return 3, "sensitive_target_t3"
    return 1, None


def pilot_window_command(
    approvals: ApprovalManager,
    actuator: WindowActuator,
    text: str,
    *,
    target: PilotTargetDescriptor | None = None,
) -> dict[str, Any]:
    """Permissioned Pilot wrapper enforcing T3 refusal on missing, elevated, password, payment, credential, or destructive targets.

    Real OS actuation remains BLOCKED until an owner grant; ``RecordingActuator`` stays default.
    """
    if target is None:
        # I6: Never skip classification when target metadata is missing; fail closed at T3.
        action_id = f"pilot-t3-{hashlib.sha256(('missing|' + (text or '')).encode()).hexdigest()[:12]}"
        out = approvals.propose(
            action_id,
            summary="pilot blocked: missing target",
            tier=3,
            effect_kind="money",
            tool_id="pilot_uia",
            targets=["pilot/unknown"],
            executor=None,
        )
        out["pilot_block_reason"] = "missing_target_descriptor"
        return out

    tier, block_reason = classify_pilot_target(target, summary=text)
    if tier == 3:
        # Never log raw P0 window titles in the summary passed to provenance.
        safe_app = re.sub(r"[^a-zA-Z0-9._ -]+", "", target.app_name or "target").strip()[:32] or "target"
        id_material = f"{safe_app}|{block_reason or ''}|{text or ''}"
        action_id = f"pilot-t3-{hashlib.sha256(id_material.encode()).hexdigest()[:12]}"
        out = approvals.propose(
            action_id,
            summary=f"pilot blocked on {safe_app}",
            tier=3,
            effect_kind="money",
            tool_id="pilot_uia",
            targets=[f"pilot/{safe_app}"],
            executor=None,
        )
        out["pilot_block_reason"] = block_reason
        return out
    return window_command(approvals, actuator, text)


class PilotAbortWatcher:
    """Isolated-thread Pilot hardware abort watcher (double-Esc or mouse-move -> global Membrane STOP).

    Runs on a dedicated watcher thread so a hung actuator thread cannot prevent stop latching.
    Latches global STOP via ``membrane.latch_stop_isolated(actor="user")`` on its own independent
    WAL connection (plaintext or encrypted SQLCipher) so it never shares or commits a main-thread
    transaction (BR2-1), retries transient lock failures, verifies post-commit ``stop_latched=True``,
    and notifies ``on_stop`` even if the DB latch fails so the actuator can halt locally (IR2-1).
    """

    def __init__(
        self,
        membrane: Any,
        *,
        approvals: ApprovalManager | None = None,
        on_stop: Callable[[str], None] | None = None,
        double_esc_window_s: float = 0.6,
        mouse_move_threshold_px: float = 48.0,
        latch_retries: int = 3,
        latch_retry_delay_s: float = 0.015,
        busy_timeout_ms: int = 150,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if double_esc_window_s <= 0.0 or not math.isfinite(double_esc_window_s):
            raise ValueError("double_esc_window_s must be finite positive")
        if mouse_move_threshold_px <= 0.0 or not math.isfinite(mouse_move_threshold_px):
            raise ValueError("mouse_move_threshold_px must be finite positive")
        if isinstance(latch_retries, bool) or not isinstance(latch_retries, int) or latch_retries < 1:
            raise ValueError("latch_retries must be an integer >= 1")
        if isinstance(busy_timeout_ms, bool) or not isinstance(busy_timeout_ms, int) or busy_timeout_ms < 1:
            raise ValueError("busy_timeout_ms must be an integer >= 1")
        self.membrane = membrane
        self.approvals = approvals
        self.on_stop = on_stop
        self.double_esc_window_s = float(double_esc_window_s)
        self.mouse_move_threshold_px = float(mouse_move_threshold_px)
        self.latch_retries = latch_retries
        self.latch_retry_delay_s = max(0.0, float(latch_retry_delay_s))
        self.busy_timeout_ms = busy_timeout_ms
        self.clock = clock
        self._isolated_accepts_timeout = False
        iso_fn = getattr(self.membrane, "latch_stop_isolated", None)
        if callable(iso_fn):
            try:
                sig = inspect.signature(iso_fn)
                self._isolated_accepts_timeout = "busy_timeout_ms" in sig.parameters
            except (TypeError, ValueError):
                self._isolated_accepts_timeout = False

        self._lock = threading.Lock()
        self._queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._stop_thread = threading.Event()
        self._ready = threading.Event()
        self._aborted = threading.Event()
        self._thread: threading.Thread | None = None

        self._armed = False
        self._mouse_origin: tuple[float, float] | None = None
        self._last_esc_ts: float | None = None
        self.abort_reason: str | None = None
        self.abort_latency_ms: float | None = None
        self.last_error: str | None = None

    def arm(self, *, mouse_origin: tuple[float, float] | None = None) -> None:
        with self._lock:
            self._armed = True
            self._mouse_origin = mouse_origin
            self._last_esc_ts = None
            self.abort_reason = None
            self.abort_latency_ms = None
            self.last_error = None
            self._aborted.clear()

    def disarm(self) -> None:
        with self._lock:
            self._armed = False
            self._mouse_origin = None
            self._last_esc_ts = None

    def start(self) -> None:
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                if self._stop_thread.is_set():
                    self._queue = queue.Queue()  # discard the old session's shutdown and inputs
                self._ready = threading.Event()
                self._stop_thread.clear()
                self._thread = threading.Thread(target=self._run_loop, name="pilot-abort-watcher", daemon=True)
                self._thread.start()
            ready = self._ready
        # Do not start an actuator behind a watcher still blocked opening its vault.
        started = ready.wait(timeout=1.0)
        with self._lock:
            if ready is not self._ready or self._stop_thread.is_set():
                raise RuntimeError("Pilot abort watcher is stopping")
            if not started:
                self._stop_thread.set()
                self._queue.put(("__shutdown__", None))
                raise TimeoutError("Pilot abort watcher is not ready")

    def stop(self, timeout_s: float = 1.0) -> None:
        with self._lock:
            self._stop_thread.set()
            self._queue.put(("__shutdown__", None))
            th = self._thread
        if th is not None and th is not threading.current_thread() and th.is_alive():
            th.join(timeout=timeout_s)

    @property
    def is_alive(self) -> bool:
        th = self._thread
        return th is not None and th.is_alive()

    @property
    def aborted(self) -> bool:
        return self._aborted.is_set()

    def wait_aborted(self, timeout_s: float = 0.5) -> bool:
        return self._aborted.wait(timeout=timeout_s)

    def enqueue_key(self, key: str, *, ts: float | None = None) -> None:
        wall_t0 = time.perf_counter()
        self._queue.put(("key", (key, self.clock() if ts is None else float(ts), wall_t0)))

    def enqueue_mouse(self, x: float, y: float, *, ts: float | None = None) -> None:
        wall_t0 = time.perf_counter()
        self._queue.put(("mouse", (float(x), float(y), self.clock() if ts is None else float(ts), wall_t0)))

    def feed_key(self, key: str, *, ts: float | None = None) -> bool:
        wall_t0 = time.perf_counter()
        return self._handle_key(key, self.clock() if ts is None else float(ts), wall_t0)

    def feed_mouse(self, x: float, y: float, *, ts: float | None = None) -> bool:
        wall_t0 = time.perf_counter()
        return self._handle_mouse(float(x), float(y), self.clock() if ts is None else float(ts), wall_t0)

    def _run_loop(self) -> None:
        with ExitStack() as stack:
            prepare = getattr(self.membrane, "prepare_isolated_stop", None)
            if callable(prepare):
                try:
                    stack.enter_context(prepare(busy_timeout_ms=self.busy_timeout_ms))
                except Exception:  # Startup is opportunistic. The latch still opens and verifies its own WAL.
                    pass
            self._ready.set()
            self._consume_inputs()

    def _consume_inputs(self) -> None:
        while not self._stop_thread.is_set():
            try:
                kind, data = self._queue.get(timeout=0.05)
            except queue.Empty:
                continue
            if kind == "__shutdown__":
                break
            try:
                if kind == "key":
                    key, ts, wall_t0 = data
                    self._handle_key(key, ts, wall_t0)
                elif kind == "mouse":
                    x, y, ts, wall_t0 = data
                    self._handle_mouse(x, y, ts, wall_t0)
            except Exception as exc:  # noqa: BLE001 - keep watcher thread alive so subsequent aborts still run
                with self._lock:
                    self.last_error = f"{type(exc).__name__}: {exc}"

    def _notify_on_stop(self, reason: str) -> None:
        if self.on_stop is None:
            return
        try:
            self.on_stop(reason)
        except Exception as exc:  # noqa: BLE001 - observer failure must never un-latch global STOP
            with self._lock:
                self.last_error = f"on_stop:{type(exc).__name__}: {exc}"

    def _latch_membrane_stop(self, reason: str) -> None:
        """Latch global Membrane STOP on an isolated connection with retries, then notify ``on_stop``."""
        if self.approvals is not None:
            epoch, _ = self.approvals._request_stop()
        last_exc: Exception | None = None
        for attempt in range(self.latch_retries):
            try:
                if hasattr(self.membrane, "latch_stop_isolated"):
                    if self._isolated_accepts_timeout:
                        res = self.membrane.latch_stop_isolated(
                            actor="user", busy_timeout_ms=self.busy_timeout_ms
                        )
                    else:
                        res = self.membrane.latch_stop_isolated(actor="user")
                    if not isinstance(res, dict) or not res.get("stop_latched"):
                        raise RuntimeError("isolated STOP latch returned stop_latched=False")
                else:
                    # Fallback for mock membranes without an isolated DB connection helper.
                    prev_gen = (
                        int(self.membrane.control_state().get("generation", 0))
                        if hasattr(self.membrane, "control_state")
                        else None
                    )
                    self.membrane.override("stop", actor="user")
                    if hasattr(self.membrane, "control_state"):
                        cs = self.membrane.control_state()
                        if not cs.get("stop_latched") or (
                            prev_gen is not None and int(cs.get("generation", 0)) <= prev_gen
                        ):
                            raise RuntimeError("STOP latch verification failed on membrane.control_state()")
                if self.approvals is not None:
                    self.approvals._saved_stop(epoch)
                self._notify_on_stop(reason)
                return
            except Exception as exc:  # noqa: BLE001 - retry transient DB locks
                last_exc = exc
                if attempt + 1 < self.latch_retries and self.latch_retry_delay_s > 0.0:
                    time.sleep(self.latch_retry_delay_s)

        # IR2-1: A failed write keeps approvals closed locally and the watcher armed for retry.
        self._notify_on_stop(reason)
        assert last_exc is not None
        raise last_exc

    def _trigger_abort(self, reason: str, wall_t0: float) -> bool:
        with self._lock:
            if not self._armed or self._aborted.is_set():
                return False
        # BR2-1 & B2: Latch and verify global Membrane STOP BEFORE clearing _armed or setting _aborted.
        self._latch_membrane_stop(reason)
        with self._lock:
            self._armed = False
            self.abort_reason = reason
            self.abort_latency_ms = round(max(0.0, (time.perf_counter() - wall_t0) * 1000.0), 4)
            self._aborted.set()
        return True

    def _handle_key(self, key: str, ts: float, wall_t0: float) -> bool:
        norm_key = (key or "").strip().lower()
        if norm_key not in ("escape", "esc"):
            return False
        trigger = False
        with self._lock:
            if not self._armed or self._aborted.is_set():
                return False
            if self._last_esc_ts is not None and 0.0 <= (ts - self._last_esc_ts) <= self.double_esc_window_s:
                trigger = True
            else:
                self._last_esc_ts = ts
        if trigger:
            return self._trigger_abort("double_esc", wall_t0)
        return False

    def _handle_mouse(self, x: float, y: float, ts: float, wall_t0: float) -> bool:
        if not (math.isfinite(x) and math.isfinite(y)):
            return False
        trigger = False
        with self._lock:
            if not self._armed or self._aborted.is_set():
                return False
            if self._mouse_origin is None:
                self._mouse_origin = (x, y)
                return False
            ox, oy = self._mouse_origin
            if math.hypot(x - ox, y - oy) >= self.mouse_move_threshold_px:
                trigger = True
        if trigger:
            return self._trigger_abort("mouse_move", wall_t0)
        return False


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
