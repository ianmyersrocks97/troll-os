"""Enhanced VRAM lease broker: device telemetry, per-process GPU consumers, foreground/idle yield.

Charter enforcement (Charter §12 / v4 §4 item 1.5, B7, X14):
- Device-wide used/total/free from ``nvidia-smi`` (injectable sampler; fails closed when unknown).
- Windows per-process GPU consumers from the read-only PDH counter
  ``\\GPU Process Memory(*)\\Dedicated Usage`` (``UNAVAILABLE`` elsewhere).
- Win32 fullscreen-foreground and ``GetLastInputInfo`` idle probes (``None`` when unavailable).
- Hard 2.0 GiB (2048 MiB) free-VRAM watermark: a heavy lease is granted only if free VRAM *after*
  the grant stays >= the watermark; the broker declines (never evicts) when it would not, or while
  foreground fullscreen work is active.
- Baseline telemetry schema: six rows (idle|shell|shell+gcpu x obs_off|obs_on). OBS itself was
  dropped under D-OBS, so obs_on rows keep *generic* GPU-consumer detection rather than an
  OBS-specific probe.
- Read-only: samples only, never unloads or kills anything. No network, no paid spend.
"""
from __future__ import annotations

import ctypes
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

WATERMARK_MIB = 2048
UNAVAILABLE = "UNAVAILABLE"
_POWERSHELL_EXE = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
_NVIDIA_SMI_CANDIDATES = (
    r"C:\Windows\System32\nvidia-smi.exe",
    r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe",
)


def _resolve_nvidia_smi() -> str | None:
    candidates = (
        _NVIDIA_SMI_CANDIDATES
        if sys.platform == "win32"
        else ("/usr/bin/nvidia-smi", "/usr/local/bin/nvidia-smi")
    )
    for candidate in candidates:
        if Path(candidate).is_file():
            return candidate
    return None


def _resolve_powershell() -> str | None:
    if sys.platform != "win32":
        return None
    return _POWERSHELL_EXE if Path(_POWERSHELL_EXE).is_file() else None


_NVIDIA_SMI_EXE = _resolve_nvidia_smi() or (
    _NVIDIA_SMI_CANDIDATES[0] if sys.platform == "win32" else "/usr/bin/nvidia-smi"
)
SMI_QUERY = [_NVIDIA_SMI_EXE, "--query-gpu=memory.used,memory.total,memory.free",
             "--format=csv,noheader,nounits"]
PDH_COUNTER = r"\GPU Process Memory(*)\Dedicated Usage"
PDH_COMMAND = [
    _POWERSHELL_EXE, "-NoProfile", "-NonInteractive", "-Command",
    f"Get-Counter -Counter '{PDH_COUNTER}' -ErrorAction Stop | "
    "ForEach-Object { $_.CounterSamples } | "
    "ForEach-Object { '{0}|{1}' -f $_.InstanceName, [int64]$_.CookedValue }",
]
_SHELL_CLASSES = {"progman", "workerw", "shell_traywnd"}


