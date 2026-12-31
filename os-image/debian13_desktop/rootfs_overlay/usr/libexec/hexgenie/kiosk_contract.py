"""H1a integration contract. Written before dispatch.

Kiosk engine: WebKitGTK 2.52.6 (gir1.2-webkit2-4.1). Chrome-only APIs
(long-animation-frame, scheduler.yield, WebGPU, image/jxl) are gated on a
feature test; they are not assumed present.

StageBeat carrier
-----------------
The event that carries a StageBeat is named ``hg.stagebeat``.

Closed keys on the carrying event:
  type  -- always ``hg.stagebeat``
  seq   -- monotonic integer on THIS event, never on the beat
  beat  -- StageBeat payload (v1 or v2). The beat object MUST NOT contain seq.

A beat that itself has a ``seq`` field is rejected. Sequence lives only on
the carrier so a replayed or reordered beat cannot smuggle its own order.

Resync (two different things)
-----------------------------
Resync is ordered and is not a single snapshot:

  1. ``agui_snapshot`` -- GET /api/agui/snapshot
     ``agui_gateway.AgUiGateway.state_snapshot`` (broker STATE_SNAPSHOT).
     This is orb/outcome/seq catch-up for the AG-UI broker. It does not
     list coordinator tasks.

  2. ``authenticated_task_state`` -- GET /api/snapshot
     Coordinator authorized task state (``open_tasks().list_tasks()`` and
     the rest of ``/api/snapshot``). This is not the AG-UI broker.

A client that applies only (1) can miss a task that existed before a
coordinator restart. A client that applies only (2) can miss broker seq.
Both steps run, in that order, after token refresh.

Trust
-----
Navigation is pinned to the exact committed URI (no prefix, no about:blank).
A per-document capability is minted on each committed load and revoked on
navigation or recovery. The coordinator token stays native: the host reads
the ready file and never injects the token into the page.

Read-only until H4: GET coordinator routes and read-only Sway IPC ops only.
Any effects route is refused. The separate hgIntent handler only offers draft text
to the native dialog. It cannot ask the Coordinator to plan, confirm or run a job.
"""
from __future__ import annotations

import os
import threading

KIOSK_ENGINE = "WebKitGTK"
KIOSK_ENGINE_VERSION = "2.52.6"

STAGEBEAT_EVENT = "hg.stagebeat"
STAGEBEAT_EVENT_KEYS = frozenset({"type", "seq", "beat"})

RESYNC_STEPS = ("agui_snapshot", "authenticated_task_state")
RESYNC_PATHS = {
    "agui_snapshot": "/api/agui/snapshot",
    "authenticated_task_state": "/api/snapshot",
}

# The kiosk page is the 3D Home Room build (HomeRoom.html). The flat desk (HexGenieOS.html) is only served by the
# Coordinator; the navigation policy and the per-document capability bind to this exact URI.
COMMITTED_URI = "file:///usr/lib/hexgenie/interface/genesis/HomeRoom.html"
# Only if the Home Room cannot be shown, the host (never the page) re-pins the kiosk to the flat desk page. Same
# rules: one exact URI at a time, top frame, a capability per committed document, read-only.
FALLBACK_URI = "file:///usr/lib/hexgenie/interface/genesis/HexGenieOS.html"
READY_FILE = "/run/hexgenie/coordinator.json"
COORD_SOCK = "/run/hexgenie/coordinator.sock"
HARDWARE_STOP = "/var/lib/hexgenie/STOP"
# On a real PC STOP has more marks (troll_safe.py): the STOP service's own, a STOP the core has not finished, and two for when
# neither could write to the drive. Each one alone means that STOP is on.
MORE_STOP_MARKS = ("/var/lib/troll-os/STOP", "/var/lib/hexgenie/coordinator/stop_pending.json", "/run/hexgenie/STOP", "/run/troll-stop-keys/STOP")


_looking = None


def there(paths, wait=2):
    """One of them is there, or the drive did not say so in time: what cannot be told counts as STOP. Who asks can never hang here."""
    global _looking
    if _looking and _looking.is_alive():
        _looking.join(wait)
        if _looking.is_alive():
            return True
    said = []
    _looking = threading.Thread(target=lambda: said.append(any(os.path.lexists(p) for p in paths)), daemon=True)
    _looking.start()
    _looking.join(wait)
    return said[0] if said else True


STOP_WORDS = "STOP is on. The AI restarts after STOP and stays stopped. This can take a minute or two."


def stop_marked(hardware=HARDWARE_STOP):
    """The marks in memory first, because the drive may be dead. Fail-closed: timeout counts as STOP."""
    disk, memory = (hardware, *MORE_STOP_MARKS[:2]), MORE_STOP_MARKS[2:]
    return any(os.path.lexists(p) for p in memory) or there(disk)


def _there_verified(paths, wait=0.2):
    """True only when a marker was actually observed before wait expires; timeout returns False."""
    said = []
    t = threading.Thread(target=lambda: said.append(any(os.path.lexists(p) for p in paths)), daemon=True)
    t.start()
    t.join(wait)
    return bool(said[0]) if said else False


