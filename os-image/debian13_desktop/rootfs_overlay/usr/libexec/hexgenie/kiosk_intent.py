"""Native-only Genie actions. The WebKit and proof dispatchers cannot call this transport.

There is no caller-selected route, method, actor, profile, modality or approval in the
renderer message. Its only input is an editable draft. The native controls own the two
round trips and display the authenticated Coordinator's plan and result.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
import hashlib
import http.client
import json
import os
import re
import socket
import threading
import time

from kiosk_contract import COORD_SOCK, HARDWARE_STOP, READY_FILE, stop_marked
from kiosk_host import UnixHTTPConnection
from kiosk_microphone import MAX_BYTES, CaptureError, record
from kiosk_protocol import ProtocolError, TokenStore, parse_message
from kiosk_shortcuts import SECONDS as SHORTCUT_SECONDS, Shortcuts

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
_LIMIT = 1 << 20
_SPEECH = "/api/voice/utterance"
# The native client runs without the core package. Test this wire name against the worker.
_PRIVATE_ENGINE = "whisper-small.en-cpu"
_COMPOSE = "/api/comp/intent/compose"
_RELEASE = "/api/system/clear-stop"
_HIVE = "/api/self-tune/hive"
_HIVE_REDUCE = (_HIVE + "/disable", _HIVE + "/clear")
_CHANGED = "The active profile or session changed. Reopen Trollie."
_INVALID = "Trollie could not verify the local plan. No action was approved."


class IntentError(Exception):
    """Only fixed user-facing explanations may go here. Never include the token or response body."""


class SessionChanged(IntentError):
    """Clear both the native surface and the old renderer before another profile uses them."""


class ChangeDeclined(IntentError):
    """The owner can edit their change and request a new plan."""


def draft(text: str) -> str:
    # Refuse embedded controls and bidi formatting overrides in a read-back.
    if (not isinstance(text, str) or len(text) > 4096 or
            re.search(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]", text)):
        raise IntentError("Use plain text up to 4,096 characters.")
    return text


def listener(result, size):
    """Which listener wrote this draft, and anything that went wrong while it did."""
    note = result.get("listener_note")
    words = draft(note) + " " if note else ""
    words += {"whisper-base.en": "Whisper heard this. ",
              "debian-pocketsphinx-en-us": "The older listener, PocketSphinx, heard this. "}.get(result.get("engine"), "")
    if size >= MAX_BYTES * .98:
        words += "I stopped listening after 15 seconds, so the end may be missing. "
    return words


def parse_prefill(raw, session, uri: str) -> str:
    """Called by the isolated top-frame handler only, never by the gate socket."""
    msg = parse_message(raw)
    if set(msg) != {"v", "cap", "text"} or type(msg["v"]) is not int or msg["v"] != 1:
        raise ProtocolError("malformed")
    session.check(msg["cap"], uri=uri, top_frame=True)
    return draft(msg["text"])


@dataclass(frozen=True)
class Review:
    proposal_id: str
    digest: str
    steps: tuple[str, ...]
    version: object | None = field(default=None, repr=False)


@dataclass(frozen=True)
class StopReview:
    profile_generation: int
    stop_generation: int
    control_generation: int
    hardware_stamp: str | None


@dataclass(frozen=True)
class Outcome:
    message: str
    review: Review | StopReview | None = None
    task_id: str | None = None
    state: str | None = None
    clarification: dict | None = None
    desktop_picker_query: str | None = None

    @property
    def pending_id(self):
        return self.task_id if self.state in ("queued", "running") else None


def _safe_clarification(raw) -> dict | None:
    """Strictly validate bounded plain-text clarification data; never coerce or truncate malformed input."""
    if not isinstance(raw, dict):
        return None
    if not set(raw).issubset({"draft_id", "round", "candidates", "question", "missing_fields", "can_answer_by_voice", "destructive_warning"}):
        return None
    draft_id = raw.get("draft_id")
    cands = raw.get("candidates")
    if (not isinstance(draft_id, str) or not re.fullmatch(r"[a-f0-9]{16,32}", draft_id)
            or not isinstance(cands, list) or not 1 <= len(cands) <= 6):
        return None
    allowed_cand = {"index", "id", "label", "category", "summary", "canonical_prompt"}
    cleaned = []
    for idx, entry in enumerate(cands, start=1):
        if not isinstance(entry, dict) or not set(entry).issubset(allowed_cand):
            return None
        entry_idx = entry.get("index")
        if type(entry_idx) is not int or entry_idx != idx:
            return None
        raw_id = entry.get("id")
        raw_label = entry.get("label")
        raw_cat = entry.get("category", "general")
        raw_summary = entry.get("summary", "")
        raw_canon = entry.get("canonical_prompt")
        if (not isinstance(raw_id, str) or not isinstance(raw_label, str)
                or not isinstance(raw_cat, str) or not isinstance(raw_summary, str)
                or not isinstance(raw_canon, str)):
            return None
        if (len(raw_id) > 64 or len(raw_label) > 120 or len(raw_cat) > 40
                or len(raw_summary) > 240 or len(raw_canon) > 512):
            return None
        try:
            cid = draft(raw_id).strip()
            label = draft(raw_label).strip()
            cat = draft(raw_cat).strip()
            summary = draft(raw_summary).strip()
            canon = draft(raw_canon).strip()
        except IntentError:
            return None
        if not cid or not label or not canon or not cat:
            return None
        cleaned.append({"index": idx, "id": cid, "label": label,
                        "category": cat, "summary": summary,
                        "canonical_prompt": canon})
    rnd = raw.get("round", 1)
    if type(rnd) is not int or not 1 <= rnd <= 5:
        return None
    if "question" in raw:
        q = raw["question"]
        if not isinstance(q, str) or len(q) > 360:
            return None
        try:
            if not draft(q).strip():
                return None
        except IntentError:
            return None
    if "missing_fields" in raw:
        mf = raw["missing_fields"]
        if not isinstance(mf, list) or len(mf) > 8:
            return None
        for item in mf:
            if not isinstance(item, str) or len(item) > 40:
                return None
            try:
                if not draft(item).strip():
                    return None
            except IntentError:
                return None
    for flag in ("can_answer_by_voice", "destructive_warning"):
        if flag in raw and type(raw[flag]) is not bool:
            return None
    return {"draft_id": draft_id, "round": rnd, "candidates": cleaned}


def _plan_result(row: dict, profile: str) -> Outcome:
    if row.get("status") in ("declined", "needs_input") or row.get("requires_approval") is False:
        why = row.get("why_line")
        clar = _safe_clarification(row.get("clarification")) if row.get("status") == "needs_input" else None
        dpq = row.get("desktop_picker_query") if row.get("status") == "needs_input" else None
        if isinstance(dpq, str):
            try:
                dpq = draft(dpq).strip()
            except IntentError:
                dpq = None
            if dpq is not None and len(dpq) > 120:
                dpq = None
        else:
            dpq = None
        return Outcome(
            why if isinstance(why, str) and why else "There is no action to approve.",
            clarification=clar,
            desktop_picker_query=dpq,
        )
    t2 = row.get("t2_proposal")
    graph = row.get("graph")
    if (row.get("status") != "planned" or row.get("requires_approval") is not True or
            row.get("data_class") != "P0" or not isinstance(t2, dict) or not isinstance(graph, dict)):
        raise IntentError(_INVALID)
    if t2.get("decision") != "awaiting_confirm":
        return Outcome("This plan is on hold. Review your current focus and approval settings.")
    prop = t2.get("proposal")
    payload = prop.get("payload") if isinstance(prop, dict) else None
    pid = t2.get("id")
    digest = hashlib.sha256(json.dumps(graph, sort_keys=True, ensure_ascii=False,
                                      separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
    if (not isinstance(pid, str) or not _ID.fullmatch(pid) or not isinstance(payload, dict) or
            prop.get("id") != pid or prop.get("source") != "tool:comp_intent" or
            prop.get("risk_tier") != 2 or prop.get("data_class") != "P0" or
            payload.get("profile_id") != profile or payload.get("approval_channel") != "keyboard_or_pointer" or
            payload.get("plan_sha256") != digest or row.get("plan_sha256") != digest or
            not graph.get("graph_id") or payload.get("graph_id") != graph["graph_id"]):
        raise IntentError(_INVALID)
    nodes = graph.get("nodes")
    if not isinstance(nodes, list) or not nodes or not all(isinstance(n, dict) for n in nodes):
        raise IntentError(_INVALID)
    steps = [n.get("layer1_plain_english") or n.get("node_id") for n in nodes]
    if (steps != row.get("steps") or steps != payload.get("steps") or
            not all(isinstance(s, str) and draft(s).strip() for s in steps)):
        raise IntentError(_INVALID)
    return Outcome("\n".join(f"{i}. {s}".replace(" Details: ", "\nDetails: ") for i, s in enumerate(steps, 1)), Review(pid, digest, tuple(steps)))


def _job_result(row: dict, profile: str, digest: str, expected: str | None = None, *, version=None) -> Outcome:
    task = row.get("task")
    if not isinstance(task, dict):
        raise IntentError("No creation task was returned. Check your tasks before retrying.")
    tid = task.get("id")
    if (not isinstance(tid, str) or not _ID.fullmatch(tid) or tid != row.get("task_id") or
            task.get("profile_id") != profile or task.get("plan_sha256") != digest or
            (expected is not None and tid != expected)):
        raise IntentError("Trollie could not verify the task. Check your tasks before retrying.")
    state = task.get("state")
    run = task.get("run")
    if (state not in ("done", "failed", "cancelled", "queued", "running") or
            not isinstance(run, dict) or run.get("state") != state or
            row.get("ok") is not (state not in ("failed", "cancelled"))):
        raise IntentError("The task is in an unknown state. Check your tasks before retrying.")
    lines = [f"Task {tid} · {state}"]
    if version is not None:
        parent = version.result.task
        if (tid == parent or task.get("parent_task_id") != parent or task.get("kind") != "intent"
                or "circle_use_id" in task or not re.fullmatch(r"genie-[0-9a-f]{32}", tid)):
            raise IntentError("The new task did not match the selected original. Check Results before retrying.")
        lines.append(f"New version of {version.result.name} · {parent[-8:]}. The original stays in Results.")
    message = row.get("message")
    if isinstance(message, str) and message:
        lines.append(message)
    if state == "failed" and isinstance(run.get("error"), str) and run["error"] != message:
        lines.append(run["error"])
    if state == "done":
        for output in task.get("outputs") or ():
            if isinstance(output, dict) and isinstance(output.get("name"), str):
                lines.append(output["name"])
    return Outcome("\n".join(lines), task_id=tid, state=state)


class NativeIntent:
    """One dialog, one profile and one Coordinator token. No write retries after restart."""

    def __init__(self):
        self.closed = threading.Event()
        self._speech_lock = threading.Lock()
        self._speech_socket = None
        self.shortcuts = Shortcuts()
        self._store = TokenStore(READY_FILE)
        self._token = None
        self._profile = None
        self.profile_kind = None
        self.speech_output = {}
        self._generation = None
        self._opening_epoch = None
        self._review = None
        self._pending = None

    def close(self):
        self.closed.set()
        with self._speech_lock:
            if self._speech_socket is not None:
                try:
                    self._speech_socket.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
        self.shortcuts.clear()
        self._review = None
        self._pending = None

    @staticmethod
    def hardware_stop_pending():
        """Local revocation only. Absence of a marker never authorizes an action."""
        try:
            os.lstat(HARDWARE_STOP)
        except FileNotFoundError:
            return False
        except OSError:
            return True
        return True

    def dismiss_review(self):
        self._review = None

    def _exchange(self, path, body=None, *, stop_status=False, hive_stop=None):
        if self.closed.is_set() or not self._token:
            raise SessionChanged(_CHANGED)
        data = None
        headers = {"X-HG-Token": self._token, "Accept": "application/json"}
        if stop_status and path == "/api/health" and body is None:
            headers["X-HG-Stop-Status"] = "epoch" if stop_status == "epoch" else "1"
        if body is not None:
            recovery = path == "/api/profiles/switch" and set(body) == {"profile_id", "native_recovery"}
            # These two owner actions can only turn off reviews or discard records. Never release STOP here.
            reduce_hive = (path in _HIVE_REDUCE and isinstance(hive_stop, StopReview)
                           and self.profile_kind == "adult" and hive_stop.profile_generation == self._generation
                           and body == {"profile_generation": self._generation, "stop_generation": hive_stop.stop_generation})
            if path != _RELEASE and not recovery and not reduce_hive and stop_marked(HARDWARE_STOP):
                raise IntentError("Hardware STOP is active. No request was sent.")
            data = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            if len(data) > {_SPEECH: 700000, _COMPOSE: 44 << 20, "/api/comp/intent/plan": 16384}.get(path, 8192):
                raise IntentError("Shorten the request to fit the local planner.")
            headers["Content-Type"] = "application/json"
        conn = UnixHTTPConnection(COORD_SOCK, timeout=210 if path == _SPEECH else 600 if path == "/api/comp/intent/plan" else 170 if path == _RELEASE else 30 if body else 5)
        # A big local model first has to load. A slow drive can hold up the end of STOP, and a clear that is given up halfway puts STOP back.
        speech_socket = None
        try:
            if path == _SPEECH:
                # Connect before registering so a concurrent close never misses a live socket.
                conn.connect()
                with self._speech_lock:
                    if self.closed.is_set():
                        raise SessionChanged(_CHANGED)
                    if self._speech_socket is not None:
                        raise CaptureError("Dictation is busy. Wait for the current draft or close it.")
                    self._speech_socket = speech_socket = conn.sock
            conn.request("POST" if body is not None else "GET", path, body=data, headers=headers)
            resp = conn.getresponse()
            if resp.status in (401, 403, 409):
                raise SessionChanged(_CHANGED)
            if resp.status == 423:
                raise IntentError("STOP is active. Trollie cannot start a job.")
            if path == _RELEASE and resp.status != 200:
                raise IntentError("I couldn't verify that STOP was cleared. Reopen Trollie to check.")
            if path == "/api/circles" and resp.status == 400:
                raise IntentError("The request was refused. Check your invite code, access and tool version.")
            if path == _COMPOSE and resp.status in (400, 413):
                raise IntentError("The request does not fit these inputs. Check the files and the requested action.")
            if path == "/api/comp/intent/plan" and resp.status == 400 and body and "parent_task_id" in body:
                raise ChangeDeclined("Describe one change, or choose Start fresh for a new request.")
            if path == _SPEECH and resp.status in (400, 503):
                raw = resp.read(4096)
                if resp.status == 503 and b"recognizer is busy" in raw:
                    raise CaptureError("Dictation is busy. Wait for the current draft or close it.")
                try:  # the core's own fixed words, such as "I didn't hear any words."
                    why = draft(json.loads(raw)["detail"])
                except (ValueError, KeyError, TypeError, IntentError):
                    why = None
                raise CaptureError(why or ("Offline dictation is unavailable. Check the voice pack or type your request."
                                           if resp.status == 503 else "I couldn't get a clear transcript. Try again or type your request."))
            if resp.status != 200:
                raise IntentError(f"Trollie could not complete the request (HTTP {resp.status}). Check your tasks.")
            # The signed-in task index can contain hundreds of private, metadata-only rows.
            limit = 8 << 20 if path == "/api/tasks" and body is None else 2 << 20 if path == "/api/voice/speak" else _LIMIT
            raw = resp.read(limit + 1)
            if len(raw) > limit:
                raise IntentError("The local reply is too large. Check your tasks.")
            row = json.loads(raw)
            if not isinstance(row, dict):
                raise IntentError("The local reply is incomplete. Check your tasks.")
            return row
        finally:
            if path == _SPEECH:
                with self._speech_lock:
                    if self._speech_socket is speech_socket:
                        self._speech_socket = None
            conn.close()

    def check(self):
        token = self._store.refresh()
        if self._store.uds != COORD_SOCK or self._token not in (None, token):
            raise SessionChanged(_CHANGED)
        self._token = token
        row = self._exchange("/api/profiles")
        active = row.get("active_profile")
        generation = row.get("profile_generation")
        pid = active.get("id") if isinstance(active, dict) else None
        if (row.get("ok") is not True or row.get("guest_active") is not False or not isinstance(pid, str)
                or type(generation) is not int or generation < 0 or self._generation not in (None, generation)
                or not pid or pid == "__guest__" or self._profile not in (None, pid) or self.closed.is_set()):
            raise SessionChanged(_CHANGED)
        self._profile, self._generation = pid, generation
        self.profile_kind = active.get("kind")
        return row

    def status(self, *, live_epoch=False):
        profile = self.check()["active_profile"]
        row = self._exchange("/api/health", stop_status="epoch" if live_epoch else True)
        self.check()
        stop = row.get("native_stop")
        if not live_epoch:
            self.speech_output = row.get("speech_output") or {}
        if (not isinstance(stop, dict) or type(stop.get("hardware")) is not bool or type(stop.get("latched")) is not bool
                or any(type(stop.get(k)) is not int or stop[k] < 0
                       for k in ("profile_generation", "stop_generation", "control_generation"))
                or stop["profile_generation"] != self._generation):
            raise IntentError("Trollie could not verify the current STOP state.")
        try:
            st = os.lstat(HARDWARE_STOP)
        except FileNotFoundError:
            marker = None
        else:
            marker = f"{st.st_dev}:{st.st_ino}:{st.st_mtime_ns}:{st.st_size}"
        if (marker is not None) != stop["hardware"]:
            raise IntentError("STOP changed. Reopen Trollie to review it.")
        if marker is not None or stop["latched"]:
            if live_epoch:
                raise SessionChanged(_CHANGED)
            if profile.get("kind") not in ("adult", "child"):
                raise IntentError("STOP is active. Use a household profile.")
            return {}, StopReview(self._generation, stop["stop_generation"], stop["control_generation"], marker)
        epoch = stop["stop_generation"]
        if live_epoch:
            if self._opening_epoch is not None and self._opening_epoch != epoch:
                raise SessionChanged(_CHANGED)
            return epoch
        if self._opening_epoch is None:
            self._opening_epoch = epoch
        return row.get("speech_input") or {}, None

    def hive(self, action, stopped):
        """A newly opened STOP dialog may read, turn off and forget. An older open dialog stays revoked."""
        if action not in ("", "enable", "run", "disable", "clear"):
            raise IntentError("Unknown HIVE control.")
        path = _HIVE + "/" + action if action else _HIVE
        if stopped and action and path not in _HIVE_REDUCE:
            raise IntentError("STOP is on. HIVE cannot start.")

        def check():
            if stopped:
                _, stop = self.status()
                if stop is None:
                    raise SessionChanged(_CHANGED)
                return stop.stop_generation, stop
            return self.status(live_epoch=True), None

        epoch, stop = check()
        if self.profile_kind != "adult":
            raise IntentError("Switch to an adult profile to review HIVE.")
        ticket = {"profile_generation": self._generation, "stop_generation": epoch}
        reply = self._exchange(path, ticket, hive_stop=stop) if action else self._exchange(path)
        if check() != (epoch, stop):
            raise SessionChanged(_CHANGED)
        return reply

    def review_stop(self):
        self._review = None
        _, stop = self.status()
        if self.profile_kind != "adult":
            raise IntentError("An adult must review STOP.")
        if stop is None:
            raise IntentError("STOP has already changed. Reopen Trollie.")
        self._review = stop
        source = "Hardware STOP" if stop.hardware_stamp else "STOP"
        return Outcome(f"Clear {source} for this device? New work will be allowed. "
                       f"Stopped jobs will not restart.\nReview {stop.stop_generation} · {stop.control_generation}", stop)

    @staticmethod
    @contextmanager
    def _owners_yes(review="", service="/run/troll-stop/sock", door="/run/troll-safety/sock"):
        """On Troll OS a separate service keeps STOP on until the owner typed their password in the system's own window
        (troll-safety.py). The yes lasts while this line is open, and the core asks for it: it is for this review only. Without that service (the sealed image) nothing changes."""
        if not os.path.exists(service):
            yield
            return
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as line:
            try:
                line.settimeout(190)  # as long as somebody may take to type
                line.connect(door)
                line.sendall(json.dumps({"do": "clear-stop", "review": review}).encode() + b"\n")
                with line.makefile("rb") as reply:
                    row = json.loads(reply.readline(4096))
            except (OSError, ValueError):
                raise IntentError("STOP was not cleared. Only the owner can clear it, in Trollie on the normal desktop. "
                                  "Restart the PC and log in as usual: STOP never keeps you from that. "
                                  "Then look at Safety in Trollie before you start any work. If STOP is off, press it again.") from None
            if row.get("ok") is not True:
                raise IntentError(str(row.get("why") or "STOP was not cleared."))
            try:
                yield
            except OSError:
                raise IntentError("The AI did not answer, so I couldn't verify that STOP was cleared. Close this window, wait a minute and open Trollie again. "
                                  "If STOP is still on, clear it again. If that fails too, Safety in Trollie can clear STOP without the AI.") from None
            if row.get("off") is True:       # only the core was still stopped
                return
            try:
                line.settimeout(30)
                done = line.recv(16) == b"cleared\n"
            except OSError:
                done = False
            if not done:
                raise IntentError("STOP is still on for downloads, models and backups. Review it again.")

    def _stop_now(self, seconds=60):
        """After a clear: was it pressed again? The core's next answers can take long on a busy drive. Asking again changes nothing."""
        end = time.monotonic() + seconds
        while True:
            try:
                return self.status()[1]      # and it checks the profile
            except (OSError, http.client.HTTPException, ValueError):      # too late, or cut off in the middle
                if stop_marked(HARDWARE_STOP):
                    raise IntentError("STOP was pressed again and is on. Close this window and open Trollie again to review it.") from None
                if time.monotonic() > end:
                    raise IntentError("STOP was cleared, but the PC is too busy to check that it is still off. "
                                      "Close this window and open Trollie again in a minute.") from None
                time.sleep(1)

    def _release(self, review: StopReview, modality: str):
        if self.status()[1] != review or self.profile_kind != "adult":
            raise IntentError("STOP changed. Review it again before clearing.")
        asked = {**vars(review), "input_modality": modality}
        with self._owners_yes(hashlib.sha256(json.dumps(asked, sort_keys=True).encode()).hexdigest()[:32]):     # native_stop.has_yes()
            row = self._exchange(_RELEASE, {"native_review": asked})
        if (row.get("ok") is not True or row.get("stop_latched") is not False or
                (row.get("control_state") or {}).get("generation") != review.control_generation or
                (row.get("safe_mode") or {}).get("active") is not False or self._stop_now() is not None):
            raise IntentError("I couldn't verify that STOP was cleared. Reopen Trollie to check.")
        return Outcome("STOP cleared. No job was restarted.")

    def switch_for_recovery(self, review, profile, modality):
        if (not isinstance(review, StopReview) or modality not in ("keyboard", "pointer")
                or self.status()[1] != review or self.profile_kind != "child"):
            raise IntentError("This recovery review is no longer valid.")
        return self._exchange("/api/profiles/switch", {
            "profile_id": profile, "native_recovery": {**vars(review), "input_modality": modality},
        })

    def speech_status(self):
        self.check()
        if stop_marked(HARDWARE_STOP):
            return {"ready": False, "reason": "Hardware STOP is active."}
        return self._exchange("/api/health").get("speech_input") or {}

    def check_shortcuts(self, expected=None):
        """Revalidate after every press and while retained features are in memory."""
        try:
            key = self.speech_status().get("shortcut_generation")
            self.check()
            if (not isinstance(key, str) or not re.fullmatch(rf"{self._generation}\.[0-9]+\.[0-9]+", key)
                    or self.shortcuts.generation not in (None, key) or expected not in (None, key)
                    or self.closed.is_set() or stop_marked(HARDWARE_STOP)):
                raise SessionChanged(_CHANGED)
            return key
        except Exception:
            self.shortcuts.clear()
            raise

    def shortcut(self, finished, request=None):
        """A native push, never a plan, an approval, a file selection or an HTTP audio submission."""
        self.dismiss_review()
        if request is not None:
            request = draft(request).strip()
            if not request:
                return None, "Type a request before teaching a shortcut."
        elif not self.shortcuts.state()[0]:
            return None, "Teach a shortcut before trying to recall one."
        serial = self.shortcuts.serial
        key = self.check_shortcuts()

        def allowed():
            return self.check_shortcuts(key) == key and self.shortcuts.serial == serial

        try:
            pcm = record(finished, self.closed, allowed, seconds=SHORTCUT_SECONDS)
            if not allowed():
                raise CaptureError("Recording discarded.")
            result = self.shortcuts.accept(pcm, request, key, serial)
            self.check_shortcuts(key)
            return result
        except CaptureError as exc:
            self.shortcuts.discard_pending()
            self.check_shortcuts(key)
            return None, str(exc)
        except Exception:
            self.shortcuts.clear()
            raise

    def dictate(self, finished, *, guided=False) -> tuple[str | None, str] | tuple[str, str, str]:
        """Only a native button starts capture. Even a successful transcript is an editable draft."""
        self._review = None
        status = self.speech_status()
        generation = status.get("generation")
        if status.get("ready") is not True or not isinstance(generation, str):
            return None, "Speech input is disabled. Type your request instead."
        if guided and status.get("creator_guide") is not True:
            return None, "Guided speech is unavailable. Try Dictate instead."

        def allowed():
            current = self.speech_status()
            return (current.get("ready") is True and current.get("generation") == generation
                    and (not guided or current.get("creator_guide") is True))

        try:
            pcm = record(finished, self.closed, allowed)
            result = self._exchange(_SPEECH, {"mode": "draft", "generation": generation,
                                             **({"guide": "creator"} if guided else {}),
                                             "sample_rate": 16000, "audio_b64": base64.b64encode(pcm).decode("ascii")})
            if not allowed():
                raise SessionChanged(_CHANGED)
            if (result.get("ok") is not True or result.get("persisted_audio") is not False
                    or result.get("offline") is not True):
                raise CaptureError("The speech result could not be verified. Try typing your request.")
            if guided:
                if result.get("guide") != "creator" or result.get("engine") != "debian-pocketsphinx-en-us":
                    raise CaptureError("The guided result could not be verified.")
                label = "Stock voice test." if result.get("stock_loopback") is True else "Guided guess."
                return draft(result.get("text")), label + " Check the words and numbers before choosing Review plan."
            who = listener(result, len(pcm))
            if _PRIVATE_ENGINE in (status.get("engine"), result.get("engine")):
                # It also steps in when the first listener fails, and then the status still names that one.
                if (result.get("engine") != _PRIVATE_ENGINE or status.get("engine") not in (_PRIVATE_ENGINE, "whisper-base.en")
                        or result.get("review_before_plan") is not True):
                    raise CaptureError("The offline English draft could not be verified.")
                return draft(result.get("text")), who + "Offline English draft. Check names and numbers, then choose Review plan."
            if (status.get("creator_guide") is True and result.get("review_before_plan") is True
                    and result.get("engine") == "debian-pocketsphinx-en-us" and result.get("suggested_text")):
                heard = draft(result.get("text"))
                alternative = draft(result["suggested_text"])
                return heard, who + f'Guided alternative: “{alternative}”\nYour original words are still in the field.', alternative
            return draft(result.get("text")), who + ("Check the words, numbers and colors before choosing Review plan. "
                                               "If they look wrong, edit the draft or try Guided." if status.get("creator_guide")
                                               else "Check what I heard, then choose Review plan.")
        except CaptureError as exc:
            return None, str(exc)

    def plan(self, text: str, selection=None, *, version=None, clarification_context=None) -> Outcome:
        self._review = None
        self._pending = None
        text = draft(text).strip()
        if not text:
            return Outcome("Enter a request first.")
        if version is not None:
            if selection is not None:
                raise IntentError("Start a fresh request to use other files.")
            version.check(self, refresh=True)
            try:
                try:
                    result = self._proposal({"text": text, "parent_task_id": version.result.task})
                except ChangeDeclined as exc:
                    result = Outcome("Based on " + version.summary + "\n" + str(exc) + "\n" + version.hint)
                version.check(self)
                if result.review is not None:
                    if result.review.digest == version.result.plan:
                        raise IntentError(_INVALID)
                    self._review = replace(result.review, version=version)
                    return Outcome(result.message + "\n" + version.retained(result.review.steps), self._review)
                return result
            except BaseException:
                self._review = None
                raise
        if selection is not None:
            files = selection.contents(self)
            try:
                result = self._proposal({"text": text, "input_files": files})
                selection.check(self)
            except BaseException:
                self._review = None
                raise
            if result.review is not None:
                return Outcome(result.message + "\nSelected on this device · " + selection.summary, result.review)
            return result
        payload = {"text": text}
        if clarification_context is not None:
            safe_ctx = _safe_clarification(clarification_context)
            if safe_ctx is None:
                raise IntentError("The clarification choices could not be verified. Start a new request.")
            payload["clarification_context"] = safe_ctx
        return self._proposal(payload)

    def plan_slot(self, recipe, use_id, selection) -> Outcome:
        """Rebind a shared tool to files explicitly chosen in this native session."""
        self._review = self._pending = None
        if selection is None or not isinstance(recipe, dict) or recipe.get("action") != "circle_slot":
            raise IntentError("Choose your own files for the shared tool.")
        files = selection.contents(self)
        try:
            result = self._proposal({"recipe": recipe, "circle_use_id": use_id, "input_files": files})
            selection.check(self)
        except BaseException:
            self._review = None
            raise
        if result.review is not None:
            return Outcome(result.message + "\nSelected on this device · " + selection.summary, result.review)
        return result

    def read_aloud(self, text):
        """Stage an ordinary, reviewed HIVE-334 request. Never parse the passage as a command."""
        self._review = self._pending = None
        text = draft(text).strip()
        if not text or len(text) > 1200 or any(word in text for word in ("<", ">", "[[", "]]")):
            return Outcome("Use up to 1,200 characters of plain spoken text.")
        if self.speech_output.get("ready") is not True or self.speech_output.get("engine") not in ("espeak-ng", "sapi5"):
            return Outcome("The local speech voice is unavailable. Nothing was submitted.")
        return self._proposal({"text": "HIVE-334", "arguments": {"text": text, "language": "en-us", "wpm": 150}})

    def _proposal(self, request: dict) -> Outcome:
        """The text and saved-tool surfaces share one approval and execution path."""
        self._review = self._pending = None
        self.check()
        path = _COMPOSE if "input_files" in request or "arguments" in request else "/api/comp/intent/plan"
        # Personal versions carry only the change and its selected parent ID.
        # The coordinator resolves the saved settings under the current profile.
        payload = request if set(request) == {"text", "parent_task_id"} else {**request, "data_class": "P0"}
        row = self._exchange(path, payload)
        self.check()
        result = _plan_result(row, self._profile)
        self._review = result.review
        return result

    def confirm(self, review: Review | StopReview, modality: str) -> Outcome:
        # Retire the displayed review before any I/O, including a timeout or ambiguous reply.
        if self._review is None or review is not self._review or modality not in ("keyboard", "pointer"):
            raise IntentError(_INVALID)
        self._review = None
        if isinstance(review, StopReview):
            return self._release(review, modality)
        version = review.version
        if version is not None:
            version.check(self, refresh=True)
        else:
            self.check()
        row = self._exchange("/api/comp/intent/confirm", {
            "proposal_id": review.proposal_id, "plan_sha256": review.digest, "input_modality": modality,
        })
        if version is not None:
            version.check(self)
        else:
            self.check()
        result = _job_result(row, self._profile, review.digest, version=version)
        self._pending = (result.pending_id, review.digest, version) if result.pending_id else None
        return self._code_answer(result, row["task"])

    def _code_answer(self, result, task):
        """Show the first lines of the verified report in the existing plain-text area."""
        summary = task.get("summary")
        if (result.state != "done" or not isinstance(summary, dict)
                or summary.get("engine") != "code_memory"):
            return result
        from kiosk_files import Result, _download
        from http.client import HTTPException
        try:
            report = Result.parse(task, self._profile)
            audit = report.name in ("HIVE_Technology_Audit_501-600.md", "technology-search.md")
            if (not audit and report.name != "code-map.txt") or report.size > 2 << 20:
                return result
            self.check()
            raw = _download(self, report)
            lines = [line for line in raw.decode("utf-8").splitlines() if line.strip()]
        except SessionChanged:
            raise
        except (OSError, HTTPException, IntentError, UnicodeError):
            self.check()
            return result
        self.check()
        if not lines or (not audit and not lines[0].startswith(("Code map   /", "The saved code map was cleared."))):
            return result
        excerpt = "\n".join(lines[:9])
        if len(lines) > 9 or len(excerpt) > 1100:
            excerpt = excerpt[:1100] + "\n… Full report in Results"
        return replace(result, message=excerpt)

    def refresh_job(self) -> Outcome:
        if self._pending is None:
            raise IntentError("No running task to check.")
        pending = self._pending
        tid, digest, version = pending
        path = "/api/comp/intent/jobs/" + tid

        def check():
            if version is not None:
                version.check(self)
            else:
                self.check()

        try:
            check()
            row = self._exchange(path)
            check()
        except TimeoutError:
            # A cold worker may also delay either profile GET. Retry this
            # read sequence once, never an approval or other mutation.
            if version is not None:
                version.check(self)
            else:
                self.status(live_epoch=True)
            if self._pending is not pending:
                raise SessionChanged(_CHANGED)
            row = self._exchange(path)
            check()
        result = _job_result(row, self._profile, digest, tid, version=version)
        if not result.pending_id:
            self._pending = None
        return self._code_answer(result, row["task"])