# -- samplers -----------------------------------------------------------------------------------
def sample_device_vram() -> dict | None:
    """nvidia-smi reading for the first GPU, or None when unavailable."""
    exe = _resolve_nvidia_smi()
    if exe is None:
        return None
    cmd = [exe, "--query-gpu=memory.used,memory.total,memory.free", "--format=csv,noheader,nounits"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    line = next((ln for ln in proc.stdout.splitlines() if ln.strip()), "")
    try:
        used, total, free = (int(x.strip()) for x in line.split(","))
    except ValueError:
        return None
    return {"used_mib": used, "total_mib": total, "free_mib": free}


def parse_pdh_lines(text: str) -> list[dict]:
    """Aggregate ``pid_<n>_luid_..._phys_<k>|<bytes>`` lines into per-pid dedicated MiB."""
    per_pid: dict[int, int] = {}
    for line in text.splitlines():
        inst, _, val = line.strip().partition("|")
        if not inst.startswith("pid_"):
            continue
        try:
            pid = int(inst.split("_")[1])
            per_pid[pid] = per_pid.get(pid, 0) + int(val)
        except (IndexError, ValueError):
            continue
    out = []
    for pid, b in sorted(per_pid.items(), key=lambda kv: -kv[1]):
        out.append({"pid": pid, "dedicated_mib": round(b / (1024 * 1024), 1), "name": _pname(pid)})
    return out


def _pname(pid: int) -> str | None:
    try:
        import psutil
        return psutil.Process(pid).name()
    except Exception:  # noqa: BLE001 - process gone / access denied: name is advisory only
        return None


def probe_gpu_consumers(timeout_s: float = 20.0) -> dict:
    """Read-only PDH probe. {'status': 'OK'|'UNAVAILABLE', 'consumers': [...], 'reason': str}."""
    if sys.platform != "win32":
        return {"status": UNAVAILABLE, "consumers": [], "reason": "not windows"}
    ps_exe = _resolve_powershell()
    if ps_exe is None:
        return {"status": UNAVAILABLE, "consumers": [], "reason": "system32 powershell unavailable"}
    cmd = [ps_exe, *PDH_COMMAND[1:]]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"status": UNAVAILABLE, "consumers": [], "reason": f"powershell failed: {exc}"}
    if proc.returncode != 0:
        return {"status": UNAVAILABLE, "consumers": [],
                "reason": (proc.stderr or proc.stdout or "counter unavailable").strip()[:200]}
    return {"status": "OK", "consumers": parse_pdh_lines(proc.stdout), "reason": ""}


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", _RECT), ("rcWork", _RECT),
                ("dwFlags", ctypes.c_ulong)]


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


FRESH_WORD_S = 75.0
_word: tuple[bool, float] | None = None   # on Linux: what the person's desktop last said, and when


def hear_fullscreen(full: Any, at: Any) -> bool:
    """The desktop's one word, "another app is full screen: yes or no". Nothing else is taken or kept.

    at is the sender's time.monotonic(): one clock for every program on a Linux PC, so an old or future word is refused.
    That says when it was meant, not who sent it: the word is advice from the person's session, never a permission."""
    global _word
    if type(full) is not bool or type(at) not in (int, float) or not 0 <= time.monotonic() - at < FRESH_WORD_S:
        return False
    if _word is not None and at < _word[1]:   # overtaken on its way: refused, and the newer word stays
        return False
    _word = (full, float(at))
    return True


def foreground_fullscreen() -> bool | None:
    """True if the foreground (non-shell) window covers its whole monitor. None if unknowable.
    On Linux this is what the desktop last said (hear_fullscreen), which any program of that person could have said."""
    if sys.platform != "win32":
        word = _word   # an old or missing word is no word
        return word[0] if word and time.monotonic() - word[1] < FRESH_WORD_S else None
    try:
        u = ctypes.windll.user32
        hwnd = u.GetForegroundWindow()
        if not hwnd or hwnd in (u.GetShellWindow(), u.GetDesktopWindow()):
            return False
        cls = ctypes.create_unicode_buffer(256)
        u.GetClassNameW(hwnd, cls, 256)
        if cls.value.lower() in _SHELL_CLASSES:
            return False
        rect = _RECT()
        if not u.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        mon = u.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        if not mon or not u.GetMonitorInfoW(mon, ctypes.byref(info)):
            return None
        m = info.rcMonitor
        return (rect.left <= m.left and rect.top <= m.top
                and rect.right >= m.right and rect.bottom >= m.bottom)
    except (OSError, AttributeError):
        return None