def stop_verified(hardware=HARDWARE_STOP, wait=0.2):
    """Verified STOP acknowledgement: returns True ONLY when a STOP marker is visibly present."""
    disk, memory = (hardware, *MORE_STOP_MARKS[:2]), MORE_STOP_MARKS[2:]
    if any(os.path.lexists(p) for p in memory):
        return True
    return _there_verified(disk, wait=wait)


def _probe_path_strict(path):
    """Return True if path exists, False if genuinely absent, or None on I/O or permission error."""
    try:
        os.lstat(path)
        return True
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return None


def _probe_paths_strict(paths):
    """Return (fail_closed, verified): verified is True iff a mark was seen; fail_closed stays True on error."""
    saw_error = False
    for path in paths:
        state = _probe_path_strict(path)
        if state is True:
            return True, True
        if state is None:
            saw_error = True
    if saw_error:
        return True, False
    return False, False


class StopStateMonitor:
    """Single background disk-STOP monitor so poll loops never block on slow disks.

    RAM STOP marks are checked directly; disk marks are probed only on the single
    daemon thread and cached separately for fail-closed (is_stopped) and verified
    acknowledgement (is_verified) callers.
    """

    def __init__(self, hardware=HARDWARE_STOP, *, verify_wait=0.2, disk_wait=2.0, interval=0.5):
        self._disk = (hardware, *MORE_STOP_MARKS[:2])
        self._memory = MORE_STOP_MARKS[2:]
        self._verify_wait = max(0.01, float(verify_wait))
        self._disk_wait = max(self._verify_wait, float(disk_wait))
        self._interval = max(0.05, float(interval))
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = None
        self._probe_thread = None
        self._probe_result = []
        self._disk_fail_closed = True
        self._disk_verified = False

    def _memory_marked(self):
        return _probe_paths_strict(self._memory)

    def _set_disk_state(self, *, fail_closed, verified):
        with self._lock:
            self._disk_fail_closed = bool(fail_closed)
            self._disk_verified = bool(verified)

    def _probe_once(self):
        if self._probe_thread is None or not self._probe_thread.is_alive():
            result = []
            self._probe_result = result
            paths = self._disk

            def _run():
                try:
                    result.append(_probe_paths_strict(paths))
                except OSError:
                    result.append((True, False))

            self._probe_thread = threading.Thread(target=_run, daemon=True, name="troll-stop-disk-probe")
            self._probe_thread.start()

        self._probe_thread.join(self._verify_wait)
        if not self._probe_thread.is_alive():
            fail_closed, verified = self._probe_result[0] if self._probe_result else (True, False)
            self._set_disk_state(fail_closed=fail_closed, verified=verified)
            return

        # Slow disk past verify_wait: never claim verified ack while probe is hung.
        with self._lock:
            self._disk_verified = False
        remaining = max(0.0, self._disk_wait - self._verify_wait)
        if remaining:
            self._probe_thread.join(remaining)
        if self._probe_thread.is_alive():
            self._set_disk_state(fail_closed=True, verified=False)
        else:
            fail_closed, verified = self._probe_result[0] if self._probe_result else (True, False)
            self._set_disk_state(fail_closed=fail_closed, verified=verified)

    def _loop(self):
        while not self._stop.is_set():
            self._probe_once()
            self._wake.wait(self._interval)
            self._wake.clear()

    def start(self):
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._stop.clear()
                self._thread = threading.Thread(target=self._loop, daemon=True, name="troll-stop-monitor")
                self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        self._wake.set()

    def is_stopped(self):
        mem_fail_closed, _mem_verified = _probe_paths_strict(self._memory)
        if mem_fail_closed:
            return True
        with self._lock:
            return self._disk_fail_closed

    def is_verified(self):
        _mem_fail_closed, mem_verified = _probe_paths_strict(self._memory)
        if mem_verified:
            return True
        self._wake.set()
        with self._lock:
            return self._disk_verified


SWAY_SOCK_ENV = "SWAYSOCK"
RELOAD_FLAG = "/run/hexgenie/kiosk-reload"
INTENT_FOCUS_FLAG = "/run/hexgenie/kiosk-focus-intent"
FOCUS_INTENT_JS_BODY = "document.dispatchEvent(new CustomEvent('hg-focus-intent'));"

BRIDGE_HANDLER = "hg"
SWAY_HANDLER = "hgSway"
INTENT_HANDLER = "hgIntent"
SCRIPT_WORLD = "hgkiosk"
REPLY_CALLBACK = "__hgKioskReply"

PROTOCOL_VERSION = 1
REQUEST_KEYS = frozenset({"v", "id", "cap", "method", "path", "body"})
SWAY_REQUEST_KEYS = frozenset({"v", "id", "cap", "op"})
REPLY_KEYS = frozenset({"v", "id", "cap", "ok", "result", "error"})

