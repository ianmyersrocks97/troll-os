"""WO-13 disposable Guide trial. Does not import an input, screen or OBS client.

The only effect is changing this object's synthetic preview. The trusted test
driver supplies observations and permissions. No discovery or live MCP action.
"""
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
import os
import secrets
import threading
import time

from scaffold.durable.freefall import Frame, Replay, Step
from scaffold.runner.resource_window import assess


ROOT = Path(__file__).resolve().parents[2]
# Explicit fixture settings. These are not measured production thresholds.
MAX_AGE_NS = 250_000_000
DOUBLE_ESC_NS = 500_000_000
PREVIEW = "disposable-preview"
PROFILE = "WO-13-synthetic"


@dataclass(frozen=True)
class Observation:
    frame: Frame
    native_marker: str
    peer_marker: str
    captured_ns: int
    intent_revision: int = 1
    profile: str = PROFILE
    recording: bool = False
    streaming: bool = False


class Guide:
    """Single-owner replay with an independent stop latch. No general action callback."""
    def __init__(self, store, job, *, clock=time.monotonic_ns):
        if type(job) is not str or not job or len(job) > 80:
            raise ValueError("job")
        self.job, self.clock = job, clock
        self.marker = secrets.token_hex(16)
        self.observation = Observation(Frame("GenieFixture", "disposable", 1),
                                       self.marker, self.marker, clock())
        self.obs = None
        self.preview_scene = "original"
        self.window = self.camera = False
        self.stopped = True
        self.reason = "Guide"
        self.last_escape = None
        self.effects = self.releases = self.peer_stops = 0
        self.lock = threading.RLock()
        self.adapter = Replay(store, self.observe, self._release, self._peer_stop)
        self.pending = None

    def _release(self):
        self.releases += 1

    def _peer_stop(self):
        self.peer_stops += 1

    def stop(self, reason="stop"):
        with self.lock:
            if not self.stopped:
                self.stopped = True
                self.reason = reason
                self.pending = None
                self.window = self.camera = False
                self.adapter.stop()

    def escape(self):
        with self.lock:
            now = self.clock()
            if self.last_escape is not None and 0 <= now - self.last_escape <= DOUBLE_ESC_NS:
                self.stop("double-escape")
                self.last_escape = None
            else:
                self.last_escape = now

    def grant_fixture(self, *, window, camera):
        with self.lock:
            if not self.stopped or window is not True or camera is not True:
                raise PermissionError("fixture consent")
            self.adapter.resume()
            self.marker = secrets.token_hex(16)
            self.observation = replace(self.observation, native_marker=self.marker,
                                       peer_marker=self.marker, captured_ns=self.clock())
            self.window = self.camera = True
            self.stopped, self.reason = False, None
            self.last_escape = None

    def withdraw(self, source):
        if source not in ("window", "camera"):
            raise ValueError("source")
        self.stop(source + "-revoked")

    def update_obs(self, row):
        """Only W06 synthetic GetStats-shaped readings. No connection or configuration."""
        with self.lock:
            try:
                item = dict(row)
                if assess(item, self.obs):
                    raise PermissionError("resource pressure")
            except Exception:
                self.obs = None
                self.stop("OBS-unavailable")
                raise
            self.obs = item

    def observe(self):
        with self.lock:
            o = self.observation
            f = o.frame
            try:
                if not (not self.stopped and self.window is True and self.camera is True
                        and o.profile == PROFILE and o.recording is False and o.streaming is False
                        and o.native_marker == self.marker == o.peer_marker
                        and f.focused is True and f.interrupted is False
                        and f.process == "GenieFixture" and f.window == "disposable"
                        and type(f.revision) is int and f.revision > 0
                        and type(o.intent_revision) is int and o.intent_revision == 1
                        and type(o.captured_ns) is int and 0 <= self.clock()-o.captured_ns <= MAX_AGE_NS
                        and self.obs is not None and not assess(self.obs)
                        and not any(os.path.lexists(ROOT / name) for name in ("STOP", "ledger/overseer/STOP"))):
                    raise PermissionError("stale, unapproved or mismatched target")
            except Exception:
                self.stop("observation-refused")
                raise
            value = "checked" if self.preview_scene == PREVIEW else "unchecked"
            return f, value

    def preview(self):
        with self.lock:
            frame = self.adapter.guide()
            effect = sha256(("wo13/preview/v1/" + self.job).encode()).hexdigest()
            step = Step(self.job, self.adapter.epoch, frame, effect, self.marker)
            self.adapter.preview(step)
            self.pending = step
            return step

    def apply(self, step):
        with self.lock:
            if self.stopped or self.pending is None or step is not self.pending:
                raise PermissionError("no exact current approval")
            self.pending = None

        def toggle(action):
            # Check again after durable reservation. Stop and the sole mutation
            # share a lock so a completed stop can never be followed by input.
            with self.lock:
                frame, state = self.observe()
                if (action != "toggle" or step.epoch != self.adapter.epoch or frame != step.frame
                        or state != "unchecked" or step.evidence != self.marker):
                    raise PermissionError("handoff changed")
                self.preview_scene = PREVIEW
                self.effects += 1
                self.observation = replace(self.observation, frame=replace(frame, revision=frame.revision+1),
                                           captured_ns=self.clock())
                return "synthetic-preview-only"

        try:
            return self.adapter.act(step, toggle)
        finally:
            self.stop("one-shot-consumed")