def input_idle_seconds() -> float | None:
    """Seconds since last user input (GetLastInputInfo), or None when unavailable."""
    if sys.platform != "win32":
        return None
    try:
        info = _LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(_LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        tick = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        return ((tick - info.dwTime) & 0xFFFFFFFF) / 1000.0
    except (OSError, AttributeError):
        return None


# -- baseline schema ---------------------------------------------------------------------------
_BASELINE_WORKLOADS = ("idle", "shell", "shell+gcpu")
_OBS_STATES = ("obs_off", "obs_on")
BASELINE_FIELDS = ("row_id", "workload", "obs", "obs_dropped", "status", "consumer_detection",
                   "used_mib", "total_mib", "free_mib", "gpu_consumers", "idle_s", "fullscreen",
                   "sampled_utc", "note")


def baseline_schema() -> list[dict]:
    """Six empty empirical-baseline rows to be filled by measurement (never invented)."""
    rows = []
    for w in _BASELINE_WORKLOADS:
        for o in _OBS_STATES:
            rows.append({
                "row_id": f"{w}/{o}", "workload": w, "obs": o,
                "obs_dropped": True,  # D-OBS: OBS is no longer a managed tenant
                "status": "not_applicable_d_obs" if o == "obs_on" else "pending",
                "consumer_detection": "generic",  # any GPU process counts, OBS-specific or not
                "used_mib": None, "total_mib": None, "free_mib": None, "gpu_consumers": None,
                "idle_s": None, "fullscreen": None, "sampled_utc": None,
                "note": ("OBS dropped under D-OBS; row marked not_applicable_d_obs while generic "
                         "GPU-consumer detection remains active"
                         if o == "obs_on" else ""),
            })
    return rows


# -- broker ------------------------------------------------------------------------------------
class VramBroker:
    def __init__(self, *, device_sampler: Callable[[], dict | None] = sample_device_vram,
                 consumer_probe: Callable[[], dict] = probe_gpu_consumers,
                 fullscreen_probe: Callable[[], bool | None] = foreground_fullscreen,
                 idle_probe: Callable[[], float | None] = input_idle_seconds,
                 watermark_mib: int = WATERMARK_MIB, clock: Callable[[], float] = time.time):
        self._sample = device_sampler
        self._consumers = consumer_probe
        self._fullscreen = fullscreen_probe
        self._idle = idle_probe
        self.watermark_mib = max(int(watermark_mib), WATERMARK_MIB)  # the floor is hard
        self._clock = clock
        self._leases: dict[str, dict] = {}
        self._lock = threading.Lock()

    def snapshot(self) -> dict:
        dev = self._sample()
        return {"device": dev, "idle_s": self._idle(), "fullscreen": self._fullscreen(),
                "sampled_utc": self._clock()}

    def held_mib(self) -> int:
        with self._lock:
            return sum(lease["need_mib"] for lease in self._leases.values())

    def request_lease(self, owner: str, need_mib: int, heavy: bool = True,
                      min_idle_s: float = 0.0) -> dict:
        """Grant or cleanly decline. Declining has no side effects on any other tenant."""
        if isinstance(need_mib, bool):
            raise ValueError(f"need_mib must be a non-negative integer, got {need_mib!r}")
        need = int(need_mib)
        if need < 0 or need != need_mib:
            raise ValueError(f"need_mib must be a non-negative integer, got {need_mib!r}")
        if min_idle_s < 0:
            raise ValueError(f"min_idle_s must be non-negative, got {min_idle_s!r}")
        with self._lock:
            snap = self.snapshot()
            dev = snap["device"]
            held_other = sum(lease["need_mib"] for k, lease in self._leases.items() if k != owner)
            decision = {"granted": False, "reason": "", "owner": owner, "need_mib": need,
                        "watermark_mib": self.watermark_mib, "snapshot": snap}
            if not heavy:
                decision.update(granted=True, reason="light lease: watermark not applied")
            elif dev is None:
                decision["reason"] = "vram_unknown"  # fail closed: cannot prove headroom
            elif snap["fullscreen"] is None:
                decision["reason"] = "fullscreen_unknown"  # fail closed: cannot rule out fullscreen
            elif snap["fullscreen"]:
                decision["reason"] = "foreground_fullscreen"
            elif min_idle_s and (snap["idle_s"] is None or snap["idle_s"] < min_idle_s):
                decision["reason"] = "user_active"
            elif dev["free_mib"] < self.watermark_mib:
                decision["reason"] = "below_watermark"
            elif dev["free_mib"] - held_other - need < self.watermark_mib:
                decision["reason"] = "would_cross_watermark"
            else:
                decision.update(granted=True, reason="ok")
            if decision["granted"]:
                self._leases[owner] = {"need_mib": need, "heavy": heavy,
                                       "granted_utc": self._clock()}
            return decision

    def release_lease(self, owner: str) -> bool:
        with self._lock:
            return self._leases.pop(owner, None) is not None

    def should_yield(self, owner: str, min_idle_s: float = 0.0) -> dict:
        """Poll while holding a lease: reasons the holder should checkpoint and let go."""
        snap = self.snapshot()
        reasons = []
        dev = snap["device"]
        if dev is not None and dev["free_mib"] < self.watermark_mib:
            reasons.append("below_watermark")
        if snap["fullscreen"] is None:
            reasons.append("fullscreen_unknown")
        elif snap["fullscreen"]:
            reasons.append("foreground_fullscreen")
        if min_idle_s and snap["idle_s"] is not None and snap["idle_s"] < min_idle_s:
            reasons.append("user_active")
        return {"yield": bool(reasons), "reasons": reasons, "snapshot": snap}

    def capture_baseline_row(self, row: dict) -> dict:
        """Fill one baseline_schema() row with a live measurement (copy; input untouched)."""
        snap = self.snapshot()
        dev = snap["device"] or {}
        probe = self._consumers()
        out = dict(row)
        out.update(used_mib=dev.get("used_mib"), total_mib=dev.get("total_mib"),
                   free_mib=dev.get("free_mib"),
                   gpu_consumers=probe["consumers"] if probe["status"] == "OK" else UNAVAILABLE,
                   idle_s=snap["idle_s"], fullscreen=snap["fullscreen"],
                   sampled_utc=snap["sampled_utc"])
        if out.get("obs") == "obs_on":
            out["status"] = "not_applicable_d_obs"
        return out


# -- model-fit seat scheduling (Focus 9 / Spec v4 §5.1) -----------------------------------------
def _fit_module():
    try:
        from scaffold.gateway import model_fit_trial
    except ImportError:  # run from a cwd where the repo root is not on sys.path
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from scaffold.gateway import model_fit_trial
    return model_fit_trial


def load_fit_table(path: "str | Path | None" = None) -> dict:
    """Read the model-fit table JSON (default scaffold/config/model_fit_table.json)."""
    import json
    fit = _fit_module()
    p = Path(path) if path else fit._REPO_ROOT / fit.DEFAULT_TABLE_PATH
    return json.loads(p.read_text(encoding="utf-8"))


def _valid_timing(row: dict, limit: int | None = None) -> bool:
    """Check the recorded interval, token budget and rounded aggregate speed together."""
    if any(type(row.get(k)) is not int for k in ("max_tokens", "completion_tokens")):
        return False
    if limit is not None:
        if any(type(row.get(k)) is not int for k in ("context_tokens", "prompt_tokens")):
            return False
        if row["context_tokens"] != limit or row["prompt_tokens"] != limit - 16:
            return False
    n = row["completion_tokens"]
    first, elapsed, rate = (row.get(k, -1) for k in ("ttft_ms", "elapsed_ms", "tok_per_s"))
    timeout = 30_000 if limit is None else 300_000
    if not (row["max_tokens"] == 16 and 1 <= n <= 16 and 0 <= first <= elapsed
            and 0 < elapsed <= timeout and rate > 0):
        return False
    # The writer rounds time to 0.1 ms and speed to two or four decimal places.
    half_step = .005 if limit is None else .00005
    return ((rate - half_step) * (elapsed - .05) <= n * 1000
            <= (rate + half_step) * (elapsed + .05))


def model_seat_summary(table: dict) -> dict:
    """Expose roster rules and aggregate measurements without local model or process paths."""
    import math
    fit = _fit_module()
    seats = {}
    if not isinstance(table, dict) or not isinstance(table.get("seats"), dict) or not isinstance(table.get("baseline", []), list):
        raise ValueError("Invalid model fit table")
    recorded = table["seats"]
    for key, rule in fit.MODEL_SEATS.items():
        # A historical trial can describe performance. Only current policy describes clearance.
        row = {k: rule[k] for k in ("model", "license_gate_status", "policy", "night_or_idle_only",
                                     "idle_or_night_for_long_ctx", "drafter_license_cleared",
                                     "base_license_status", "base_artifact_status") if k in rule}
        entry = recorded.get(key)
        values = entry.get("measurements") if isinstance(entry, dict) else None
        # The portable table omits diagnostics. A raw trial that names another
        # resident cannot supply timings for the current roster's model.
        if isinstance(entry, dict) and entry.get("served_model") is not None:
            if not fit.matches_trial_model(key, entry["served_model"]):
                values = None
        row["measurements"] = {}
        for tier in ("short_probe", "32k", "128k", "512k", "peak_vram_mib"):
            result = {"status": "NOT_RUN"}
            raw = values.get(tier) if isinstance(values, dict) else None
            if (rule["license_gate_status"] == "cleared" and isinstance(raw, dict)
                    and raw.get("status") == "MEASURED" and entry.get("status", "MEASURED") == "MEASURED"):
                for name in ("completion_tokens", "max_tokens", "ttft_ms", "elapsed_ms", "tok_per_s", "mib",
                             "prompt_tokens", "context_tokens"):
                    val = raw.get(name)
                    if type(val) in (int, float) and 0 <= val <= 1e12 and math.isfinite(val):
                        result[name] = val
                if tier == "short_probe":
                    valid = _valid_timing(result)
                elif tier in fit.CONTEXT_LIMITS:
                    valid = key == "daily_coexistence" and _valid_timing(result, fit.CONTEXT_LIMITS[tier])
                else:
                    valid = result.get("mib", 0) > 0
                result = {**result, "status": "MEASURED"} if valid else {"status": "NOT_RUN"}
            row["measurements"][tier] = result
        row["status"] = row["measurements"]["short_probe"]["status"]
        seats[key] = row
    # Labels come from the roster. Never forward arbitrary strings or nested objects from a file.
    baseline = []
    for spec in baseline_schema():
        item = {k: spec[k] for k in ("row_id", "workload", "obs_dropped")}
        item["status"] = "not_applicable_d_obs" if spec["obs"] == "obs_on" else "NOT_RUN"
        rows = [r for r in table.get("baseline", []) if isinstance(r, dict) and r.get("row_id") == spec["row_id"]]
        if len(rows) == 1 and spec["obs"] == "obs_off" and rows[0].get("status") == "MEASURED":
            sizes = {k: rows[0].get(k) for k in ("used_mib", "free_mib", "total_mib")}
            if (all(type(v) is int and 0 <= v <= 2**31 for v in sizes.values())
                    and 0 < sizes["total_mib"] >= sizes["free_mib"] + sizes["used_mib"]):
                item.update(sizes, status="MEASURED")
        baseline.append(item)
    return {"schema": fit.SCHEMA_VERSION, "seats": seats, "baseline": baseline,
            "measurement_source": "saved_trial"}


def can_schedule_seat(seat_id: str, *, fit_table: "dict | None" = None, free_vram_mib: "int | None" = None,
                      context_tokens: int = 8192, is_idle_or_night: bool = False,
                      foreground_busy: "bool | None" = None, allow_on_demand: bool = False) -> dict:
    """Gate a seat through model_fit_trial.select_seat_for_task. Unknown VRAM/foreground fail closed."""
    fit = _fit_module()
    if fit_table is None:
        try:
            fit_table = load_fit_table()
        except (OSError, ValueError):
            fit_table = {}  # missing/corrupt table: built-in Spec v4 roster policy still applies
    if free_vram_mib is None:
        dev = sample_device_vram()
        free_vram_mib = dev["free_mib"] if dev else 0
    fg_unknown = False
    if foreground_busy is None:
        fg = foreground_fullscreen()
        fg_unknown = fg is None
        foreground_busy = True if fg is None else fg
    res = fit.select_seat_for_task(fit_table, role=seat_id, context_tokens=context_tokens,
                                   free_vram_mib=free_vram_mib, foreground_busy=foreground_busy,
                                   is_idle_or_night=is_idle_or_night, allow_on_demand=allow_on_demand)
    if fg_unknown:
        res["foreground_unknown"] = True
    return res


__all__ = [
    "BASELINE_FIELDS", "DATA_CLASS_MAX", "HANDSFREE_LEVEL", "PDH_COMMAND", "PDH_COUNTER",
    "UNAVAILABLE", "VramBroker", "WATERMARK_MIB", "baseline_schema", "can_schedule_seat",
    "foreground_fullscreen", "input_idle_seconds", "load_fit_table", "model_seat_summary", "parse_pdh_lines",
    "probe_gpu_consumers", "sample_device_vram",
]