# Coordinator GET paths the bridge may call. Literal routes match exactly.
READ_GET_EXACT = frozenset({
    "/api/health",
    "/api/snapshot",
    "/api/forge/snapshot",
    "/api/tasks",
    "/api/tiles",
    "/api/roles",
    "/api/rank",
    "/api/voice/status",
    "/api/harmonia/why",
    "/api/harmonia/rotation",
    "/api/harmonia/digest",
    "/api/harmonia/intent/readback",
    "/api/profiles",
    "/api/covers",
    "/api/agui/snapshot",
    "/api/agui/events",
    "/api/kiosk/resync",
    "/api/events",
    "/api/v4/route/why",
    "/api/v4/router/shadow",
    "/api/v4/episodes/report",
    "/api/v4/models/seats",
    "/api/v4/onboarding",
    "/api/v4/needs-you/digest",
    "/api/v4/sensors",
    "/api/v4/projection",
    "/api/v4/calibration",
    "/api/v4/coverage/smoke",
    "/api/v4/schedule/gate",
    "/api/v4/recipes/graph",
    "/api/v4/reforge/proposals",
    "/api/v4/mesh/status",
    "/api/v4/mesh/lan-policy",
    "/api/v4/mesh/companion-preview",
    "/api/v4/ops/install-status",
    "/api/v4/coverage/w12",
    "/api/v4/publish/preview",
    "/api/v4/foundry/adapters",
    "/api/v4/compounding/status",
    "/api/v4/sidetasks/status",
    "/api/f13/files/status",
    "/api/f13/office/status",
    "/api/f13/comms/status",
    "/api/f13/utils/status",
    "/api/f15/photo/status",
    "/api/f15/video/status",
    "/api/f15/mediagen/status",
    "/api/f15/mediagen/bridge-spec",
    "/api/f15/mediagen/consents",
    "/api/f16/game/status",
    "/api/f16/3d/status",
    "/api/f17/motion/status",
    "/api/f17/avatar/status",
    "/api/f17/teach/status",
    "/api/f17/teach/exercises",
    "/api/f18/professions",
    "/api/apps",
    "/api/memory/search",
    "/api/v4/slots/world",
    "/api/v4/retention",
    "/api/planning/mom-catalog",
    "/api/factory/catalog",
    "/api/skills/list",
    "/api/comp/profiles/status",
    "/api/comp/apps",
    "/api/comp/models/packs",
    "/api/comp/folders",
    # Model Scout, Work map and Self-Tuning. They only read; undo and approvals go through the native Trollie window.
    "/api/show/scout",
    "/api/show/work-map",
    "/api/self-tune/status",
})
# Parameterized reads: exactly one extra segment matching READ_GET_SEGMENT.
READ_GET_SHAPES = (
    "/api/tasks",
    "/api/f17/teach/courses",
)
READ_GET_SEGMENT = r"[A-Za-z0-9._~-]+"
# Query keys allowed on a given bare path. Any other query is refused.
READ_GET_QUERY = {
    "/api/snapshot": frozenset({"last_seq"}),
    "/api/agui/events": frozenset({"last_seq"}),
    "/api/events": frozenset({"last_seq"}),
    "/api/harmonia/why": frozenset({"provenance_id"}),
    "/api/memory/search": frozenset({"q", "project_id", "limit"}),
    "/api/factory/catalog": frozenset({"q"}),
    "/api/planning/mom-catalog": frozenset({"query"}),
    "/api/v4/retention": frozenset({"state"}),
    "/api/v4/slots/world": frozenset({"pack"}),
    "/api/v4/mesh/companion-preview": frozenset({"form", "battery_pct"}),
    "/api/show/work-map": frozenset({"project", "changed"}),
}
# Constant isolated-world reply body. Payload never enters this string.
REPLY_JS_BODY = "const reply = JSON.parse(replyJson); window.__hgKioskReply(reply);"
MAX_JSON_DEPTH = 32
# Constant isolated-world body that hands the per-document capability to the already-present adapter.
# The capability and generation travel as call arguments (variables `cap`, `generation`), never in this text.
INSTALL_JS_BODY = ("return (typeof window.__hgKioskInstall === 'function') "
                   "? window.__hgKioskInstall(cap, generation) : false;")

# Effects and any non-GET stay closed until H4.
EFFECT_PATH_MARKERS = (
    "/api/stop",
    "/api/tasks",
    "/revoke",
    "/batch/",
    "/api/system/",
    "/api/harmonia/proposals",
    "/api/voice/command",
    "/api/voice/utterance",
)

SWAY_READ_OPS = frozenset({
    "get_version",
    "get_outputs",
    "get_workspaces",
    "get_tree",
    "get_binding_modes",
})
# i3/Sway IPC: GET_WORKSPACES 1, GET_OUTPUTS 3, GET_TREE 4, GET_VERSION 7,
# GET_BINDING_MODES 8. RUN_COMMAND (0) is an effect and stays closed until H4.
SWAY_IPC_TYPES = {
    "get_workspaces": 1,
    "get_outputs": 3,
    "get_tree": 4,
    "get_version": 7,
    "get_binding_modes": 8,
}
